"""键盘接入测试：严格 schema、拒绝字符、限流、非回环不监听。"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

import pytest

from presence_client_core.config import KeyboardConfig
from presence_client_core.keyboard_ingest import (
    KeyboardPayloadError,
    KeyboardReceiver,
    parse_counts,
)

VALID = {
    "schema": "kbd-count/v1",
    "ts": 1_700_000_000,
    "total_in_window": 3120,
    "window_seconds": 900,
    "last_1m": 41,
    "last_5m": 210,
    "last_15m": 690,
    "last_activity_at": 1_699_999_995,
}


def test_valid_payload_parsed() -> None:
    counts = parse_counts(json.dumps(VALID).encode(), now=1_700_000_001)
    assert counts.total_in_window == 3120
    assert counts.last_1m == 41
    assert counts.received_at == 1_700_000_001
    assert counts.as_payload()["window_seconds"] == 900


@pytest.mark.parametrize(
    "mutation",
    [
        {"text": "abc"},
        {"keys": [1, 2, 3]},
        {"schema": "kbd-count/v2"},
        {"total_in_window": "3120"},
        {"window_seconds": 10},
        {"last_1m": 500, "last_5m": 400},
        {"last_15m": 999999},
        {"last_activity_at": "yesterday"},
        {"total_in_window": True},
    ],
)
def test_invalid_payloads_rejected(mutation: dict[str, object]) -> None:
    payload = {**VALID, **mutation}
    with pytest.raises(KeyboardPayloadError):
        parse_counts(json.dumps(payload).encode())


def test_non_json_and_oversize_rejected() -> None:
    with pytest.raises(KeyboardPayloadError):
        parse_counts(b"not json")
    with pytest.raises(KeyboardPayloadError):
        parse_counts(b"x" * 2048)


def _receiver(max_per_second: int = 5) -> KeyboardReceiver:
    config = KeyboardConfig(
        enabled=True,
        listen_host="127.0.0.1",
        listen_port=0,
        max_per_second=max_per_second,
    )
    return KeyboardReceiver(config)


def _post(address: tuple[str, int], payload: dict[str, object], *, key: str | None = None):
    body = json.dumps(payload).encode()
    request = urllib.request.Request(
        f"http://{address[0]}:{address[1]}/counts",
        data=body,
        headers={"Content-Type": "application/json", **({"X-Local-Key": key} if key else {})},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=3) as response:  # noqa: S310
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def test_receiver_accepts_valid_and_rejects_strings() -> None:
    receiver = _receiver()
    receiver.start()
    try:
        address = receiver.address
        assert address is not None
        assert address[0] == "127.0.0.1"

        assert _post(address, VALID) == 200
        latest = receiver.latest(max_age_seconds=60)
        assert latest is not None
        assert latest.last_1m == 41

        assert _post(address, {**VALID, "text": "secret"}) == 400
        # 拒绝不会覆盖已接受的最新值。
        assert receiver.latest(max_age_seconds=60) is not None
        assert receiver.stats()["rejected"] == 1
    finally:
        receiver.stop()


def test_receiver_requires_local_key_when_configured() -> None:
    config = KeyboardConfig(
        enabled=True, listen_host="127.0.0.1", listen_port=0, local_key="local-secret"
    )
    receiver = KeyboardReceiver(config)
    receiver.start()
    try:
        address = receiver.address
        assert address is not None
        assert _post(address, VALID) == 403
        assert _post(address, VALID, key="wrong") == 403
        assert _post(address, VALID, key="local-secret") == 200
    finally:
        receiver.stop()


def test_receiver_rate_limits() -> None:
    receiver = _receiver(max_per_second=1)
    receiver.start()
    try:
        address = receiver.address
        assert address is not None
        assert _post(address, VALID) == 200
        assert _post(address, VALID) == 429
    finally:
        receiver.stop()


def test_latest_expires() -> None:
    config = KeyboardConfig(listen_port=0, max_age_seconds=10)
    now = [1_000.0]
    receiver = KeyboardReceiver(config, now=lambda: now[0])
    receiver.start()
    try:
        address = receiver.address
        assert address is not None
        assert _post(address, VALID) == 200
        assert receiver.latest() is not None
        now[0] += 20
        assert receiver.latest() is None
    finally:
        receiver.stop()


def test_unknown_path_returns_404() -> None:
    receiver = _receiver()
    receiver.start()
    try:
        address = receiver.address
        assert address is not None
        request = urllib.request.Request(
            f"http://{address[0]}:{address[1]}/other", data=b"{}", method="POST"
        )
        try:
            urllib.request.urlopen(request, timeout=3)  # noqa: S310
            status = 200
        except urllib.error.HTTPError as error:
            status = error.code
        assert status == 404
    finally:
        receiver.stop()


def test_received_at_uses_clock() -> None:
    counts = parse_counts(json.dumps(VALID).encode(), now=int(time.time()))
    assert counts.received_at > 0
