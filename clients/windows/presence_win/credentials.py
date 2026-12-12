"""Token 存储：主用 Windows Credential Manager，失败回退本地文件（0600）。

隐私红线（agent.md §6）：

- Token **绝不**写进 YAML 配置、源码或日志（配置里出现 Token 会直接 ConfigError）；
- 主用 ``advapi32`` 的 ``CredWriteW/CredReadW/CredDeleteW``，目标名 ``presence:<device_id>``；
- 凭据库不可用（非 Windows、API 缺失、调用失败）→ 回退 ``%APPDATA%\\presence\\token``
  并打 **warning** 日志提示（日志里只出现异常类型，不出现 Token）。
"""

from __future__ import annotations

import contextlib
import ctypes
import json
import logging
import os
from pathlib import Path
from typing import Any

from .win32 import CREDENTIALW, Win32UnavailableError, load_dll

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
TARGET_PREFIX = "presence:"


class CredentialError(RuntimeError):
    """凭据库调用失败。"""


def target_name(device_id: str) -> str:
    """凭据库目标名：``presence:<device_id>``（docs/09 §8）。"""
    return f"{TARGET_PREFIX}{device_id}"


def default_token_file() -> Path:
    """文件回退路径：``%APPDATA%\\presence\\token``。"""
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "presence" / "token"
    return Path.home() / ".presence" / "token"


def _configure_advapi(dll: Any) -> None:
    dll.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIALW), ctypes.c_uint32]
    dll.CredWriteW.restype = ctypes.c_int
    dll.CredReadW.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.POINTER(CREDENTIALW)),
    ]
    dll.CredReadW.restype = ctypes.c_int
    dll.CredDeleteW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32]
    dll.CredDeleteW.restype = ctypes.c_int
    dll.CredFree.argtypes = [ctypes.c_void_p]
    dll.CredFree.restype = None


class WindowsCredentialBackend:
    """Windows Credential Manager 后端（底层 DLL 可注入，便于测试伪造失败）。"""

    def __init__(self, *, dll: Any | None = None) -> None:
        self._dll = dll  # 注入的替身不再做 argtypes 配置

    def _advapi(self) -> Any:
        if self._dll is None:
            dll = load_dll("advapi32")
            _configure_advapi(dll)
            self._dll = dll
        return self._dll

    def write(self, target: str, token: str) -> None:
        blob = token.encode("utf-16-le")
        # CredentialBlob 是缓冲区：必须在调用期间保持引用。
        keepalive = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
        cred = CREDENTIALW()
        cred.Flags = 0
        cred.Type = CRED_TYPE_GENERIC
        cred.TargetName = target
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.cast(keepalive, ctypes.POINTER(ctypes.c_ubyte))
        cred.Persist = CRED_PERSIST_LOCAL_MACHINE
        cred.UserName = target
        if not self._advapi().CredWriteW(ctypes.pointer(cred), 0):
            raise CredentialError("CredWriteW 失败")

    def read(self, target: str) -> str | None:
        dll = self._advapi()
        cred_ptr = ctypes.POINTER(CREDENTIALW)()
        if not dll.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.pointer(cred_ptr)):
            # 未找到或读取失败：返回 None，由上层决定是否回退文件。
            return None
        try:
            cred = cred_ptr.contents
            size = int(cred.CredentialBlobSize)
            if size <= 0:
                return None
            return ctypes.string_at(cred.CredentialBlob, size).decode("utf-16-le")
        finally:
            dll.CredFree(cred_ptr)

    def delete(self, target: str) -> bool:
        return bool(self._advapi().CredDeleteW(target, CRED_TYPE_GENERIC, 0))


