"""上报接口契约测试。"""

from __future__ import annotations

import json
import time

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Device, DeviceField, FieldDefinition, IngestLog
from tests.conftest import (
    ADMIN_HEADERS,
    DeviceAuth,
    device_headers,
    post_fields,
    post_heartbeat,
    public_payload,
)


def _field_keys(db: Session, device_id: str) -> set[str]:
    db.expire_all()
    rows = db.scalars(select(DeviceField).where(DeviceField.device_id == device_id)).all()
    return {row.field_key for row in rows}


# ---------------------------------------------------------------- 心跳


def test_heartbeat_ok(client: TestClient, device: DeviceAuth, db: Session) -> None:
    response = post_heartbeat(client, device, seq=1)
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["device_id"] == device.id
    assert isinstance(payload["server_time"], int)
    assert payload["next_heartbeat_seconds"] == 30

    db.expire_all()
    row = db.get(Device, device.id)
    assert row is not None
    assert row.last_seen_at is not None


def test_server_time_endpoint(client: TestClient, device: DeviceAuth) -> None:
    response = client.get(
        f"/api/v1/devices/{device.id}/server-time", headers=device_headers(device)
    )
    assert response.status_code == 200
    assert response.json()["server_time"] > 0


# ---------------------------------------------------------------- 字段上报


