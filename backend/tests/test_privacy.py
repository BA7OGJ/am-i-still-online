"""隐私专项测试（阻断合并）。

覆盖 docs/17 §2.3 的断言：
- 公开序列化器白名单；新增字段默认 private；hidden 字段不入库、不出现在公开响应；
- 键盘字符注入被拒；foreground 路径 / URL / 超长标题被拒；
- 隐私模式不透出设备数据；一键停止上报；
- 日志无 Token；数据库无敏感模式。
"""

from __future__ import annotations

import logging
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import DeviceField, FieldDefinition
from app.privacy.serializer import PII_FORBIDDEN_KEYS, PUBLIC_DEVICE_KEYS
from tests.conftest import (
    ADMIN_HEADERS,
    DeviceAuth,
    device_headers,
    post_fields,
    public_payload,
)

ALL_PUBLIC_FIELDS = {
    "cpu_percent": 10.0,
    "memory_percent": 40.0,
    "screen_locked": False,
    "network_type": "wifi",
    "uptime_seconds": 100,
    "keyboard_last_1m": 3,
}

ALL_PRIVATE_FIELDS = {
    "memory_used_mb": 4096,
    "disk_percent": 55.0,
    "gpu_percent": 20.0,
    "last_user_input_at": int(time.time()) - 5,
    "keyboard_last_5m": 20,
    "keyboard_last_15m": 60,
    "keyboard_total_in_window": 100,
    "keyboard_last_activity_at": int(time.time()) - 5,
}


def _walk_keys(value: Any) -> set[str]:
    keys: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            keys.add(key)
            keys |= _walk_keys(item)
    elif isinstance(value, list):
        for item in value:
            keys |= _walk_keys(item)
    return keys


def test_public_device_shape_is_whitelisted(client: TestClient, device: DeviceAuth) -> None:
    assert post_fields(client, device, ALL_PUBLIC_FIELDS, seq=1).status_code == 201
    payload = public_payload(client)
    device_payload = payload["devices"][0]
    assert set(device_payload) <= PUBLIC_DEVICE_KEYS


def test_private_fields_never_exposed(client: TestClient, device: DeviceAuth) -> None:
    merged = {**ALL_PUBLIC_FIELDS, **ALL_PRIVATE_FIELDS}
    merged["last_user_input_at"] = int(time.time()) - 5
    assert post_fields(client, device, merged, seq=2).status_code == 201

    payload = public_payload(client)
    fields = payload["devices"][0]["fields"]
    assert set(fields) <= set(ALL_PUBLIC_FIELDS)
    for key in ALL_PRIVATE_FIELDS:
        assert key not in fields


def test_every_non_public_definition_is_absent(
    client: TestClient, device: DeviceAuth, db: Session
) -> None:
    """遍历字段定义：privacy != public 的字段永远不出现在公开响应中。"""
    private_keys = {
        row.key
        for row in db.scalars(select(FieldDefinition)).all()
        if row.privacy != "public"
    }
    assert private_keys

    fields: dict[str, Any] = {"cpu_percent": 10.0}
    for key in private_keys:
        definition = db.get(FieldDefinition, key)
        assert definition is not None
        if definition.value_type == "structured":
            continue
        if definition.value_type == "boolean":
            fields[key] = False
        elif definition.value_type in {"integer", "duration", "timestamp", "percentage"}:
            fields[key] = 10
        elif definition.value_type == "enum":
            fields[key] = "wifi"
    assert post_fields(client, device, fields, seq=3).status_code == 201

    payload = public_payload(client)
    public_fields = set(payload["devices"][0]["fields"])
    assert public_fields.isdisjoint(private_keys)


def test_new_field_defaults_to_private(
    client: TestClient, device: DeviceAuth, db: Session
) -> None:
    db.add(
        FieldDefinition(
            key="custom_score",
            label="自定义分数",
            value_type="integer",
            ttl_seconds=120,
            min_interval_seconds=15,
            builtin=False,
        )
    )
    db.commit()
    assert post_fields(client, device, {"custom_score": 5}, seq=4).status_code == 201

    payload = public_payload(client)
    assert "custom_score" not in payload["devices"][0]["fields"]


def test_foreground_display_name_shown_by_default(
    client: TestClient, device: DeviceAuth
) -> None:
    """所有者 2026-12-11 决定公开应用名（原 D7 默认隐藏已被覆盖）。"""
    assert post_fields(
        client,
        device,
        {"foreground": {"category": "work", "display_name": "App A"}},
        seq=5,
    ).status_code == 201
    payload = public_payload(client)
    foreground = payload["devices"][0]["fields"]["foreground"]
    assert foreground == {"category": "work", "display_name": "App A"}


def test_foreground_title_shown_when_option_on(client: TestClient, device: DeviceAuth) -> None:
    assert post_fields(
        client,
        device,
        {"foreground": {"category": "work", "display_name": "VS Code", "title": "森林status"}},
        seq=51,
    ).status_code == 201
    payload = public_payload(client)
    foreground = payload["devices"][0]["fields"]["foreground"]
    assert foreground == {"category": "work", "display_name": "VS Code", "title": "森林status"}


def test_foreground_title_hidden_when_option_off(client: TestClient, device: DeviceAuth) -> None:
    admin = client.put(
        "/api/v1/admin/settings/public_options",
        json={
            "value": {
                "show_app_name": True,
                "show_window_title": False,
                "show_timeline": True,
                "show_keyboard_level": True,
            }
        },
        headers=ADMIN_HEADERS,
    )
    assert admin.status_code in {200, 204}
    assert post_fields(
        client,
        device,
        {"foreground": {"category": "work", "display_name": "VS Code", "title": "森林status"}},
        seq=52,
    ).status_code == 201
    payload = public_payload(client)
    foreground = payload["devices"][0]["fields"]["foreground"]
    assert "title" not in foreground
    assert foreground["display_name"] == "VS Code"