class FileCredentialBackend:
    """文件回退：JSON 映射 ``device_id -> token``，写入后尽力 ``chmod 0600``。"""

    def __init__(
        self, path: Path | str | None = None, *, logger: logging.Logger | None = None
    ) -> None:
        self._path = Path(path) if path is not None else default_token_file()
        self._logger = logger or logging.getLogger("presence.credentials")

    @property
    def path(self) -> Path:
        return self._path

    def _load_all(self) -> dict[str, str]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(raw, dict):
            return {}
        return {str(key): str(value) for key, value in raw.items()}

    def write(self, target: str, token: str) -> None:
        data = self._load_all()
        data[_device_of(target)] = token
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(self._path, 0o600)
        except OSError:
            # Windows 上 os.chmod 只能控制只读位，尽力而为。
            self._logger.debug("无法设置 %s 的权限位（尽力而为）", self._path.name)

    def read(self, target: str) -> str | None:
        return self._load_all().get(_device_of(target))

    def delete(self, target: str) -> bool:
        data = self._load_all()
        device = _device_of(target)
        if device not in data:
            return False
        data.pop(device)
        self._path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        with contextlib.suppress(OSError):
            os.chmod(self._path, 0o600)
        return True


def _device_of(target: str) -> str:
    """从 ``presence:<device_id>`` 反解 device_id。"""
    return target.split(":", 1)[-1] if ":" in target else target


class CredentialStore:
    """凭据存取门面：主用系统凭据库，失败回退文件并打 warning。"""

    def __init__(
        self,
        *,
        primary: Any | None = None,
        fallback: Any | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._logger = logger or logging.getLogger("presence.credentials")
        self._primary = primary if primary is not None else WindowsCredentialBackend()
        self._fallback = (
            fallback if fallback is not None else FileCredentialBackend(logger=self._logger)
        )

    def save(self, device_id: str, token: str) -> None:
        target = target_name(device_id)
        try:
            self._primary.write(target, token)
            return
        except Exception as error:  # noqa: BLE001 - 任何凭据库异常都要能回退
            self._logger.warning(
                "系统凭据库写入失败（%s），回退到本地文件", type(error).__name__
            )
        self._fallback.write(target, token)

    def load(self, device_id: str) -> str | None:
        target = target_name(device_id)
        try:
            token = self._primary.read(target)
        except Exception as error:  # noqa: BLE001 - 任何凭据库异常都要能回退
            self._logger.warning(
                "系统凭据库读取失败（%s），回退到本地文件", type(error).__name__
            )
            token = None
        if token:
            return token
        # 主库没有（或上一次保存走了文件回退）→ 再查文件。
        return self._fallback.read(target)

    def delete(self, device_id: str) -> bool:
        target = target_name(device_id)
        removed = False
        try:
            removed = bool(self._primary.delete(target))
        except Exception as error:  # noqa: BLE001 - 任何凭据库异常都要能回退
            self._logger.warning(
                "系统凭据库删除失败（%s），回退到本地文件", type(error).__name__
            )
        if self._fallback.read(target) is not None:
            self._fallback.delete(target)
            removed = True
        return removed


_default_store: CredentialStore | None = None


def get_store() -> CredentialStore:
    """进程级默认凭据库（懒加载单例）。"""
    global _default_store  # noqa: PLW0603 - 单例缓存，PL 规则未启用
    if _default_store is None:
        _default_store = CredentialStore()
    return _default_store


def load_token(device_id: str, *, store: CredentialStore | None = None) -> str | None:
    """读取设备 Token；系统凭据库与文件都没有时返回 ``None``。"""
    return (store or get_store()).load(device_id)


def save_token(device_id: str, token: str, *, store: CredentialStore | None = None) -> None:
    """保存设备 Token（写系统凭据库，失败回退文件）。"""
    (store or get_store()).save(device_id, token)


def delete_token(device_id: str, *, store: CredentialStore | None = None) -> bool:
    """删除设备 Token（两个位置都清）。"""
    return (store or get_store()).delete(device_id)


__all__ = [
    "CRED_PERSIST_LOCAL_MACHINE",
    "CRED_TYPE_GENERIC",
    "CredentialError",
    "CredentialStore",
    "FileCredentialBackend",
    "WindowsCredentialBackend",
    "Win32UnavailableError",
    "default_token_file",
    "delete_token",
    "get_store",
    "load_token",
    "save_token",
    "target_name",
]
