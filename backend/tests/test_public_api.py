"""公开接口契约测试。"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Device, DeviceField
from app.presence.service import ensure_state_row
from tests.conftest import (
    ADMIN_HEADERS,
    DeviceAuth,
    create_device,
    device_headers,
    post_fields,
    public_payload,
)


def _set_all_observed(db: Session, device_id: str, observed_at: int) -> None:
    rows = db.scalars(select(DeviceField).where(DeviceField.device_id == device_id)).all()
    for row in rows:
        row.observed_at = observed_at
    db.commit()


def test_presence_structure(client: TestClient, device: DeviceAuth) -> None:
    now = int(time.time())
    assert post_fields(
        client,
        device,
        {
            "screen_locked": False,
            "last_user_input_at": now - 10,
            "cpu_percent": 12.5,
            "network_type": "wired",
            "battery_percent": 64,
            "charging": True,
            "power_mode": "balanced",
        },
        seq=1,
    ).status_code == 201

    payload = public_payload(client)
    assert set(payload) == {
        "page",
        "profile",
        "presence",
        "devices",
        "timeline",
        "theme",
        "ui",
        "updated_at",
    }
    assert payload["theme"]["accent"].startswith("#")
    assert payload["profile"]["nickname"]
    assert payload["presence"]["level"] == "likely_active"
    assert payload["presence"]["label"] == "很可能正在使用设备"
    assert payload["presence"]["manual"] is None
    assert payload["timeline"] is None
    assert payload["updated_at"] > 0

    # 外观配置默认值（本轮新增）：毛玻璃关、无背景图、无注入、PSK 关、访客卡开。
    assert payload["ui"] == {
        "glass": False,
        "background_image": "",
        "custom_css": "",
        "custom_js": "",
        "footer_text": "",
        "pskreport": {"enabled": False, "title": "PSK Reporter", "note": "", "link": ""},
        "visitor_card": {"enabled": True, "probe_url": ""},
    }

    # 刷新/去抖默认值：15 秒轮询、8 秒去抖、3% 阈值。
    assert payload["page"] == {
        "poll_seconds": 15,
        "debounce_enabled": True,
        "debounce_seconds": 8,
        "debounce_threshold_percent": 3,
    }

    card = payload["devices"][0]
    assert card["id"] == device.id
    assert card["kind"] == "desktop"
    assert card["online"] is True
    assert card["freshness"] == "fresh"
    assert card["state"] == "active"
    assert card["state_label"] == "正在使用"
    assert card["fields"]["network_type"] == "wired"
    # Linux 精简端的三个新状态必须能出现在公开页（enum 原样输出）。
    assert card["fields"]["battery_percent"] == 64
    assert card["fields"]["charging"] is True
    assert card["fields"]["power_mode"] == "balanced"


def test_etag_and_304(client: TestClient, device: DeviceAuth) -> None:
    first = client.get("/api/v1/public/presence")
    assert first.status_code == 200
    assert first.headers["Cache-Control"].startswith("public")
    etag = first.headers["ETag"]
    assert etag.startswith('W/"')

    second = client.get("/api/v1/public/presence", headers={"If-None-Match": etag})
    assert second.status_code == 304
    assert second.content == b""


def test_freshness_degrades_to_stale_then_unknown(
    client: TestClient, device: DeviceAuth, db: Session
) -> None:
    now = int(time.time())
    assert post_fields(
        client, device, {"screen_locked": False, "cpu_percent": 5.0}, seq=2
    ).status_code == 201
    assert public_payload(client)["devices"][0]["freshness"] == "fresh"

    _set_all_observed(db, device.id, now - 200)  # ttl=120s, 仍在 3×ttl 内
    assert public_payload(client)["devices"][0]["freshness"] == "stale"

    _set_all_observed(db, device.id, now - 1000)  # 超过 3×ttl
    payload = public_payload(client)
    assert payload["devices"][0]["freshness"] == "unknown"
    assert payload["devices"][0]["fields"] == {}


def test_offline_device_has_no_state_details(
    client: TestClient, device: DeviceAuth, db: Session
) -> None:
    assert post_fields(
        client, device, {"screen_locked": False, "cpu_percent": 5.0}, seq=3
    ).status_code == 201
    row = db.get(Device, device.id)
    assert row is not None
    row.last_seen_at = int(time.time()) - 400
    db.commit()

    payload = public_payload(client)
    # 刷新/去抖默认值：15 秒轮询、8 秒去抖、3% 阈值。
    assert payload["page"] == {
        "poll_seconds": 15,
        "debounce_enabled": True,
        "debounce_seconds": 8,
        "debounce_threshold_percent": 3,
    }

    card = payload["devices"][0]
    assert card["online"] is False
    assert card["state"] == "offline"
    assert card["state_label"] == "离线"


def test_phone_uses_longer_offline_threshold_in_public_card(
    client: TestClient, db: Session
) -> None:
    """手机 15 分钟一次心跳：超过桌面 180 秒但未超过手机阈值时不能判离线。"""
    phone = create_device(
        client,
        slug="my-phone",
        display_name="手机",
        kind="phone",
        platform="android",
    )
    assert post_fields(
        client, phone, {"screen_on": True, "battery_percent": 80.0}, seq=1
    ).status_code == 201
    row = db.get(Device, phone.id)
    assert row is not None

    row.last_seen_at = int(time.time()) - 600  # 10 分钟：桌面阈值(180)已过，手机阈值(1800)未过
    db.commit()
    card = public_payload(client)["devices"][0]
    assert card["online"] is True
    assert card["state"] != "offline"

    row.last_seen_at = int(time.time()) - 1801
    db.commit()
    card = public_payload(client)["devices"][0]
    assert card["online"] is False
    assert card["state"] == "offline"
    assert card["state_label"] == "离线"


def test_hidden_device_is_absent(client: TestClient) -> None:
    hidden = create_device(client, slug="hidden-device", display_name="隐藏设备")
    assert (
        client.patch(
            f"/api/v1/admin/devices/{hidden.id}",
            json={"visible_public": False},
            headers=ADMIN_HEADERS,
        ).status_code
        == 200
    )
    payload = public_payload(client)
    assert payload["devices"] == []


def test_devices_endpoint(client: TestClient, device: DeviceAuth) -> None:
    now = int(time.time())
    assert post_fields(
        client, device, {"screen_locked": False, "last_user_input_at": now - 5}, seq=4
    ).status_code == 201
    response = client.get("/api/v1/public/devices")
    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"devices", "privacy_mode", "updated_at"}
    assert payload["devices"][0]["id"] == device.id


def test_requires_no_authentication(client: TestClient) -> None:
    assert client.get("/api/v1/public/presence").status_code == 200
    assert client.get("/api/v1/public/devices").status_code == 200


def test_unknown_field_never_leaks_to_public(client: TestClient, device: DeviceAuth) -> None:
    response = post_fields(client, device, {"ssid": "home-wifi"}, seq=5)
    assert response.status_code == 201
    assert response.json()["rejected_fields"] == ["ssid"]
    payload = public_payload(client)
    assert "ssid" not in payload["devices"][0]["fields"]


def test_health_endpoints(client: TestClient) -> None:
    health = client.get("/healthz").json()
    assert health["status"] == "ok"
    assert health["version"]
    assert set(health) == {"status", "version"}
    ready = client.get("/readyz")
    assert ready.status_code == 200
    body = ready.json()
    assert body["status"] == "ok" and body["db"] == "ok"
    assert body["version"]


def test_error_shape_contains_request_id(client: TestClient, device: DeviceAuth) -> None:
    response = client.post(
        f"/api/v1/devices/{device.id}/fields",
        json={"fields": {}},
        headers=device_headers(device),
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert set(error) == {"code", "message", "request_id"}
    assert response.headers["X-Request-Id"] == error["request_id"]
    # 校验错误不得回显请求值。
    assert "input" not in error

def test_page_settings_are_editable(client: TestClient, device: DeviceAuth) -> None:
    """管理台改刷新速度/去抖后，公开载荷里要立刻反映出来。"""
    headers = ADMIN_HEADERS
    response = client.put(
        "/api/v1/admin/settings/public_page",
        json={
            "value": {
                "poll_seconds": 60,
                "debounce_enabled": False,
                "debounce_seconds": 0,
                "debounce_threshold_percent": 10,
            }
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text

    page = client.get("/api/v1/public/presence").json()["page"]
    assert page == {
        "poll_seconds": 60,
        "debounce_enabled": False,
        "debounce_seconds": 0,
        "debounce_threshold_percent": 10,
    }


def test_page_settings_out_of_range_rejected(client: TestClient) -> None:
    for value, message in (
        ({"poll_seconds": 1}, "poll_seconds"),
        ({"poll_seconds": 9999}, "poll_seconds"),
        ({"debounce_seconds": 999}, "debounce_seconds"),
        ({"debounce_threshold_percent": 90}, "debounce_threshold_percent"),
    ):
        response = client.put(
            "/api/v1/admin/settings/public_page", json={"value": value}, headers=ADMIN_HEADERS
        )
        assert response.status_code == 422, value
        assert message in response.json()["error"]["message"]


def test_privacy_payload_keeps_page_beat(client: TestClient, db: Session) -> None:
    """隐私模式下也要带刷新节拍，否则页面无法轮询发现"已退出隐私模式"。"""
    state = ensure_state_row(db, int(time.time()))
    state.privacy_mode = True
    db.commit()

    payload = client.get("/api/v1/public/presence").json()
    assert payload["privacy_mode"] is True
    assert payload["devices"] == []
    assert payload["page"]["poll_seconds"] == 15


# ------------------------------------------------------------ 版本回报 / 访客识别


def test_public_version_reports_build(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("PRESENCE_BUILD_COMMIT", "53c209a")
    monkeypatch.setenv("PRESENCE_BUILD_TIME", "2026-12-12T09:00:00Z")
    body = client.get("/api/v1/public/version").json()
    assert body["ok"] is True
    assert body["name"] == "presence"
    assert body["api"] == "v1"
    assert body["version"]
    assert body["commit"] == "53c209a"
    assert body["built_at"] == "2026-12-12T09:00:00Z"
    assert set(body) == {"ok", "name", "version", "api", "commit", "built_at"}


def test_public_version_hides_unset_build_info(client: TestClient, monkeypatch) -> None:
    monkeypatch.delenv("PRESENCE_BUILD_COMMIT", raising=False)
    monkeypatch.delenv("PRESENCE_BUILD_TIME", raising=False)
    body = client.get("/api/v1/public/version").json()
    assert body["commit"] is None and body["built_at"] is None


def test_whoami_prefers_cloudflare_header(client: TestClient) -> None:
    body = client.get(
        "/api/v1/public/whoami",
        headers={
            "CF-Connecting-IP": "203.0.113.9",
            "X-Forwarded-For": "198.51.100.7, 10.0.0.1",
            "User-Agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                "Mobile/15E148 Safari/604.1"
            ),
        },
    ).json()
    assert body["ok"] is True
    assert body["ip"] == "203.0.113.9"
    assert body["device"] == {"type": "mobile", "os": "iOS", "browser": "Safari"}
    assert body["probe_url"] == ""


def test_whoami_falls_back_to_forwarded_for(client: TestClient) -> None:
    body = client.get(
        "/api/v1/public/whoami",
        headers={"X-Forwarded-For": "198.51.100.7, 10.0.0.1"},
    ).json()
    assert body["ip"] == "198.51.100.7"


def test_whoami_rejects_garbage_ip(client: TestClient) -> None:
    body = client.get(
        "/api/v1/public/whoami", headers={"CF-Connecting-IP": "not-an-ip"}
    ).json()
    assert body["ip"] in {None, "127.0.0.1", "testclient"}


def test_whoami_device_classification(client: TestClient) -> None:
    cases = {
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Edg/120.0": "Edge",
        "Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) Safari/604.1": "Safari",
        "Googlebot/2.1 (+http://www.google.com/bot.html)": "unknown",
    }
    for ua, browser in cases.items():
        body = client.get("/api/v1/public/whoami", headers={"User-Agent": ua}).json()
        if "Googlebot" in ua:
            assert body["device"]["type"] == "bot"
        else:
            assert body["device"]["browser"] == browser
    tablet = client.get(
        "/api/v1/public/whoami",
        headers={"User-Agent": "Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X)"},
    ).json()
    assert tablet["device"]["type"] == "tablet"


# ------------------------------------------- 在线状态文案规则（status_rules，W15）


def _put_setting(client: TestClient, key: str, value: dict) -> object:
    return client.put(
        f"/api/v1/admin/settings/{key}", json={"value": value}, headers=ADMIN_HEADERS
    )


def _post_kpm(client: TestClient, device, kpm: float, seq: int) -> None:
    response = post_fields(
        client,
        device,
        {
            "keyboard_avg_kpm": kpm,
            "screen_locked": False,
            "last_user_input_at": int(time.time()),
        },
        seq=seq,
    )
    assert response.status_code == 201, response.text


def test_status_rules_defaults_present(client: TestClient) -> None:
    settings = client.get("/api/v1/admin/settings", headers=ADMIN_HEADERS).json()["settings"]
    rules = settings["status_rules"]
    assert rules["enabled"] is True
    assert [item["text"] for item in rules["rules"]] == ["奋笔疾书", "干不动一点"]
    assert rules["rules"][0]["field"] == "keyboard_avg_kpm"


def test_status_rules_replace_device_label(client: TestClient, device: DeviceAuth) -> None:
    """平均敲击速度 ≥120 显示「奋笔疾书」，<10 显示「干不动一点」，中间回退默认文案。"""
    _post_kpm(client, device, 200.0, seq=31)
    assert public_payload(client)["devices"][0]["state_label"] == "奋笔疾书"

    _post_kpm(client, device, 3.0, seq=32)
    assert public_payload(client)["devices"][0]["state_label"] == "干不动一点"

    _post_kpm(client, device, 60.0, seq=33)
    label = public_payload(client)["devices"][0]["state_label"]
    assert label not in {"奋笔疾书", "干不动一点"}
    # 只替换文案，state 仍由活动判定决定
    assert public_payload(client)["devices"][0]["state"] == "active"


def test_status_rules_first_match_wins(client: TestClient, device: DeviceAuth) -> None:
    _put_setting(
        client,
        "status_rules",
        {
            "enabled": True,
            "rules": [
                {"field": "keyboard_avg_kpm", "op": ">=", "value": 10, "text": "甲", "tone": "ok"},
                {"field": "keyboard_avg_kpm", "op": ">=", "value": 10, "text": "乙", "tone": "ok"},
            ],
        },
    )
    _post_kpm(client, device, 50.0, seq=34)
    assert public_payload(client)["devices"][0]["state_label"] == "甲"


def test_status_rules_disabled_keeps_default_label(
    client: TestClient, device: DeviceAuth
) -> None:
    _put_setting(client, "status_rules", {"enabled": False, "rules": []})
    _post_kpm(client, device, 200.0, seq=35)
    assert public_payload(client)["devices"][0]["state_label"] == "正在使用"


def test_status_rules_ignore_stale_field(client: TestClient, device: DeviceAuth) -> None:
    """过期证据不能用来改文案：用一条 130 秒前的时间点上报，规则不应命中。"""
    response = post_fields(
        client,
        device,
        {"keyboard_avg_kpm": 200.0, "screen_locked": False},
        seq=36,
        observed_at=int(time.time()) - 130,
    )
    assert response.status_code == 201, response.text
    assert public_payload(client)["devices"][0]["state_label"] != "奋笔疾书"


def test_status_rules_can_use_private_field(client: TestClient, device: DeviceAuth) -> None:
    """`keyboard_avg_kpm` 是 private，但规则判定用的是原始值，不受公开白名单限制。"""
    _post_kpm(client, device, 300.0, seq=37)
    payload = public_payload(client)
    assert "keyboard_avg_kpm" not in payload["devices"][0]["fields"]
    assert payload["devices"][0]["state_label"] == "奋笔疾书"


def _rule(**overrides: object) -> dict:
    """构造一条合法规则，便于参数化时只改一个字段。"""
    item: dict = {
        "field": "cpu_percent",
        "op": ">",
        "value": 1,
        "text": "x",
        "tone": "ok",
    }
    item.update(overrides)
    return item


def _rules_payload(*items: dict) -> dict:
    return {"enabled": True, "rules": list(items)}


@pytest.mark.parametrize(
    "bad",
    [
        {"enabled": "yes", "rules": []},
        {"enabled": True, "rules": "x"},
        _rules_payload(_rule(field="evil")),
        _rules_payload(_rule(op="~")),
        _rules_payload(_rule(value="1")),
        _rules_payload(_rule(text="")),
        _rules_payload(_rule(tone="loud")),
        _rules_payload(_rule(evil=1)),
        _rules_payload(_rule(text="x" * 41)),
        {"enabled": True, "rules": [], "evil": 1},
    ],
)
def test_status_rules_validation_rejects(client: TestClient, bad: dict) -> None:
    assert _put_setting(client, "status_rules", bad).status_code == 422


def test_status_rules_max_ten(client: TestClient) -> None:
    rule = {"field": "cpu_percent", "op": ">", "value": 1, "text": "x", "tone": "ok"}
    assert _put_setting(
        client, "status_rules", {"enabled": True, "rules": [rule] * 10}
    ).status_code == 200
    assert _put_setting(
        client, "status_rules", {"enabled": True, "rules": [rule] * 11}
    ).status_code == 422


def test_theme_mode_validation_and_public_exposure(client: TestClient) -> None:
    assert public_payload(client)["theme"]["mode"] == "light"
    bad = client.put(
        "/api/v1/admin/settings/theme",
        json={"value": {"mode": "sepia"}},
        headers=ADMIN_HEADERS,
    )
    assert bad.status_code == 422
    ok = client.put(
        "/api/v1/admin/settings/theme",
        json={"value": {"mode": "dark", "accent": "#7c9cff"}},
        headers=ADMIN_HEADERS,
    )
    assert ok.status_code == 200
    payload = public_payload(client)
    assert payload["theme"]["mode"] == "dark"
    assert payload["theme"]["accent"] == "#7c9cff"


def test_keyboard_avg_kpm_field_registered(client: TestClient) -> None:
    fields = client.get("/api/v1/admin/fields", headers=ADMIN_HEADERS).json()["fields"]
    entry = next(item for item in fields if item["key"] == "keyboard_avg_kpm")
    assert entry["value_type"] == "float"
    assert entry["privacy"] == "private"
    assert entry["min_interval_seconds"] == 60
