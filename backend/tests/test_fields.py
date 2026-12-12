"""键值（字段定义）管理测试：列出、改隐私/新鲜度、停用、删除、内置字段清理。"""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import DeviceField, FieldDefinition
from app.db.seed import seed_defaults
from tests.conftest import ADMIN_HEADERS, DeviceAuth, create_device, device_headers


def _fields(client: TestClient) -> dict[str, dict[str, Any]]:
    response = client.get("/api/v1/admin/fields", headers=ADMIN_HEADERS)
    assert response.status_code == 200, response.text
    return {item["key"]: item for item in response.json()["fields"]}


def test_list_fields_exposes_registry(client: TestClient) -> None:
    fields = _fields(client)

    # 内置字段里不再有 gpu：客户端两端都不上报它。
    assert "gpu_percent" not in fields
    assert "power_mode" in fields
    assert fields["power_mode"]["value_type"] == "enum"
    assert fields["power_mode"]["enum_values"] == ["performance", "balanced", "power-saver"]
    assert fields["uptime_seconds"]["value_type"] == "duration"
    assert fields["last_user_input_at"]["privacy"] == "private"
    assert all(item["builtin"] is True for item in fields.values())


def test_requires_admin_token(client: TestClient) -> None:
    assert client.get("/api/v1/admin/fields").status_code == 401


def test_patch_privacy_and_thresholds(client: TestClient) -> None:
    response = client.patch(
        "/api/v1/admin/fields/cpu_percent",
        json={"privacy": "hidden", "ttl_seconds": 300, "min_interval_seconds": 30},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 200, response.text
    field = response.json()["field"]
    assert field["privacy"] == "hidden"
    assert field["ttl_seconds"] == 300
    assert field["min_interval_seconds"] == 30


def test_patch_rejects_type_or_key_changes(client: TestClient) -> None:
    response = client.patch(
        "/api/v1/admin/fields/cpu_percent",
        json={"value_type": "enum"},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 422

    assert (
        client.patch(
            "/api/v1/admin/fields/no_such_field",
            json={"privacy": "private"},
            headers=ADMIN_HEADERS,
        ).status_code
        == 404
    )


def test_patch_rejects_out_of_range_ttl(client: TestClient) -> None:
    response = client.patch(
        "/api/v1/admin/fields/cpu_percent",
        json={"ttl_seconds": 1},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 422


def test_hidden_field_is_not_ingested(client: TestClient, device: DeviceAuth) -> None:
    """停用 = privacy hidden：上报该键会被拒收，但请求整体仍成功。"""
    client.patch(
        "/api/v1/admin/fields/cpu_percent",
        json={"privacy": "hidden"},
        headers=ADMIN_HEADERS,
    )
    response = client.post(
        f"/api/v1/devices/{device.id}/fields",
        json={"seq": 1, "fields": {"cpu_percent": 12.5, "uptime_seconds": 100}},
        headers={**device_headers(device)},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["rejected_fields"] == ["cpu_percent"]
    assert payload["accepted_fields"] == ["uptime_seconds"]


def test_hidden_field_is_not_public(client: TestClient, device: DeviceAuth) -> None:
    client.post(
        f"/api/v1/devices/{device.id}/fields",
        json={"seq": 1, "fields": {"cpu_percent": 42.0}},
        headers={**device_headers(device)},
    )
    before = client.get("/api/v1/public/presence").json()["devices"][0]["fields"]
    assert before["cpu_percent"] == 42.0

    client.patch(
        "/api/v1/admin/fields/cpu_percent",
        json={"privacy": "private"},
        headers=ADMIN_HEADERS,
    )
    after = client.get("/api/v1/public/presence").json()["devices"][0]["fields"]
    assert "cpu_percent" not in after


def test_builtin_field_cannot_be_deleted(client: TestClient) -> None:
    response = client.delete("/api/v1/admin/fields/cpu_percent", headers=ADMIN_HEADERS)
    assert response.status_code == 400
    assert "内置字段" in response.json()["error"]["message"]


def test_custom_field_can_be_deleted_with_values(
    client: TestClient, db: Session, device: DeviceAuth
) -> None:
    db.add(
        FieldDefinition(
            key="room_temp",
            label="室温",
            value_type="float",
            privacy="private",
            ttl_seconds=120,
            min_interval_seconds=15,
            builtin=False,
        )
    )
    db.add(
        DeviceField(
            device_id=device.id,
            field_key="room_temp",
            value_text="21.5",
            value_num=21.5,
            observed_at=1,
            received_at=1,
            quality="ok",
        )
    )
    db.commit()

    response = client.delete("/api/v1/admin/fields/room_temp", headers=ADMIN_HEADERS)
    assert response.status_code == 200, response.text
    assert response.json()["removed_values"] == 1
    assert "room_temp" not in _fields(client)
    assert db.get(DeviceField, (device.id, "room_temp")) is None


def test_unknown_field_delete_is_404(client: TestClient) -> None:
    assert (
        client.delete("/api/v1/admin/fields/does_not_exist", headers=ADMIN_HEADERS).status_code
        == 404
    )


def test_seed_prunes_removed_builtin_field(client: TestClient, db: Session) -> None:
    """代码里删掉的内置字段（如 gpu）在下次 seed 时必须连值一起清掉。"""
    db.add(
        FieldDefinition(
            key="gpu_percent",
            label="GPU",
            value_type="percentage",
            privacy="private",
            ttl_seconds=120,
            min_interval_seconds=30,
            builtin=True,
        )
    )
    db.commit()

    seed_defaults(db)
    db.commit()

    assert db.get(FieldDefinition, "gpu_percent") is None
    assert "gpu_percent" not in _fields(client)


def test_seed_keeps_custom_fields(client: TestClient, db: Session) -> None:
    db.add(
        FieldDefinition(
            key="room_humidity",
            label="湿度",
            value_type="float",
            privacy="private",
            ttl_seconds=120,
            min_interval_seconds=15,
            builtin=False,
        )
    )
    db.commit()

    seed_defaults(db)
    db.commit()

    assert db.get(FieldDefinition, "room_humidity") is not None


def test_deleted_field_stops_being_accepted(
    client: TestClient, db: Session, device: DeviceAuth
) -> None:
    create_device(client, slug="second", display_name="第二台")
    db.add(
        FieldDefinition(
            key="custom_key",
            label="自定义",
            value_type="string",
            privacy="private",
            ttl_seconds=120,
            min_interval_seconds=15,
            builtin=False,
        )
    )
    db.commit()

    accepted = client.post(
        f"/api/v1/devices/{device.id}/fields",
        json={"seq": 7, "fields": {"custom_key": "hello"}},
        headers={**device_headers(device)},
    )
    assert accepted.json()["accepted_fields"] == ["custom_key"]

    client.delete("/api/v1/admin/fields/custom_key", headers=ADMIN_HEADERS)

    rejected = client.post(
        f"/api/v1/devices/{device.id}/fields",
        json={"seq": 8, "fields": {"custom_key": "hello"}},
        headers={**device_headers(device)},
    )
    assert rejected.json()["rejected_fields"] == ["custom_key"]
