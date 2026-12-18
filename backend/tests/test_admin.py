"""管理接口测试（阶段 3 最小集合）。"""

from __future__ import annotations

import time

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.presence.service import ensure_state_row
from tests.conftest import ADMIN_HEADERS, DeviceAuth, create_device, public_payload


def test_create_device_returns_token_once(client: TestClient) -> None:
    auth = create_device(client)
    assert auth.token.startswith("pst_")
    assert auth.id.startswith("dev_")

    listing = client.get("/api/v1/admin/devices", headers=ADMIN_HEADERS).json()["devices"]
    assert len(listing) == 1
    assert listing[0]["tokens"][0]["prefix"] == auth.token[:8]
    assert "token_hash" not in listing[0]["tokens"][0]
    # 列表里绝不能出现明文 Token 或哈希。
    assert auth.token not in str(listing)


def test_duplicate_slug_rejected(client: TestClient) -> None:
    create_device(client, slug="dup")
    response = client.post(
        "/api/v1/admin/devices",
        json={"slug": "dup", "display_name": "重复", "kind": "other", "platform": "other"},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 400


def test_token_rotation_and_revoke(client: TestClient, device: DeviceAuth) -> None:
    created = client.post(f"/api/v1/admin/devices/{device.id}/tokens", headers=ADMIN_HEADERS)
    assert created.status_code == 201
    new_token = created.json()["token"]
    assert new_token != device.token

    tokens = client.get(
        f"/api/v1/admin/devices/{device.id}/tokens", headers=ADMIN_HEADERS
    ).json()["tokens"]
    assert len(tokens) == 2

    for token in tokens:
        assert client.post(
            f"/api/v1/admin/tokens/{token['id']}/revoke", headers=ADMIN_HEADERS
        ).status_code == 200


def test_patch_device(client: TestClient, device: DeviceAuth) -> None:
    response = client.patch(
        f"/api/v1/admin/devices/{device.id}",
        json={"display_name": "改名后的设备", "sort_order": 3, "visible_public": False},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 200
    body = response.json()["device"]
    assert body["display_name"] == "改名后的设备"
    assert body["sort_order"] == 3
    assert body["visible_public"] is False


def test_patch_unknown_device(client: TestClient) -> None:
    response = client.patch(
        "/api/v1/admin/devices/dev_missing", json={"sort_order": 1}, headers=ADMIN_HEADERS
    )
    assert response.status_code == 404


def test_settings_snapshot_contains_defaults(client: TestClient) -> None:
    settings = client.get("/api/v1/admin/settings", headers=ADMIN_HEADERS).json()["settings"]
    assert "thresholds" in settings
    assert settings["keyboard"]["enabled"] is False
    assert settings["thresholds"]["offline_after_seconds"] == 180
    assert settings["thresholds"]["phone_offline_after_seconds"] == 1800


def test_update_thresholds(client: TestClient) -> None:
    response = client.put(
        "/api/v1/admin/settings/thresholds",
        json={
            "value": {
                "offline_after_seconds": 300,
                "active_kb_1m": 3,
                "recent_kb_5m": 8,
            }
        },
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 200
    settings = client.get("/api/v1/admin/settings", headers=ADMIN_HEADERS).json()["settings"]
    assert settings["thresholds"]["offline_after_seconds"] == 300
    # 未覆盖的阈值保持默认值（合并而非替换）。
    assert settings["thresholds"]["active_input_window_seconds"] == 120


def test_unknown_setting_key_rejected(client: TestClient) -> None:
    response = client.put(
        "/api/v1/admin/settings/unknown_group", json={"value": {}}, headers=ADMIN_HEADERS
    )
    assert response.status_code == 404


def test_unknown_setting_field_rejected(client: TestClient) -> None:
    response = client.put(
        "/api/v1/admin/settings/theme",
        json={"value": {"accent": "#ffffff", "evil": "x"}},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 422


def test_theme_css_injection_rejected(client: TestClient) -> None:
    for bad in [
        "linear-gradient(red);} body{display:none}",
        "url(javascript:alert(1))",
        "red/*",
        "<script>alert(1)</script>",
    ]:
        response = client.put(
            "/api/v1/admin/settings/theme",
            json={"value": {"background": "gradient", "background_value": bad}},
            headers=ADMIN_HEADERS,
        )
        assert response.status_code == 422, bad


def test_theme_valid_values_accepted(client: TestClient) -> None:
    response = client.put(
        "/api/v1/admin/settings/theme",
        json={
            "value": {
                "accent": "#88aaff",
                "background": "gradient",
                "background_value": (
                    "linear-gradient(160deg, #04121c 0%, #0b2a3a 50%, #123d3a 100%)"
                ),
            }
        },
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 200


def test_setting_type_error_rejected(client: TestClient) -> None:
    response = client.put(
        "/api/v1/admin/settings/keyboard",
        json={"value": {"enabled": "yes"}},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 422


def test_manual_status_overrides_public_presence(
    client: TestClient, device: DeviceAuth
) -> None:
    now = int(time.time())
    assert client.put(
        "/api/v1/admin/presence/manual",
        json={"status": "busy", "note": "开会中", "until": now + 600},
        headers=ADMIN_HEADERS,
    ).status_code == 200

    payload = public_payload(client)
    assert payload["presence"]["level"] == "no_clear_activity"
    assert payload["presence"]["label"] == "暂时忙碌"
    assert payload["presence"]["manual"]["status"] == "busy"
    assert payload["presence"]["manual"]["note"] == "开会中"
    assert payload["presence"]["contact_hint"] == "开会中"

    assert client.delete("/api/v1/admin/presence/manual", headers=ADMIN_HEADERS).status_code == 200
    assert public_payload(client)["presence"]["manual"] is None


def test_manual_status_expires(client: TestClient, db: Session) -> None:
    now = int(time.time())
    state = ensure_state_row(db, now)
    state.manual_status = "available"
    state.manual_until = now - 1
    state.manual_note = None
    db.commit()

    payload = public_payload(client)
    assert payload["presence"]["manual"] is None
    assert payload["presence"]["level"] in {
        "likely_active",
        "recently_active",
        "no_clear_activity",
        "unknown",
    }


def test_manual_status_validation(client: TestClient) -> None:
    response = client.put(
        "/api/v1/admin/presence/manual",
        json={"status": "invalid_status"},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 422


def test_admin_presence_snapshot(client: TestClient) -> None:
    response = client.get("/api/v1/admin/presence", headers=ADMIN_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"manual", "auto_status", "auto_computed_at", "privacy_mode"}


# ------------------------------------------------------------------ 管理台会话探针
def test_admin_session_requires_token(client: TestClient) -> None:
    assert client.get("/api/v1/admin/session").status_code == 401
    assert (
        client.get(
            "/api/v1/admin/session", headers={"Authorization": "Bearer wrong"}
        ).status_code
        == 401
    )


def test_admin_session_reports_capabilities(client: TestClient, device: DeviceAuth) -> None:
    response = client.get("/api/v1/admin/session", headers=ADMIN_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["device_count"] >= 1
    assert body["privacy_mode"] is False
    assert isinstance(body["server_time"], int)
    # 管理台靠 capabilities 做能力探测，缺了就让面板自己隐藏。
    for capability in ("devices", "tokens", "settings", "presence", "controls", "manual"):
        assert capability in body["capabilities"]


def test_admin_session_reflects_privacy_mode(client: TestClient, db: Session) -> None:
    state = ensure_state_row(db, int(time.time()))
    state.privacy_mode = True
    db.commit()
    body = client.get("/api/v1/admin/session", headers=ADMIN_HEADERS).json()
    assert body["privacy_mode"] is True


# ------------------------------------------------- 公开页外观配置（ui）与版本回报


def test_ui_settings_defaults_present(client: TestClient) -> None:
    settings = client.get("/api/v1/admin/settings", headers=ADMIN_HEADERS).json()["settings"]
    ui = settings["ui"]
    assert ui["glass"] is False
    assert ui["background_image"] == ""
    assert ui["pskreport"] == {
        "enabled": False,
        "title": "PSK Reporter",
        "note": "",
        "link": "",
    }
    assert ui["visitor_card"] == {"enabled": True, "probe_url": ""}


def test_ui_settings_roundtrip_and_nested_defaults(client: TestClient) -> None:
    """整组保存：嵌套对象缺子键时用默认值补齐，避免前端漏字段导致读回为空。"""
    response = client.put(
        "/api/v1/admin/settings/ui",
        json={
            "value": {
                "glass": True,
                "background_image": "https://example.com/bg.jpg",
                "custom_css": "body { backdrop-filter: blur(12px); }\n",
                "custom_js": "console.log('hi');\nconsole.log('there');",
                "footer_text": "© 2026 森林",
                "pskreport": {"enabled": True, "title": "我的 PSK", "link": "https://pskreporter.info"},
                "visitor_card": {"enabled": False},
            }
        },
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 200, response.text
    # 公开接口立刻生效
    ui = client.get("/api/v1/public/presence").json()["ui"]
    assert ui["glass"] is True
    assert ui["custom_js"].count("console.log") == 2
    assert ui["pskreport"]["enabled"] is True
    assert ui["pskreport"]["link"] == "https://pskreporter.info"
    assert ui["visitor_card"]["enabled"] is False
    # 缺省子键被补齐
    assert ui["visitor_card"]["probe_url"] == ""


def test_ui_settings_reject_unknown_subkey(client: TestClient) -> None:
    response = client.put(
        "/api/v1/admin/settings/ui",
        json={"value": {"pskreport": {"enabled": True, "evil": 1}}},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 422


def test_ui_settings_reject_bad_urls(client: TestClient) -> None:
    for field in ("background_image",):
        response = client.put(
            "/api/v1/admin/settings/ui",
            json={"value": {field: "javascript:alert(1)"}},
            headers=ADMIN_HEADERS,
        )
        assert response.status_code == 422, field
    response = client.put(
        "/api/v1/admin/settings/ui",
        json={"value": {"visitor_card": {"probe_url": "ftp://example.com/ip"}}},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 422


def test_ui_settings_injection_length_limits(client: TestClient) -> None:
    too_long = "a" * 8001
    for field in ("custom_css", "custom_js"):
        response = client.put(
            "/api/v1/admin/settings/ui",
            json={"value": {field: too_long}},
            headers=ADMIN_HEADERS,
        )
        assert response.status_code == 422, field
    response = client.put(
        "/api/v1/admin/settings/ui",
        json={"value": {"footer_text": "x" * 121}},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 422


def test_ui_settings_reject_control_chars_outside_injection(client: TestClient) -> None:
    """CSS/JS 允许换行；页脚文字仍然不允许控制字符。"""
    ok_css = client.put(
        "/api/v1/admin/settings/ui",
        json={"value": {"custom_css": "a{}\nb{}"}},
        headers=ADMIN_HEADERS,
    )
    assert ok_css.status_code == 200
    bad_footer = client.put(
        "/api/v1/admin/settings/ui",
        json={"value": {"footer_text": "a\x07b"}},
        headers=ADMIN_HEADERS,
    )
    assert bad_footer.status_code == 422
