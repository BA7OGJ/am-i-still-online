"""Token 凭据存取：优先 Secret Service（keyring），回退 0600 文件并打 warning。

约束（agent.md §6.2）：
- Token 不写进源码、不写进明文配置（core 的 `ClientConfig` 会拒绝含 Token 的 YAML）；
- 日志与状态输出里绝不出现 Token 本体；
- 底层可注入（keyring 模块、文件路径），单元测试覆盖两条路径。

目录约定：默认 `~/.config/presence/`，可用环境变量 `PRESENCE_HOME` 覆盖
（测试与多实例部署用；不改变 docs/10 的默认路径）。
"""

from __future__ import annotations

import logging
import os
import stat
from pathlib import Path
from typing import Any

SERVICE_NAME = "presence-client"
TOKEN_FILE_NAME = "token"  # noqa: S105 - 这是文件名，不是密码
DEFAULT_HOME = "~/.config/presence"

logger = logging.getLogger("presence.credentials")


class CredentialError(RuntimeError):
    """凭据读写失败。"""


def default_dir() -> Path:
    """凭据/配置目录：`PRESENCE_HOME` 优先，否则 `~/.config/presence`。"""
    override = os.environ.get("PRESENCE_HOME")
    raw = override if override else DEFAULT_HOME
    return Path(os.path.expanduser(os.path.expandvars(raw))).resolve()


def default_token_path() -> Path:
    return default_dir() / TOKEN_FILE_NAME


def default_config_path() -> Path:
    return default_dir() / "config.yaml"


def _resolve_keyring(keyring_module: Any | None) -> Any | None:
    """取 keyring 模块；不存在返回 None（回退文件）。"""
    if keyring_module is not None:
        return keyring_module
    try:
        import keyring  # 懒加载：多数最小安装没有 keyring
    except ImportError:
        return None
    return keyring


def _warn_file_fallback(reason: str) -> None:
    """无 Secret Service 时的提示：明确写入文件位置与权限，不打印 Token。"""
    logger.warning(
        "Secret Service 不可用（%s），Token 回退到文件 %s（权限 0600）",
        reason,
        default_token_path(),
    )


def load_token(
    device_id: str,
    *,
    keyring_module: Any | None = None,
    file_path: str | Path | None = None,
) -> str | None:
    """读取设备 Token：先 Secret Service，失败/缺失再回退文件。"""
    keyring = _resolve_keyring(keyring_module)
    if keyring is not None:
        try:
            value = keyring.get_password(SERVICE_NAME, device_id)
        except Exception as error:  # noqa: BLE001 - 后端不可用属于预期内失败
            _warn_file_fallback(type(error).__name__)
            keyring = None
        else:
            if isinstance(value, str) and value.strip():
                return value.strip()

    path = Path(file_path) if file_path is not None else default_token_path()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as error:
        raise CredentialError(f"读取凭据文件失败：{type(error).__name__}") from error
    token = text.strip()
    return token or None


def save_token(
    device_id: str,
    token: str,
    *,
    keyring_module: Any | None = None,
    file_path: str | Path | None = None,
) -> str:
    """保存 Token，返回实际使用的后端名（`keyring` / `file`）。"""
    cleaned = token.strip()
    if not cleaned:
        raise CredentialError("Token 不能为空")
    if "\n" in cleaned or "\r" in cleaned:
        raise CredentialError("Token 含换行符")

    keyring = _resolve_keyring(keyring_module)
    if keyring is not None:
        try:
            keyring.set_password(SERVICE_NAME, device_id, cleaned)
        except Exception as error:  # noqa: BLE001 - 后端不可用属于预期内失败
            _warn_file_fallback(type(error).__name__)
        else:
            return "keyring"

    path = Path(file_path) if file_path is not None else default_token_path()
    _write_file(path, cleaned)
    return "file"


def delete_token(
    device_id: str,
    *,
    keyring_module: Any | None = None,
    file_path: str | Path | None = None,
) -> bool:
    """删除 Token（两个后端都尝试），返回是否有删除动作。"""
    removed = False
    keyring = _resolve_keyring(keyring_module)
    if keyring is not None:
        try:
            keyring.delete_password(SERVICE_NAME, device_id)
        except Exception:  # noqa: BLE001, S110 - 后端没有该条目也算成功路径
            pass
        else:
            removed = True

    path = Path(file_path) if file_path is not None else default_token_path()
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError as error:
        raise CredentialError(f"删除凭据文件失败：{type(error).__name__}") from error
    else:
        removed = True
    return removed


def _write_file(path: Path, token: str) -> None:
    """以 0600 权限写入（Windows 上尽力设置，语义由 POSIX 侧保证）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    # 用 os.open 传入 0600，避免先以宽松权限创建再收紧的窗口期。
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(token + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        # Windows 不支持 POSIX 权限位；文件仍写入成功，POSIX 上必须成功。
        if os.name == "posix":
            raise
    if os.name == "posix":
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & 0o077:
            raise CredentialError(f"凭据文件权限过宽：{oct(mode)}")
