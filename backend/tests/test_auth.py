"""鉴权、防重放与幂等测试（隐私与鉴权模块要求覆盖率 ≥ 95%）。"""

from __future__ import annotations

import time
import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import DeviceToken
from tests.conftest import (
    ADMIN_HEADERS,
    ADMIN_TOKEN,
    DeviceAuth,
    create_device,
    device_headers,
    make_headers,
    post_fields,
    post_heartbeat,
)


def _error(response) -> str:
    return response.json()["error"]["code"]


# ---------------------------------------------------------------- 设备 Token


def test_missing_authorization(client: TestClient, device: DeviceAuth) -> None:
    response = client.post(
        f"/api/v1/devices/{device.id}/heartbeat",
        json={"seq": 1},
        headers=make_headers(),
    )
    assert response.status_code == 401
    assert _error(response) == "invalid_token"


def test_malformed_authorization(client: TestClient, device: DeviceAuth) -> None:
    headers = make_headers()
    headers["Authorization"] = "Basic abc"
    response = client.post(
        f"/api/v1/devices/{device.id}/heartbeat", json={"seq": 1}, headers=headers
    )
    assert response.status_code == 401


def test_unknown_token(client: TestClient, device: DeviceAuth) -> None:
    headers = make_headers()
    headers["Authorization"] = "Bearer pst_notarealtoken"
    response = client.post(
        f"/api/v1/devices/{device.id}/heartbeat", json={"seq": 1}, headers=headers
    )
    assert response.status_code == 401


def test_token_of_other_device_is_forbidden(
    client: TestClient, device: DeviceAuth
) -> None:
    other = create_device(client, slug="other-device", display_name="另一台")
    headers = device_headers(other)
    response = client.post(
        f"/api/v1/devices/{device.id}/heartbeat", json={"seq": 1}, headers=headers
    )
    assert response.status_code == 403
    assert _error(response) == "device_mismatch"


def test_revoked_token_rejected(
    client: TestClient, device: DeviceAuth, db: Session
) -> None:
    tokens = client.get(
        f"/api/v1/admin/devices/{device.id}/tokens", headers=ADMIN_HEADERS
    ).json()["tokens"]
    token_id = tokens[0]["id"]
    assert (
        client.post(f"/api/v1/admin/tokens/{token_id}/revoke", headers=ADMIN_HEADERS).status_code
        == 200
    )
    response = post_heartbeat(client, device, seq=1)
    assert response.status_code == 401
    assert _error(response) == "token_revoked"


def test_expired_token_rejected(
    client: TestClient, device: DeviceAuth, db: Session
) -> None:
    tokens = client.get(
        f"/api/v1/admin/devices/{device.id}/tokens", headers=ADMIN_HEADERS
    ).json()["tokens"]
    row = db.get(DeviceToken, tokens[0]["id"])
    assert row is not None
    row.expires_at = int(time.time()) - 10
    db.commit()

    response = post_heartbeat(client, device, seq=1)
    assert response.status_code == 401
    assert _error(response) == "token_expired"


def test_disabled_device_is_forbidden(client: TestClient, device: DeviceAuth) -> None:
    assert (
        client.patch(
            f"/api/v1/admin/devices/{device.id}",
            json={"enabled": False},
            headers=ADMIN_HEADERS,
        ).status_code
        == 200
    )
    response = post_heartbeat(client, device, seq=1)
    assert response.status_code == 403
    assert _error(response) == "device_disabled"


# ---------------------------------------------------------------- 防重放


def test_missing_timestamp(client: TestClient, device: DeviceAuth) -> None:
    headers = {"Authorization": f"Bearer {device.token}", "X-Nonce": uuid.uuid4().hex}
    response = client.post(
        f"/api/v1/devices/{device.id}/heartbeat", json={"seq": 1}, headers=headers
    )
    assert response.status_code == 401
    assert _error(response) == "missing_timestamp"


