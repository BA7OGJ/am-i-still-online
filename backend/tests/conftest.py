"""测试夹具。

- 每个测试用独立的临时 SQLite 文件（**只使用合成数据**）。
- 临时文件放在仓库内 `.pytest_data/`（沙箱允许写入；不使用系统临时目录）。
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import RateLimit, Settings
from app.main import create_app

BASE_DIR = Path(__file__).resolve().parents[1]
TEST_DATA_DIR = BASE_DIR / ".pytest_data"

ADMIN_TOKEN = "adm-token-for-tests-only"
ADMIN_HEADERS = {"Authorization": f"Bearer {ADMIN_TOKEN}"}


@dataclass(frozen=True)
class DeviceAuth:
    id: str
    token: str
    slug: str = "test-device"


@pytest.fixture()
def settings() -> Settings:
    TEST_DATA_DIR.mkdir(parents=True, exist_ok=True)
    db_path = TEST_DATA_DIR / f"test-{uuid.uuid4().hex}.db"
    return Settings(
        db_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
        auto_migrate=False,
        admin_token=ADMIN_TOKEN,
        max_body_bytes=16 * 1024,
        clock_skew_seconds=120,
        nonce_ttl_seconds=60,
        log_level="warning",
        ingest_limit=RateLimit(times=10_000, seconds=60),
        public_limit=RateLimit(times=10_000, seconds=60),
    )


@pytest.fixture()
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture()
def client(app) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture()
def db(client: TestClient) -> Iterator[Session]:
    session_factory = client.app.state.sessionmaker
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def create_device(
    client: TestClient,
    *,
    slug: str = "test-device",
    display_name: str = "测试设备",
    kind: str = "desktop",
    platform: str = "windows",
) -> DeviceAuth:
    response = client.post(
        "/api/v1/admin/devices",
        json={
            "slug": slug,
            "display_name": display_name,
            "kind": kind,
            "platform": platform,
        },
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    return DeviceAuth(id=payload["device"]["id"], token=payload["token"], slug=slug)


@pytest.fixture()
def device(client: TestClient) -> DeviceAuth:
    return create_device(client)


def make_headers(*, timestamp: int | None = None, nonce: str | None = None) -> dict[str, str]:
    return {
        "X-Timestamp": str(int(time.time()) if timestamp is None else timestamp),
        "X-Nonce": nonce or uuid.uuid4().hex,
    }


def device_headers(auth: DeviceAuth, **kwargs: object) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {auth.token}"}
    headers.update(make_headers(**kwargs))  # type: ignore[arg-type]
    return headers


def post_fields(
    client: TestClient,
    auth: DeviceAuth,
    fields: dict[str, object],
    *,
    seq: int = 1,
    observed_at: int | None = None,
    timestamp: int | None = None,
    nonce: str | None = None,
    extra_headers: dict[str, str] | None = None,
):
    body: dict[str, object] = {"seq": seq, "fields": fields}
    if observed_at is not None:
        body["observed_at"] = observed_at
    headers = device_headers(auth, timestamp=timestamp, nonce=nonce)
    if extra_headers:
        headers.update(extra_headers)
    return client.post(f"/api/v1/devices/{auth.id}/fields", json=body, headers=headers)


def post_heartbeat(
    client: TestClient,
    auth: DeviceAuth,
    *,
    seq: int = 1,
    timestamp: int | None = None,
    nonce: str | None = None,
):
    headers = device_headers(auth, timestamp=timestamp, nonce=nonce)
    return client.post(
        f"/api/v1/devices/{auth.id}/heartbeat",
        json={"seq": seq, "client_version": "0.1.0"},
        headers=headers,
    )


def public_payload(client: TestClient) -> dict:
    response = client.get("/api/v1/public/presence")
    assert response.status_code == 200, response.text
    return response.json()
