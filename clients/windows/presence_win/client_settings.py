"""客户端连接配置（服务器地址 / 设备 ID / Token）与连通性检查。

**为什么单独一层**：这些逻辑要能被单元测试覆盖，而 tkinter 窗口不能。
这个模块不导入 tkinter，只做「读配置 / 校验 / 保存 / 探测连通性」四件事。

隐私与安全约定（docs/08、docs/09 §6）：
- **Token 绝不写入 config.yaml**；它只进系统凭据库（失败时回退权限 0600 的文件），
  由 :mod:`presence_win.credentials` 负责；
- 界面/日志里都不打印 Token 原文，只报「已保存（长度 N）」；
- 本模块的 :func:`check_connection` 会**用 Token 发一次真实的只读请求**（`server-time`），
  不为了「看起来连上了」而伪造结论：拿不到就如实说拿不到。
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .credentials import CredentialError, delete_token, load_token, save_token
from .keyboard_settings import (
    KeyboardSettingsDraft,
    _assign,
    _atomic_write,
    _leading_comments,
    _read_for_update,
    _section_for_update,
    load_draft,
    save_draft,
    validate_draft,
)

DEFAULT_BASE_URL = "http://127.0.0.1:8000/api/v1"
DEVICE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
MIN_TOKEN_LENGTH = 8
MAX_TOKEN_LENGTH = 512

# 注入点：测试里替换成假的 HTTP 调用，避免真联网。
HttpGet = Callable[[str, dict[str, str], float], tuple[int, dict[str, Any]]]


class ClientSettingsError(ValueError):
    """客户端配置非法；消息为中文，可直接显示在界面上。"""


# ------------------------------------------------------------------ 草稿


@dataclass
class ClientDraft:
    """一屏配置：服务器 + 设备 + 键盘。

    ``token`` 只在内存里流转，**不会**写进 YAML；为空表示「不修改已保存的 Token」。
    """

    base_url: str = DEFAULT_BASE_URL
    device_id: str = ""
    keyboard: KeyboardSettingsDraft | None = None
    token: str = ""

    def keyboard_draft(self) -> KeyboardSettingsDraft:
        return self.keyboard if self.keyboard is not None else KeyboardSettingsDraft()


def load_client_draft(config_path: str | Path) -> ClientDraft:
    """读取配置文件里的 server 段与 keyboard 段；文件不存在时用默认值。"""
    path = Path(config_path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ClientDraft(keyboard=KeyboardSettingsDraft())
    except OSError as error:
        raise ClientSettingsError(f"读取配置文件失败：{error}") from None

    import yaml  # 与 keyboard_settings 共用同一依赖

    try:
        raw = yaml.safe_load(text) or {}
    except yaml.YAMLError as error:
        raise ClientSettingsError(f"配置文件 YAML 解析失败：{error}") from None
    if not isinstance(raw, dict):
        raise ClientSettingsError("配置文件顶层必须是映射（键值对）")

    server = raw.get("server")
    server = server if isinstance(server, dict) else {}
    base_url = server.get("base_url")
    device_id = server.get("device_id")
    if base_url is not None and not isinstance(base_url, str):
        raise ClientSettingsError("server.base_url 必须是字符串")
    if device_id is not None and not isinstance(device_id, str):
        raise ClientSettingsError("server.device_id 必须是字符串")
    return ClientDraft(
        base_url=(base_url or DEFAULT_BASE_URL).strip(),
        device_id=(device_id or "").strip(),
        keyboard=load_draft(path),
    )


# ------------------------------------------------------------------ 校验


def validate_client_draft(draft: ClientDraft) -> None:
    """校验服务器段与键盘段；问题一律抛 :class:`ClientSettingsError`。"""
    base_url = (draft.base_url or "").strip()
    if not base_url:
        raise ClientSettingsError("服务器地址不能为空（形如 http://127.0.0.1:8000/api/v1）")
    parsed = urllib.parse.urlsplit(base_url)
    if parsed.scheme not in {"http", "https"}:
        raise ClientSettingsError(f"服务器地址必须以 http:// 或 https:// 开头（当前：{base_url}）")
    if not parsed.netloc:
        raise ClientSettingsError(f"服务器地址缺少主机名（当前：{base_url}）")
    if parsed.query or parsed.fragment:
        raise ClientSettingsError("服务器地址不要带查询串或锚点")

    device_id = (draft.device_id or "").strip()
    if not DEVICE_ID_PATTERN.fullmatch(device_id):
        raise ClientSettingsError(
            "设备 ID 只能包含字母、数字、下划线与连字符，长度 1-40（由管理台创建设备时生成）"
        )

    validate_draft(draft.keyboard_draft())

    if draft.token:
        token = draft.token.strip()
        if not token:
            raise ClientSettingsError("Token 不能只有空白字符")
        if any(ch.isspace() for ch in token):
            raise ClientSettingsError("Token 中间不能有空白（请确认没有复制多余的换行/空格）")
        if not MIN_TOKEN_LENGTH <= len(token) <= MAX_TOKEN_LENGTH:
            raise ClientSettingsError(
                f"Token 长度应在 {MIN_TOKEN_LENGTH}-{MAX_TOKEN_LENGTH} 之间，当前 {len(token)}"
            )


# ------------------------------------------------------------------ 保存


def save_client_draft(config_path: str | Path, draft: ClientDraft) -> list[str]:
    """保存草稿，返回改动点列表。

    - ``server.base_url`` / ``server.device_id`` 写进 YAML；
    - 键盘段交给 :func:`save_draft`（它会保留文件头注释与其它键）；
    - **Token 不进 YAML**：只写系统凭据库，失败时抛 :class:`ClientSettingsError`。
    """
    validate_client_draft(draft)
    path = Path(config_path)
    changes = _save_server(path, draft.base_url.strip(), draft.device_id.strip())
    changes += save_draft(path, draft.keyboard_draft())

    if draft.token:
        try:
            save_token(draft.device_id.strip(), draft.token.strip())
        except CredentialError as error:
            raise ClientSettingsError(f"Token 保存失败：{error}") from None
        changes.append("token（系统凭据库，未写入配置文件）")
    return changes


def _save_server(path: Path, base_url: str, device_id: str) -> list[str]:
    data, original_text = _read_for_update(path)
    server = _section_for_update(data, "server")
    changes: list[str] = []
    _assign(server, "base_url", base_url, "server.base_url", changes)
    _assign(server, "device_id", device_id, "server.device_id", changes)
    if not changes:
        return []
    data["server"] = server
    _atomic_write(path, data, header=_leading_comments(original_text))
    return changes


# ------------------------------------------------------------------ 凭据


def stored_token_state(device_id: str) -> tuple[str | None, str]:
    """读系统凭据库里的 Token，返回 ``(token, 供界面显示的状态文案)``。

    只返回长度，不把原文交给界面显示（界面自己决定要不要展开用户新输入的 Token）。
    """
    if not device_id:
        return None, "未填写设备 ID，无法查凭据"
    try:
        token = load_token(device_id)
    except CredentialError as error:
        return None, f"读取凭据失败：{error}"
    if not token:
        return None, "未保存 Token（保存后写入系统凭据库，不写配置文件）"
    return token, f"已保存 Token（长度 {len(token)}，存于系统凭据库）"


def forget_token(device_id: str) -> bool:
    """删除已保存的 Token；返回是否真的删掉了。"""
    return delete_token(device_id)


# ------------------------------------------------------------------ 连通性

# 常见状态码 → 中文含义（界面直接显示，不用用户去查文档）
_STATUS_HINTS: dict[int, str] = {
    400: "请求格式被拒（服务器地址可能少了 /api/v1）",
    401: "Token 无效或已撤销，请在管理台重新生成",
    403: "没有权限（检查设备 ID 与 Token 是否属于同一台设备）",
    404: "设备不存在（设备 ID 填错，或设备已被删除）",
    409: "请求被判定为重放（本机时间偏差过大时可能发生）",
    429: "请求太频繁，被限流了",
    500: "服务器内部错误",
    502: "网关错误（反向代理连不上后端）",
    503: "服务不可用（后端还没起来或正在重启）",
}


@dataclass(frozen=True)
class ConnectionReport:
    """一次连通性探测的结果；``ok`` 只有在「能连上且 Token 通过鉴权」时才为真。"""

    ok: bool
    detail: str
    http_status: int | None = None
    version: str | None = None
    latency_ms: int | None = None


def check_connection(
    base_url: str,
    device_id: str,
    token: str | None,
    *,
    timeout: float = 8.0,
    http_get: HttpGet | None = None,
) -> ConnectionReport:
    """探测服务器：先无鉴权探活，再用 Token 打一次只读的 ``server-time``。

    返回的文案直接给界面用；任何一步失败都如实说明是哪一步、为什么。
    """
    get = http_get or _default_get
    base = base_url.strip().rstrip("/")
    origin = base[: -len("/api/v1")] if base.endswith("/api/v1") else base
    started = time.monotonic()

    try:
        status, health = get(f"{origin}/healthz", {}, timeout)
    except (urllib.error.URLError, OSError, TimeoutError) as error:
        reason = getattr(error, "reason", error)
        return ConnectionReport(ok=False, detail=f"连不上服务器：{reason}")
    latency = int((time.monotonic() - started) * 1000)
    if status != 200:
        return ConnectionReport(
            ok=False,
            detail=f"服务器返回 {status}：{_STATUS_HINTS.get(status, '非预期的状态码')}",
            http_status=status,
            latency_ms=latency,
        )
    version = health.get("version") if isinstance(health, dict) else None
    version_text = f" · v{version}" if isinstance(version, str) and version else ""

    if not token:
        return ConnectionReport(
            ok=False,
            detail=f"能连上服务器{version_text}，但本机还没有 Token（填好后点保存）",
            http_status=200,
            version=version if isinstance(version, str) else None,
            latency_ms=latency,
        )
    if not DEVICE_ID_PATTERN.fullmatch((device_id or "").strip()):
        return ConnectionReport(
            ok=False,
            detail=f"能连上服务器{version_text}，但设备 ID 未填写或格式不对",
            http_status=200,
            version=version if isinstance(version, str) else None,
            latency_ms=latency,
        )

    headers = {
        "Authorization": f"Bearer {token.strip()}",
        "X-Timestamp": str(int(time.time())),
        "X-Nonce": uuid.uuid4().hex,
    }
    try:
        status, body = get(f"{base}/devices/{device_id.strip()}/server-time", headers, timeout)
    except (urllib.error.URLError, OSError, TimeoutError) as error:
        reason = getattr(error, "reason", error)
        return ConnectionReport(ok=False, detail=f"鉴权请求失败：{reason}")
    latency = int((time.monotonic() - started) * 1000)

    if status != 200:
        return ConnectionReport(
            ok=False,
            detail=f"{_STATUS_HINTS.get(status, f'鉴权请求返回 {status}')}",
            http_status=status,
            version=version if isinstance(version, str) else None,
            latency_ms=latency,
        )

    skew = ""
    server_time = body.get("server_time") if isinstance(body, dict) else None
    if isinstance(server_time, int):
        offset = server_time - int(time.time())
        if abs(offset) >= 3:
            skew = f" · 本机时间偏差 {offset:+d}s（建议校准）"
    return ConnectionReport(
        ok=True,
        detail=f"已连接{version_text} · 鉴权通过 · {latency} ms{skew}",
        http_status=200,
        version=version if isinstance(version, str) else None,
        latency_ms=latency,
    )


def _default_get(url: str, headers: dict[str, str], timeout: float) -> tuple[int, dict[str, Any]]:
    """默认的 HTTP GET：只接受 JSON，错误码也返回（不抛 HTTPError）。"""
    request = urllib.request.Request(  # noqa: S310 - URL 来自用户在界面里填的服务器地址
        url, method="GET"
    )
    request.add_header("Accept", "application/json")
    for key, value in headers.items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            raw = response.read().decode("utf-8")
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        try:
            return error.code, json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            return error.code, {}


__all__ = [
    "ClientDraft",
    "ClientSettingsError",
    "ConnectionReport",
    "DEFAULT_BASE_URL",
    "check_connection",
    "forget_token",
    "load_client_draft",
    "save_client_draft",
    "stored_token_state",
    "validate_client_draft",
]
