"""客户端接入契约测试：Windows / Linux / Android 三种典型载荷走同一套规则。

这不是"再测一遍上报接口"，而是把 **docs/clients/README.md 的契约**固定成可执行断言：

1. 三端都必须带同样的鉴权头（`Bearer` + `X-Timestamp` + `X-Nonce`）；
2. `seq` 幂等在三个端点间一致（重复 seq → 409，客户端视为成功）；
3. 三端上报的每个键都必须在字段 registry（`GET /api/v1/admin/fields`）里注册；
4. `null` 一律落成 `unavailable`，绝不伪造值；
5. Linux 四项状态与 Android 预留字段都在 registry 中。

若未来给某端加了新字段却忘了注册，这里会先红。
"""

from __future__ import annotations

import time

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import DeviceField
from tests.conftest import (
    ADMIN_HEADERS,
    DeviceAuth,
    create_device,
    device_headers,
    post_fields,
)

#: Windows 端典型载荷（clients/windows 的采集器全集）。
WINDOWS_FIELDS: dict[str, object] = {
    "cpu_percent": 13.1,
    "memory_percent": 61.2,
    "memory_used_mb": 8192,
    "disk_percent": 44.0,
    "screen_locked": False,
    "network_type": "wifi",
    "foreground": {"category": "work", "display_name": "VS Code"},
    "last_user_input_at": 1_700_000_000,
    "uptime_seconds": 86_412,
    "keyboard_last_1m": 41,
    "keyboard_active": True,
    "keyboard_rate_kpm": 41.5,
}

#: Linux 端精简载荷（docs/10 收缩后的四项状态）。
LINUX_FIELDS: dict[str, object] = {
    "uptime_seconds": 11_577,
    "battery_percent": 99,
    "charging": True,
    "power_mode": "performance",
    "online": True,
}

#: Android 端预留载荷（docs/clients/android.md §5.1 + 可选的 foreground）。
ANDROID_FIELDS: dict[str, object] = {
    "battery_percent": 72,
    "charging": False,
    "network_type": "mobile",
    "screen_on": True,
    "foreground": {"category": "chat", "display_name": "消息"},
}


def _registry_keys(client: TestClient) -> set[str]:
    response = client.get("/api/v1/admin/fields", headers=ADMIN_HEADERS)
    assert response.status_code == 200, response.text
    return {item["key"] for item in response.json()["fields"]}


def _three_devices(client: TestClient) -> dict[str, DeviceAuth]:
    return {
        "windows": create_device(client, slug="win-1", platform="windows", kind="laptop"),
        "linux": create_device(client, slug="linux-1", platform="linux", kind="laptop"),
        "android": create_device(client, slug="android-1", platform="android", kind="phone"),
    }


def test_every_client_reports_through_the_same_contract(client: TestClient) -> None:
    """三端同一套端点/请求头/seq：各自上报都不会被拒。"""
    devices = _three_devices(client)
    payloads = {
        "windows": WINDOWS_FIELDS,
        "linux": LINUX_FIELDS,
        "android": ANDROID_FIELDS,
    }

    accepted: dict[str, list[str]] = {}
    for platform, fields in payloads.items():
        response = post_fields(client, devices[platform], fields, seq=1)
        assert response.status_code == 201, (platform, response.text)
        body = response.json()
        assert body["rejected_fields"] == [], (platform, body["rejected_fields"])
        accepted[platform] = body["accepted_fields"]

    assert set(accepted["windows"]) == set(WINDOWS_FIELDS)
    assert set(accepted["linux"]) == set(LINUX_FIELDS)
    assert set(accepted["android"]) == set(ANDROID_FIELDS)


def test_platform_values_are_persisted(client: TestClient) -> None:
    _three_devices(client)
    listing = client.get("/api/v1/admin/devices", headers=ADMIN_HEADERS).json()["devices"]
    by_slug = {item["slug"]: item for item in listing}
    assert by_slug["win-1"]["platform"] == "windows"
    assert by_slug["linux-1"]["platform"] == "linux"
    assert by_slug["android-1"]["platform"] == "android"
    assert by_slug["android-1"]["kind"] == "phone"