def test_fields_happy_path(client: TestClient, device: DeviceAuth) -> None:
    response = post_fields(
        client,
        device,
        {
            "cpu_percent": 12.5,
            "memory_percent": 61.2,
            "screen_locked": False,
            "network_type": "wifi",
            "uptime_seconds": 86412,
            "foreground": {"category": "work", "display_name": "App A"},
        },
        seq=10,
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["ok"] is True
    assert payload["rejected_fields"] == []
    assert set(payload["accepted_fields"]) == {
        "cpu_percent",
        "memory_percent",
        "screen_locked",
        "network_type",
        "uptime_seconds",
        "foreground",
    }
    assert payload["received_at"] > 0


def test_unknown_field_is_ignored(client: TestClient, device: DeviceAuth, db: Session) -> None:
    response = post_fields(
        client, device, {"cpu_percent": 10.0, "not_a_field": "x"}, seq=11
    )
    assert response.status_code == 201
    assert response.json()["rejected_fields"] == ["not_a_field"]
    assert "not_a_field" not in _field_keys(db, device.id)


def test_hidden_field_is_ignored(client: TestClient, device: DeviceAuth, db: Session) -> None:
    db.add(
        FieldDefinition(
            key="secret_note",
            label="隐藏字段",
            value_type="string",
            privacy="hidden",
            ttl_seconds=120,
            min_interval_seconds=15,
            builtin=False,
        )
    )
    db.commit()
    response = post_fields(client, device, {"secret_note": "hello"}, seq=12)
    assert response.status_code == 201
    assert response.json()["rejected_fields"] == ["secret_note"]
    assert "secret_note" not in _field_keys(db, device.id)


def test_type_error_rejects_whole_request(
    client: TestClient, device: DeviceAuth, db: Session
) -> None:
    response = post_fields(
        client, device, {"cpu_percent": 10.0, "memory_percent": "61"}, seq=13
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_payload"
    # 事务原子性：整包拒绝，不写入任何字段。
    assert _field_keys(db, device.id) == set()


def test_out_of_range_rejected(client: TestClient, device: DeviceAuth) -> None:
    response = post_fields(client, device, {"cpu_percent": 101}, seq=14)
    assert response.status_code == 422


def test_boolean_type_enforced(client: TestClient, device: DeviceAuth) -> None:
    response = post_fields(client, device, {"screen_locked": "true"}, seq=15)
    assert response.status_code == 422


def test_enum_value_enforced(client: TestClient, device: DeviceAuth) -> None:
    response = post_fields(client, device, {"network_type": "5g"}, seq=16)
    assert response.status_code == 422


def test_power_mode_accepted(client: TestClient, device: DeviceAuth, db: Session) -> None:
    """Linux 端的 power_mode 是服务端 enum 字段，取值必须与 power-profiles-daemon 对齐。"""
    response = post_fields(
        client,
        device,
        {"power_mode": "power-saver", "charging": True, "battery_percent": 64},
        seq=18,
    )
    assert response.status_code == 201, response.text
    assert response.json()["rejected_fields"] == []
    assert set(response.json()["accepted_fields"]) == {
        "power_mode",
        "charging",
        "battery_percent",
    }
    assert "power_mode" in _field_keys(db, device.id)


def test_power_mode_enum_value_enforced(client: TestClient, device: DeviceAuth) -> None:
    response = post_fields(client, device, {"power_mode": "turbo"}, seq=19)
    assert response.status_code == 422


def test_extra_top_level_key_rejected(client: TestClient, device: DeviceAuth) -> None:
    headers = device_headers(device)
    response = client.post(
        f"/api/v1/devices/{device.id}/fields",
        json={"seq": 17, "fields": {}, "unexpected": 1},
        headers=headers,
    )
    assert response.status_code == 422


def test_missing_seq_rejected(client: TestClient, device: DeviceAuth) -> None:
    headers = device_headers(device)
    response = client.post(
        f"/api/v1/devices/{device.id}/fields", json={"fields": {}}, headers=headers
    )
    assert response.status_code == 422


def test_payload_too_large(client: TestClient, device: DeviceAuth) -> None:
    big = {"seq": 18, "fields": {"extra": "x" * (17 * 1024)}}
    headers = device_headers(device)
    response = client.post(
        f"/api/v1/devices/{device.id}/fields",
        content=json.dumps(big).encode(),
        headers={**headers, "Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_future_observed_at_is_clamped(client: TestClient, device: DeviceAuth, db: Session) -> None:
    future = int(time.time()) + 5000
    response = post_fields(client, device, {"cpu_percent": 3.0}, seq=19, observed_at=future)
    assert response.status_code == 201
    db.expire_all()
    row = db.get(DeviceField, (device.id, "cpu_percent"))
    assert row is not None
    assert row.observed_at <= int(time.time()) + 60


def test_unavailable_value_is_stored_without_value(
    client: TestClient, device: DeviceAuth, db: Session
) -> None:
    response = post_fields(client, device, {"foreground": None}, seq=20)
    assert response.status_code == 201
    db.expire_all()
    row = db.get(DeviceField, (device.id, "foreground"))
    assert row is not None
    assert row.quality == "unavailable"
    assert row.value_text is None


# ---------------------------------------------------------------- 离线声明


def test_offline_declaration_then_heartbeat_recovers(
    client: TestClient, device: DeviceAuth
) -> None:
    assert post_fields(
        client, device, {"screen_locked": False, "last_user_input_at": int(time.time())}, seq=21
    ).status_code == 201
    payload = public_payload(client)
    assert payload["devices"][0]["online"] is True

    headers = device_headers(device)
    offline = client.post(
        f"/api/v1/devices/{device.id}/offline",
        json={"seq": 22, "reason": "shutdown"},
        headers=headers,
    )
    assert offline.status_code == 200
    assert offline.json()["status"] == "offline"
    payload = public_payload(client)
    assert payload["devices"][0]["online"] is False
    assert payload["devices"][0]["state"] == "offline"

    assert post_heartbeat(client, device, seq=23).status_code == 200
    payload = public_payload(client)
    assert payload["devices"][0]["online"] is True


# ---------------------------------------------------------------- 键盘通道


def test_keyboard_disabled_by_default(client: TestClient, device: DeviceAuth) -> None:
    headers = device_headers(device)
    response = client.post(
        f"/api/v1/devices/{device.id}/keyboard",
        json={
            "seq": 30,
            "window_seconds": 900,
            "total_in_window": 100,
            "last_1m": 5,
            "last_5m": 20,
            "last_15m": 60,
            "last_activity_at": int(time.time()),
        },
        headers=headers,
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "keyboard_disabled"


def _enable_keyboard(client: TestClient) -> None:
    response = client.put(
        "/api/v1/admin/settings/keyboard",
        json={"value": {"enabled": True, "window_seconds": 900}},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 200


def test_keyboard_ok_when_enabled(
    client: TestClient, device: DeviceAuth, db: Session
) -> None:
    _enable_keyboard(client)
    headers = device_headers(device)
    response = client.post(
        f"/api/v1/devices/{device.id}/keyboard",
        json={
            "seq": 31,
            "window_seconds": 900,
            "total_in_window": 100,
            "last_1m": 5,
            "last_5m": 20,
            "last_15m": 60,
            "last_activity_at": int(time.time()) - 5,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert "keyboard_last_1m" in _field_keys(db, device.id)

    payload = public_payload(client)
    fields = payload["devices"][0]["fields"]
    assert "keyboard_last_1m" in fields
    assert "keyboard_last_5m" not in fields
    assert "keyboard_last_15m" not in fields


# ------------------------------------------- 键盘活动（docs/11 §2 方式 B，累计计数）


def test_keyboard_activity_fields_from_counter_file(
    client: TestClient, device: DeviceAuth, db: Session
) -> None:
    """客户端本地算出的布尔值与速率能入库；速率默认 private，不对外输出。"""
    response = post_fields(
        client,
        device,
        {"keyboard_active": True, "keyboard_rate_kpm": 62.5},
        seq=40,
    )
    assert response.status_code == 201, response.text
    assert {"keyboard_active", "keyboard_rate_kpm"} <= _field_keys(db, device.id)

    fields = public_payload(client)["devices"][0]["fields"]
    assert fields["keyboard_active"] is True
    # 「新增字段默认 private」：速率只存储、不展示，想公开需 PATCH 字段隐私。
    assert "keyboard_rate_kpm" not in fields


def test_keyboard_activity_rate_must_be_numeric(
    client: TestClient, device: DeviceAuth
) -> None:
    response = post_fields(client, device, {"keyboard_rate_kpm": "62.5"}, seq=41)
    assert response.status_code == 422


def test_keyboard_activity_rate_out_of_range_rejected(
    client: TestClient, device: DeviceAuth
) -> None:
    response = post_fields(client, device, {"keyboard_rate_kpm": -1}, seq=42)
    assert response.status_code == 422
    response = post_fields(client, device, {"keyboard_active": "true"}, seq=43)
    assert response.status_code == 422


def test_keyboard_rejects_string_field(client: TestClient, device: DeviceAuth, db: Session) -> None:
    _enable_keyboard(client)
    headers = device_headers(device)
    response = client.post(
        f"/api/v1/devices/{device.id}/keyboard",
        json={
            "seq": 32,
            "window_seconds": 900,
            "total_in_window": 10,
            "last_1m": 1,
            "last_5m": 2,
            "last_15m": 3,
            "text": "abc",
        },
        headers=headers,
    )
    assert response.status_code == 422
    assert _field_keys(db, device.id) == set()


def test_keyboard_rejects_inconsistent_counts(client: TestClient, device: DeviceAuth) -> None:
    _enable_keyboard(client)
    headers = device_headers(device)
    response = client.post(
        f"/api/v1/devices/{device.id}/keyboard",
        json={
            "seq": 33,
            "window_seconds": 900,
            "total_in_window": 10,
            "last_1m": 50,
            "last_5m": 20,
            "last_15m": 30,
        },
        headers=headers,
    )
    assert response.status_code == 422


def test_keyboard_unknown_key_rejected_by_schema(client: TestClient, device: DeviceAuth) -> None:
    _enable_keyboard(client)
    headers = device_headers(device)
    response = client.post(
        f"/api/v1/devices/{device.id}/keyboard",
        json={
            "seq": 34,
            "window_seconds": 900,
            "total_in_window": 10,
            "last_1m": 1,
            "last_5m": 2,
            "last_15m": 3,
            "schema": "kbd-count/v1",
        },
        headers=headers,
    )
    # `schema` 是外部软件格式的字段，不属于上报 schema；严格模式直接拒绝。
    assert response.status_code == 422


# ---------------------------------------------------------------- 幂等记录


def test_ingest_log_records_seq(client: TestClient, device: DeviceAuth, db: Session) -> None:
    assert post_heartbeat(client, device, seq=99).status_code == 200
    db.expire_all()
    row = db.get(IngestLog, (device.id, 99))
    assert row is not None
    assert len(row.nonce) >= 16
