"""上报：HTTPS 发送、防重放头、状态码分类、时钟校正。

- 每次请求都带 `X-Timestamp` 与 `X-Nonce`，`seq` 由队列统一分配。
- 服务端返回 409 视为「重复上报」，客户端按成功处理（幂等）。
- 失败分类供上层决定「重试 / 丢弃 / 暂停」，不做无限重试。
"""

from __future__ import annotations

import json
import secrets
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Literal, Protocol

from .config import ServerConfig
from .queue import ItemKind, QueuedItem

MAX_CLOCK_SKEW_SECONDS = 120
CLIENT_VERSION = "0.1.0"

ENDPOINTS: dict[ItemKind, str] = {
    "heartbeat": "/devices/{device_id}/heartbeat",
    "fields": "/devices/{device_id}/fields",
    "keyboard": "/devices/{device_id}/keyboard",
    "offline": "/devices/{device_id}/offline",
}

OutcomeKind = Literal[
    "ok",
    "duplicate",
    "unauthorized",
    "forbidden",
    "invalid",
    "rate_limited",
    "transient",
    "clock_skew",
]

# 这些 403 只表示「某个通道被服务端关闭」，不代表设备被封禁。
CHANNEL_DISABLED_CODES: frozenset[str] = frozenset(
    {"keyboard_disabled", "keyboard_window_invalid"}
)


@dataclass(frozen=True, slots=True)
class HttpResult:
    status: int | None
    body: bytes = b""
    error: str | None = None


class HttpTransport(Protocol):
    def post(
        self,
        url: str,
        body: bytes,
        headers: dict[str, str],
        timeout: float,
        verify_tls: bool,
    ) -> HttpResult: ...


class UrllibTransport:
    """标准库实现，避免客户端引入额外依赖。"""

    def post(
        self,
        url: str,
        body: bytes,
        headers: dict[str, str],
        timeout: float,
        verify_tls: bool,
    ) -> HttpResult:
        context = ssl.create_default_context()
        if not verify_tls:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        # URL 来自经校验的配置，且只允许 http(s)。
        request = urllib.request.Request(  # noqa: S310
            url, data=body, headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(  # noqa: S310
                request, timeout=timeout, context=context
            ) as response:
                return HttpResult(status=int(response.status), body=response.read(4096))
        except urllib.error.HTTPError as error:
            return HttpResult(status=int(error.code), body=error.read(4096))
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            return HttpResult(status=None, error=str(error))


@dataclass(frozen=True, slots=True)
class SendOutcome:
    kind: OutcomeKind
    status: int | None = None
    retry_after: int | None = None
    server_time: int | None = None
    detail: str | None = None


@dataclass
class Clock:
    """本地时钟 + 服务端偏移校正（docs/06 §7）。"""

    offset_seconds: int = 0
    _last_offset: int = field(default=0, repr=False)

    def now(self) -> int:
        return int(time.time()) + self.offset_seconds

    def observe_server_time(self, server_time: int, local_time: float | None = None) -> int:
        local = int(local_time if local_time is not None else time.time())
        self._last_offset = server_time - local
        if abs(self._last_offset) > MAX_CLOCK_SKEW_SECONDS:
            # 偏移过大时不修正 observed_at，交给上层暂停上报（避免被判重放）。
            return self._last_offset
        if abs(self._last_offset) > 60:
            self.offset_seconds = self._last_offset
        return self._last_offset

    @property
    def last_offset(self) -> int:
        return self._last_offset

    @property
    def skew_too_large(self) -> bool:
        return abs(self._last_offset) > MAX_CLOCK_SKEW_SECONDS


class Uploader:
    def __init__(
        self,
        server: ServerConfig,
        token: str,
        *,
        transport: HttpTransport | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._server = server
        self._token = token
        self._transport = transport or UrllibTransport()
        self._clock = clock or Clock()

    @property
    def clock(self) -> Clock:
        return self._clock

    def endpoint(self, kind: ItemKind) -> str:
        return f"{self._server.base_url}{ENDPOINTS[kind].format(device_id=self._server.device_id)}"

    def build_headers(self, now: int | None = None) -> dict[str, str]:
        timestamp = self._clock.now() if now is None else now
        return {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": f"presence-client/{CLIENT_VERSION}",
            "X-Timestamp": str(timestamp),
            "X-Nonce": secrets.token_hex(16),
        }

    def send(self, item: QueuedItem) -> SendOutcome:
        body = dict(item.payload)
        body["seq"] = item.seq
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = self.build_headers()
        result = self._transport.post(
            self.endpoint(item.kind),
            encoded,
            headers,
            self._server.timeout_seconds,
            self._server.verify_tls,
        )
        return self._classify(item, result)

    # ------------------------------------------------------------------ 内部
    def _classify(self, item: QueuedItem, result: HttpResult) -> SendOutcome:
        if result.status is None:
            return SendOutcome(kind="transient", detail=result.error or "network_error")

        status = result.status
        payload = _decode_json(result.body)
        server_time = payload.get("server_time") if isinstance(payload, dict) else None

        if status in (200, 201, 204):
            if isinstance(server_time, int):
                offset = self._clock.observe_server_time(server_time)
                if abs(offset) > MAX_CLOCK_SKEW_SECONDS:
                    return SendOutcome(
                        kind="clock_skew",
                        status=status,
                        server_time=server_time,
                        detail="本地与服务端时间相差过大",
                    )
            return SendOutcome(kind="ok", status=status, server_time=server_time)
        if status == 409:
            return SendOutcome(kind="duplicate", status=status)
        if status == 401:
            return SendOutcome(kind="unauthorized", status=status, detail="Token 无效或已撤销")
        if status == 403:
            # 403 有两种含义，必须区分：
            # 1) 设备级封禁（enabled=false / 上报已暂停）→ 整个客户端暂停；
            # 2) 单通道被服务端关闭（如 settings.keyboard.enabled=false）→ 只丢弃这一条，
            #    不能因为「键盘没开」把心跳和字段全停掉。
            code = _error_code(result.body)
            if code in CHANNEL_DISABLED_CODES:
                return SendOutcome(
                    kind="invalid", status=status, detail=f"通道被服务端关闭（{code}）"
                )
            suffix = f"（{code}）" if code else ""
            return SendOutcome(
                kind="forbidden", status=status, detail=f"设备已停止上报{suffix}"
            )
        if status in (400, 404, 413, 422):
            return SendOutcome(kind="invalid", status=status, detail="请求被拒绝（客户端数据非法）")
        if status == 429:
            retry_after = _retry_after(result.body)
            return SendOutcome(kind="rate_limited", status=status, retry_after=retry_after)
        return SendOutcome(kind="transient", status=status, detail=f"HTTP {status}")


def _decode_json(body: bytes) -> object:
    if not body:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def _error_code(body: bytes) -> str | None:
    """服务端错误体形如 ``{"error": {"code": ...}}``；取不到返回 None。"""
    payload = _decode_json(body)
    if not isinstance(payload, dict):
        return None
    error = payload.get("error")
    if isinstance(error, dict):
        code = error.get("code")
        if isinstance(code, str):
            return code
    return None


def _retry_after(body: bytes) -> int | None:
    payload = _decode_json(body)
    if isinstance(payload, dict):
        value = payload.get("retry_after")
        if isinstance(value, int):
            return max(1, value)
    return None