def test_invalid_timestamp(client: TestClient, device: DeviceAuth) -> None:
    headers = {"Authorization": f"Bearer {device.token}", "X-Timestamp": "abc", "X-Nonce": "a" * 16}
    response = client.post(
        f"/api/v1/devices/{device.id}/heartbeat", json={"seq": 1}, headers=headers
    )
    assert response.status_code == 401
    assert _error(response) == "invalid_timestamp"


def test_timestamp_out_of_window(client: TestClient, device: DeviceAuth) -> None:
    response = post_heartbeat(client, device, seq=1, timestamp=int(time.time()) - 300)
    assert response.status_code == 401
    assert _error(response) == "timestamp_out_of_window"


def test_future_timestamp_rejected(client: TestClient, device: DeviceAuth) -> None:
    response = post_heartbeat(client, device, seq=1, timestamp=int(time.time()) + 121)
    assert response.status_code == 401
    assert _error(response) == "timestamp_out_of_window"


def test_missing_nonce(client: TestClient, device: DeviceAuth) -> None:
    headers = {"Authorization": f"Bearer {device.token}", "X-Timestamp": str(int(time.time()))}
    response = client.post(
        f"/api/v1/devices/{device.id}/heartbeat", json={"seq": 1}, headers=headers
    )
    assert response.status_code == 401
    assert _error(response) == "missing_nonce"


def test_invalid_nonce_format(client: TestClient, device: DeviceAuth) -> None:
    response = post_heartbeat(client, device, seq=1, nonce="zz-not-hex")
    assert response.status_code == 401
    assert _error(response) == "invalid_nonce"


def test_nonce_replay_rejected(client: TestClient, device: DeviceAuth) -> None:
    nonce = uuid.uuid4().hex
    first = post_heartbeat(client, device, seq=1, nonce=nonce)
    assert first.status_code == 200
    second = post_heartbeat(client, device, seq=2, nonce=nonce)
    assert second.status_code == 401
    assert _error(second) == "nonce_replayed"


def test_seq_duplicate_returns_409(client: TestClient, device: DeviceAuth) -> None:
    first = post_fields(client, device, {"cpu_percent": 10.0}, seq=7)
    assert first.status_code == 201
    second = post_fields(client, device, {"cpu_percent": 11.0}, seq=7)
    assert second.status_code == 409
    assert _error(second) == "duplicate_seq"


def test_replay_of_identical_request_is_rejected(client: TestClient, device: DeviceAuth) -> None:
    """原样重放（同 seq 同 nonce）必须被拒绝，不能刷新在线状态。"""
    nonce = uuid.uuid4().hex
    body = {"seq": 42, "fields": {"cpu_percent": 5.0}}
    headers = device_headers(device, nonce=nonce)
    first = client.post(f"/api/v1/devices/{device.id}/fields", json=body, headers=headers)
    assert first.status_code == 201
    second = client.post(f"/api/v1/devices/{device.id}/fields", json=body, headers=headers)
    assert second.status_code in {401, 409}


# ---------------------------------------------------------------- 管理员鉴权


def test_admin_requires_token(client: TestClient) -> None:
    response = client.get("/api/v1/admin/devices")
    assert response.status_code == 401
    assert _error(response) == "admin_unauthorized"


def test_admin_rejects_wrong_token(client: TestClient) -> None:
    response = client.get(
        "/api/v1/admin/devices", headers={"Authorization": "Bearer wrong-token"}
    )
    assert response.status_code == 401


def test_admin_token_not_configured() -> None:
    from app.config import Settings
    from app.main import create_app

    settings = Settings(
        db_url="sqlite+pysqlite:///./.pytest_data/no-admin.db",
        auto_migrate=False,
        admin_token=None,
        log_level="warning",
    )
    with TestClient(create_app(settings)) as tmp_client:
        response = tmp_client.get(
            "/api/v1/admin/devices", headers={"Authorization": f"Bearer {ADMIN_TOKEN}"}
        )
    assert response.status_code == 503
    assert _error(response) == "unavailable"
