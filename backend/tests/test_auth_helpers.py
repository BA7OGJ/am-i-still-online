"""鉴权辅助模块的精细化单元测试（nonce 缓存、base62、限流重置）。"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.auth.ratelimit import SlidingWindowLimiter
from app.auth.replay import NonceCache
from app.auth.tokens import _to_base62, hash_token
from app.config import RateLimit
from app.db.models import DeviceToken
from tests.conftest import DeviceAuth, post_heartbeat


def _error_code(response) -> str:
    return response.json()["error"]["code"]


def test_base62_zero_value() -> None:
    assert _to_base62(b"\x00") == "0"
    assert _to_base62(b"\x01").isdigit()


def test_nonce_cache_overflow_clears() -> None:
    cache = NonceCache(max_items=2)
    cache.remember("dev", "a" * 16, 100.0)
    cache.remember("dev", "b" * 16, 100.0)
    cache.remember("dev", "c" * 16, 100.0)  # 触发清空分支
    assert cache.seen_before("dev", "a" * 16, 100.0, 60) is False


def test_nonce_cache_prunes_expired_entries() -> None:
    cache = NonceCache()
    cache.remember("dev", "d" * 16, 100.0)
    # 超过窗口后被裁剪，不再算重复。
    assert cache.seen_before("dev", "d" * 16, 200.0, 60) is False
    cache.reset()
    assert cache.seen_before("dev", "d" * 16, 200.0, 60) is False


def test_nonce_replay_detected_from_database(client: TestClient, device: DeviceAuth) -> None:
    nonce = uuid.uuid4().hex
    assert post_heartbeat(client, device, seq=500, nonce=nonce).status_code == 200

    # 清空进程内缓存，强制走数据库回查路径（模拟进程重启后的重放）。
    client.app.state.nonce_cache.reset()
    replay = post_heartbeat(client, device, seq=501, nonce=nonce)
    assert replay.status_code == 401
    assert _error_code(replay) == "nonce_replayed"


def test_token_pointing_to_missing_device_is_rejected(
    client: TestClient, db: Session
) -> None:
    raw = "pst_" + "z" * 43
    db.execute(text("PRAGMA foreign_keys=OFF"))
    db.add(
        DeviceToken(
            id="tok_orphan",
            device_id="dev_missing",
            token_hash=hash_token(raw),
            prefix=raw[:8],
            created_at=1,
        )
    )
    db.commit()
    response = client.post(
        "/api/v1/devices/dev_missing/heartbeat",
        json={"seq": 1},
        headers={
            "Authorization": f"Bearer {raw}",
            "X-Timestamp": "1",
            "X-Nonce": uuid.uuid4().hex,
        },
    )
    assert response.status_code == 401


def test_rate_limiter_reset_restores_capacity() -> None:
    limiter = SlidingWindowLimiter()
    limit = RateLimit(times=1, seconds=60)
    assert limiter.hit("device", limit, now=1.0)[0] is True
    assert limiter.hit("device", limit, now=1.0)[0] is False
    limiter.reset()
    assert limiter.hit("device", limit, now=1.0)[0] is True
