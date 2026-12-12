"""限流测试（进程内滑动窗口）。"""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from app.auth.ratelimit import SlidingWindowLimiter
from app.config import RateLimit, Settings
from app.main import create_app

DATA_DIR = Path(__file__).resolve().parents[1] / ".pytest_data"
ADMIN = {"Authorization": "Bearer adm-token-for-tests-only"}


def _settings(public_times: int, ingest_times: int) -> Settings:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db_path = DATA_DIR / f"ratelimit-{uuid.uuid4().hex}.db"
    return Settings(
        db_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
        auto_migrate=False,
        admin_token="adm-token-for-tests-only",
        log_level="warning",
        public_limit=RateLimit(times=public_times, seconds=60),
        ingest_limit=RateLimit(times=ingest_times, seconds=60),
    )


def test_limiter_unit() -> None:
    limiter = SlidingWindowLimiter()
    limit = RateLimit(times=2, seconds=10)
    assert limiter.hit("k", limit, now=100.0)[0] is True
    assert limiter.hit("k", limit, now=101.0)[0] is True
    allowed, retry_after = limiter.hit("k", limit, now=102.0)
    assert allowed is False
    assert retry_after >= 1
    # 窗口过去后恢复。
    assert limiter.hit("k", limit, now=115.0)[0] is True


def test_public_rate_limit_returns_429() -> None:
    with TestClient(create_app(_settings(public_times=2, ingest_times=100))) as client:
        assert client.get("/api/v1/public/presence").status_code == 200
        assert client.get("/api/v1/public/presence").status_code == 200
        response = client.get("/api/v1/public/presence")
        assert response.status_code == 429
        assert response.json()["error"]["code"] == "rate_limited"
        assert int(response.headers["Retry-After"]) >= 1


def test_ingest_rate_limit_returns_429() -> None:
    with TestClient(create_app(_settings(public_times=100, ingest_times=2))) as client:
        created = client.post(
            "/api/v1/admin/devices",
            json={"slug": "rl", "display_name": "测试", "kind": "desktop", "platform": "windows"},
            headers=ADMIN,
        ).json()
        device_id = created["device"]["id"]
        token = created["token"]
        for seq in range(2):
            response = client.post(
                f"/api/v1/devices/{device_id}/heartbeat",
                json={"seq": seq},
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-Timestamp": "1",
                    "X-Nonce": uuid.uuid4().hex,
                },
            )
            # 时间戳必然不合法（401）也会计入限流：这里只关心第 3 次返回 429。
            assert response.status_code in {200, 401}
        third = client.post(
            f"/api/v1/devices/{device_id}/heartbeat",
            json={"seq": 99},
            headers={
                "Authorization": f"Bearer {token}",
                "X-Timestamp": "1",
                "X-Nonce": uuid.uuid4().hex,
            },
        )
        assert third.status_code == 429