def test_seq_is_idempotent_across_channels(client: TestClient) -> None:
    """同一设备同一 seq 重复提交 → 409，三端等价（客户端按成功处理）。"""
    device = create_device(client, slug="win-dup", platform="windows")
    headers = device_headers(device)

    first = client.post(
        f"/api/v1/devices/{device.id}/heartbeat",
        json={"seq": 5, "client_version": "test"},
        headers=headers,
    )
    assert first.status_code == 200, first.text

    duplicate = client.post(
        f"/api/v1/devices/{device.id}/heartbeat",
        json={"seq": 5, "client_version": "test"},
        headers=device_headers(device),
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "duplicate_seq"

    # fields 通道与 heartbeat 共享同一个 seq 空间。
    fields_dup = client.post(
        f"/api/v1/devices/{device.id}/fields",
        json={"seq": 5, "fields": {"cpu_percent": 1.0}},
        headers=device_headers(device),
    )
    assert fields_dup.status_code == 409


def test_registry_covers_all_client_fields(client: TestClient) -> None:
    """三端载荷里的每个键都必须在服务端 registry 注册，否则会被静默拒收。"""
    registry = _registry_keys(client)
    used = set(WINDOWS_FIELDS) | set(LINUX_FIELDS) | set(ANDROID_FIELDS)
    missing = used - registry
    assert missing == set(), f"未注册的字段：{sorted(missing)}"


def test_linux_and_android_field_subsets_registered(client: TestClient) -> None:
    registry = _registry_keys(client)
    assert set(LINUX_FIELDS) <= registry
    assert set(ANDROID_FIELDS) <= registry
    # Android 端明确不上报的键，文档禁止但服务端仍注册着：这里只钉住"不能少"的一侧。
    assert "power_mode" in registry
    assert "keyboard_active" in registry


def test_null_means_unavailable_not_fake_value(
    client: TestClient, db: Session
) -> None:
    """`null` 落库为 unavailable，公开页显示未知且不回填旧值。"""
    device = create_device(client, slug="win-null", platform="windows")

    assert post_fields(client, device, {"cpu_percent": 12.5}, seq=1).status_code == 201
    row = db.scalars(
        select(DeviceField).where(
            DeviceField.device_id == device.id, DeviceField.field_key == "cpu_percent"
        )
    ).one()
    assert row.quality == "ok"

    # 客户端明确表示"这次拿不到"。
    assert post_fields(client, device, {"cpu_percent": None}, seq=2).status_code == 201
    db.expire_all()
    row = db.scalars(
        select(DeviceField).where(
            DeviceField.device_id == device.id, DeviceField.field_key == "cpu_percent"
        )
    ).one()
    assert row.quality == "unavailable"
    assert row.value_num is None

    card = client.get("/api/v1/public/presence").json()["devices"][0]
    assert "cpu_percent" not in card["fields"]


def test_all_clients_need_auth_headers(client: TestClient) -> None:
    """三端都必须带同样的三个头；缺任何一个都 401。"""
    device = create_device(client, slug="win-auth", platform="windows")
    url = f"/api/v1/devices/{device.id}/heartbeat"
    body = {"seq": 1, "client_version": "test"}

    assert client.post(url, json=body).status_code == 401
    assert (
        client.post(url, json=body, headers={"Authorization": f"Bearer {device.token}"}).status_code
        == 401
    )
    assert (
        client.post(
            url,
            json=body,
            headers={
                "Authorization": f"Bearer {device.token}",
                "X-Timestamp": str(int(time.time())),
            },
        ).status_code
        == 401
    )
    assert (
        client.post(url, json=body, headers=device_headers(device)).status_code
        == 200
    )


# ---------------------------------------------------------------- 三端逐项对齐


def test_all_three_platforms_require_the_same_replay_headers(client: TestClient) -> None:
    """Windows / Linux / Android 都缺一不可：Token、X-Timestamp、X-Nonce。"""
    devices = _three_devices(client)
    payloads = {
        "windows": WINDOWS_FIELDS,
        "linux": LINUX_FIELDS,
        "android": ANDROID_FIELDS,
    }

    for platform, fields in payloads.items():
        device = devices[platform]
        url = f"/api/v1/devices/{device.id}/fields"
        body = {"seq": 21, "fields": fields}

        # 完全不带鉴权头。
        assert client.post(url, json=body).status_code == 401, platform

        # 只带 Bearer：仍缺 X-Timestamp / X-Nonce。
        assert (
            client.post(
                url, json=body, headers={"Authorization": f"Bearer {device.token}"}
            ).status_code
            == 401
        ), platform

        # 补齐时间戳与有效 nonce 后，三端都走同一份 schema。
        response = client.post(url, json=body, headers=device_headers(device))
        assert response.status_code == 201, (platform, response.text)
        assert response.json()["rejected_fields"] == [], (platform, response.text)


def test_seq_is_idempotent_for_every_platform(client: TestClient) -> None:
    """同一设备的 seq 幂等不因平台而变：重复 fields / 跨通道复用都返回 409。"""
    devices = _three_devices(client)

    for platform, device in devices.items():
        response = post_fields(client, device, {"uptime_seconds": 100}, seq=30)
        assert response.status_code == 201, (platform, response.text)

        duplicate = post_fields(client, device, {"uptime_seconds": 101}, seq=30)
        assert duplicate.status_code == 409, (platform, duplicate.text)
        assert duplicate.json()["error"]["code"] == "duplicate_seq"

        # fields 与 heartbeat 共享 seq 空间：同一 seq 在另一条通道也不能重复使用。
        heartbeat = client.post(
            f"/api/v1/devices/{device.id}/heartbeat",
            json={"seq": 30, "client_version": "test"},
            headers=device_headers(device),
        )
        assert heartbeat.status_code == 409, (platform, heartbeat.text)


def test_null_is_unavailable_for_every_platform(client: TestClient, db: Session) -> None:
    """三端上报 `null` 都落成 unavailable：不伪造、不回填、不进公开页。"""
    devices = _three_devices(client)
    null_field = {
        "windows": "cpu_percent",
        "linux": "power_mode",
        "android": "battery_percent",
    }

    for platform, device in devices.items():
        key = null_field[platform]
        response = post_fields(client, device, {key: None}, seq=40)
        assert response.status_code == 201, (platform, response.text)

        db.expire_all()
        row = db.scalars(
            select(DeviceField).where(
                DeviceField.device_id == device.id, DeviceField.field_key == key
            )
        ).one()
        assert row.quality == "unavailable", platform
        assert row.value_text is None, platform
        assert row.value_num is None, platform

        cards = {
            card["id"]: card
            for card in client.get("/api/v1/public/presence").json()["devices"]
        }
        assert key not in cards[device.id]["fields"], platform


def test_registry_is_exactly_the_builtin_seed(client: TestClient) -> None:
    """`GET /admin/fields` 暴露的键必须与 `seed.BUILTIN_FIELDS` 一致（当前 21 个）。"""
    from app.db.seed import BUILTIN_FIELDS

    expected = {row[0] for row in BUILTIN_FIELDS}
    assert len(expected) == 21, "字段表数量变化时必须同步 docs/05 §7 与 docs/clients/README.md"

    fields = client.get("/api/v1/admin/fields", headers=ADMIN_HEADERS).json()["fields"]
    actual = {item["key"] for item in fields}
    assert actual == expected
    assert all(item["builtin"] is True for item in fields)


def test_linux_and_android_keys_are_registered_individually(client: TestClient) -> None:
    """Linux 四项状态与 Android 预留字段逐个在 registry 中（不只做集合包含）。"""
    registry = _registry_keys(client)

    for key in ("uptime_seconds", "battery_percent", "charging", "power_mode", "online"):
        assert key in registry, f"Linux 上报键未注册：{key}"

    for key in ("battery_percent", "charging", "network_type", "screen_on", "foreground"):
        assert key in registry, f"Android 预留键未注册：{key}"