@pytest.mark.parametrize(
    "display_name",
    [
        r"C:\Users\someone\secret.exe",
        "https://example.com/private/page",
        "/usr/bin/some-binary",
        "A" * 41,
        "App\tName",
    ],
)
def test_foreground_rejects_path_url_and_long_titles(
    client: TestClient, device: DeviceAuth, display_name: str
) -> None:
    response = post_fields(
        client, device, {"foreground": {"category": "work", "display_name": display_name}}, seq=6
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_payload"


@pytest.mark.parametrize(
    "title",
    [
        r"C:\Users\someone\secret.docx",
        "/home/me/notes.md",
        "https://example.com/x",
        "B" * 41,
    ],
)
def test_foreground_rejects_bad_title(
    client: TestClient, device: DeviceAuth, title: str
) -> None:
    response = post_fields(
        client, device, {"foreground": {"category": "work", "title": title}}, seq=61
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_payload"


def test_foreground_rejects_unknown_subkey(client: TestClient, device: DeviceAuth) -> None:
    response = post_fields(
        client, device, {"foreground": {"category": "work", "window_title": "secret"}}, seq=7
    )
    assert response.status_code == 422


def test_foreground_rejects_unknown_category(client: TestClient, device: DeviceAuth) -> None:
    response = post_fields(client, device, {"foreground": {"category": "banking"}}, seq=8)
    assert response.status_code == 422


def test_show_app_name_option_is_opt_in(
    client: TestClient, device: DeviceAuth
) -> None:
    assert post_fields(
        client, device, {"foreground": {"category": "work", "display_name": "App A"}}, seq=9
    ).status_code == 201
    response = client.put(
        "/api/v1/admin/settings/public_options",
        json={"value": {"show_app_name": True, "show_timeline": True, "show_keyboard_level": True}},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 200
    payload = public_payload(client)
    assert payload["devices"][0]["fields"]["foreground"]["display_name"] == "App A"


def test_privacy_mode_hides_everything(client: TestClient, device: DeviceAuth) -> None:
    assert post_fields(client, device, ALL_PUBLIC_FIELDS, seq=10).status_code == 201
    assert (
        client.post(
            "/api/v1/admin/controls/privacy-mode",
            json={"enabled": True},
            headers=ADMIN_HEADERS,
        ).status_code
        == 200
    )
    payload = public_payload(client)
    assert payload["privacy_mode"] is True
    assert payload["devices"] == []
    assert payload["timeline"] is None
    assert "profile" not in payload
    assert payload["presence"]["level"] == "private"

    assert (
        client.post(
            "/api/v1/admin/controls/privacy-mode",
            json={"enabled": False},
            headers=ADMIN_HEADERS,
        ).status_code
        == 200
    )
    assert public_payload(client)["devices"]


def test_pause_reporting_blocks_ingest_and_db_unchanged(
    client: TestClient, device: DeviceAuth, db: Session
) -> None:
    assert post_fields(client, device, {"cpu_percent": 1.0}, seq=11).status_code == 201
    assert (
        client.post(
            "/api/v1/admin/controls/pause-reporting",
            json={"enabled": True},
            headers=ADMIN_HEADERS,
        ).status_code
        == 200
    )
    response = post_fields(client, device, {"cpu_percent": 99.0}, seq=12)
    assert response.status_code == 403

    db.expire_all()
    row = db.get(DeviceField, (device.id, "cpu_percent"))
    assert row is not None
    assert row.value_num == 1.0


def test_logs_do_not_contain_tokens(client: TestClient, device: DeviceAuth, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    headers = device_headers(device)
    # 触发一次成功与一次失败，确保访问日志被写入。
    client.post(
        f"/api/v1/devices/{device.id}/heartbeat", json={"seq": 13}, headers=headers
    )
    client.post(
        f"/api/v1/devices/{device.id}/heartbeat",
        json={"seq": 14},
        headers={**headers, "Authorization": f"Bearer {device.token}x"},
    )
    assert device.token not in caplog.text
    assert "pst_" not in caplog.text


def test_database_has_no_sensitive_patterns(
    client: TestClient, device: DeviceAuth, db: Session
) -> None:
    assert post_fields(
        client,
        device,
        {
            "foreground": {"category": "work", "display_name": "App A"},
            "cpu_percent": 12.0,
        },
        seq=15,
    ).status_code == 201

    db.expire_all()
    rows = db.scalars(select(DeviceField)).all()
    patterns = ("http://", "https://", "C:\\", "/Users/", "/home/", ".exe\\", "ssid")
    for row in rows:
        text = (row.value_text or "").lower()
        for pattern in patterns:
            assert pattern.lower() not in text


def test_public_payload_has_no_forbidden_keys(client: TestClient, device: DeviceAuth) -> None:
    assert post_fields(
        client,
        device,
        {**ALL_PUBLIC_FIELDS, "foreground": {"category": "work", "display_name": "App A"}},
        seq=16,
    ).status_code == 201
    payload = public_payload(client)
    # `ui` 是所有者自己在管理台写的**展示配置**（样式、页脚文字、外链），不含任何设备数据，
    # 因此单独按白名单断言；其余部分继续走「禁止键」不变量。
    ui = payload.pop("ui", {})
    assert _walk_keys(payload).isdisjoint(PII_FORBIDDEN_KEYS)
    assert set(ui) == {
        "glass",
        "background_image",
        "custom_css",
        "custom_js",
        "footer_text",
        "pskreport",
        "visitor_card",
    }
    assert set(ui["pskreport"]) == {"enabled", "title", "note", "link"}
    assert set(ui["visitor_card"]) == {"enabled", "probe_url"}
