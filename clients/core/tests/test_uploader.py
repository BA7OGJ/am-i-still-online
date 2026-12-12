"""上报层测试：请求头、状态码分类、时钟校正。"""

from __future__ import annotations

import json

from presence_client_core.config import ServerConfig
from presence_client_core.queue import QueuedItem
from presence_client_core.uploader import (
    MAX_CLOCK_SKEW_SECONDS,
    Clock,
    HttpResult,
    Uploader,
)


class FakeTransport:
    def __init__(self, result: HttpResult) -> None:
        self.result = result
        self.calls: list[tuple[str, bytes, dict[str, str]]] = []

    def post(
        self,
        url: str,
        body: bytes,
        headers: dict[str, str],
        timeout: float,
        verify_tls: bool,
    ) -> HttpResult:
        self.calls.append((url, body, headers))
        return self.result


SERVER = ServerConfig(base_url="https://example.com/api/v1", device_id="dev_1")


def _item(kind: str = "fields") -> QueuedItem:
    return QueuedItem(
        seq=7,
        kind=kind,  # type: ignore[arg-type]
        payload={"observed_at": 100, "fields": {"cpu_percent": 1.0}},
        created_at=100,
    )


def test_headers_include_auth_and_replay_protection() -> None:
    transport = FakeTransport(HttpResult(status=201, body=b'{"ok":true}'))
    uploader = Uploader(SERVER, "pst_testtoken", transport=transport)
    outcome = uploader.send(_item())

    url, body, headers = transport.calls[0]
    assert url == "https://example.com/api/v1/devices/dev_1/fields"
    assert headers["Authorization"] == "Bearer pst_testtoken"
    assert headers["X-Timestamp"].isdigit()
    assert len(headers["X-Nonce"]) == 32
    assert json.loads(body)["seq"] == 7
    assert outcome.kind == "ok"


def test_endpoints_by_kind() -> None:
    uploader = Uploader(SERVER, "pst_x")
    assert uploader.endpoint("heartbeat").endswith("/devices/dev_1/heartbeat")
    assert uploader.endpoint("keyboard").endswith("/devices/dev_1/keyboard")
    assert uploader.endpoint("offline").endswith("/devices/dev_1/offline")


def test_duplicate_is_treated_as_success() -> None:
    transport = FakeTransport(HttpResult(status=409, body=b'{"error":{"code":"duplicate_seq"}}'))
    uploader = Uploader(SERVER, "pst_x", transport=transport)
    assert uploader.send(_item()).kind == "duplicate"


def test_unauthorized_forbidden_invalid_and_ratelimit() -> None:
    cases = {
        401: "unauthorized",
        403: "forbidden",
        422: "invalid",
        500: "transient",
        503: "transient",
    }
    for status, expected in cases.items():
        transport = FakeTransport(HttpResult(status=status))
        uploader = Uploader(SERVER, "pst_x", transport=transport)
        assert uploader.send(_item()).kind == expected, status


def test_channel_disabled_403_does_not_pause_whole_client() -> None:
    """服务端关掉某个通道（如 keyboard）时只丢这一条，不能当成设备封禁。"""
    body = b'{"error": {"code": "keyboard_disabled", "message": "keyboard off"}}'
    transport = FakeTransport(HttpResult(status=403, body=body))
    uploader = Uploader(SERVER, "pst_x", transport=transport)
    outcome = uploader.send(_item())
    assert outcome.kind == "invalid"
    assert "keyboard_disabled" in (outcome.detail or "")

    blocked = b'{"error": {"code": "device_disabled", "message": "device off"}}'
    transport = FakeTransport(HttpResult(status=403, body=blocked))
    uploader = Uploader(SERVER, "pst_x", transport=transport)
    assert uploader.send(_item()).kind == "forbidden"


def test_rate_limit_accepts_retry_after() -> None:
    transport = FakeTransport(HttpResult(status=429, body=b'{"retry_after": 42}'))
    uploader = Uploader(SERVER, "pst_x", transport=transport)
    outcome = uploader.send(_item())
    assert outcome.kind == "rate_limited"
    assert outcome.retry_after == 42


def test_network_error_is_transient() -> None:
    transport = FakeTransport(HttpResult(status=None, error="timeout"))
    uploader = Uploader(SERVER, "pst_x", transport=transport)
    outcome = uploader.send(_item())
    assert outcome.kind == "transient"
    assert outcome.detail == "timeout"


def test_clock_offsets_small_skew() -> None:
    clock = Clock()
    offset = clock.observe_server_time(server_time=1_700_000_090, local_time=1_700_000_000)
    assert offset == 90
    assert clock.offset_seconds == 90
    assert clock.skew_too_large is False


def test_clock_ignores_tiny_skew() -> None:
    clock = Clock()
    clock.observe_server_time(server_time=1_700_000_000, local_time=1_700_000_000)
    assert clock.offset_seconds == 0


def test_large_skew_reported_as_clock_skew() -> None:
    clock = Clock()
    # 直接观察时间差（不依赖真实网络）
    offset = clock.observe_server_time(int(__import__("time").time()) + MAX_CLOCK_SKEW_SECONDS + 10)
    assert abs(offset) > MAX_CLOCK_SKEW_SECONDS
    assert clock.skew_too_large is True
