"""活动判定状态机单元测试（docs/07，覆盖每个分支与阈值边界）。"""

from __future__ import annotations

from typing import Any

import pytest

from app.analysis import engine

NOW = 1_000_000
T = dict(engine.DEFAULT_THRESHOLDS)


def field(
    key: str,
    value: Any,
    *,
    age: int = 0,
    quality: str = "ok",
    ttl: int = 120,
) -> engine.FieldState:
    return engine.FieldState(
        key=key, value=value, observed_at=NOW - age, quality=quality, ttl=ttl
    )


def snapshot(
    fields: dict[str, engine.FieldState],
    *,
    kind: str = "desktop",
    last_seen_age: int | None = 10,
    offline_declared: int | None = None,
    device_id: str = "dev_1",
) -> engine.DeviceSnapshot:
    return engine.DeviceSnapshot(
        id=device_id,
        display_name="测试设备",
        kind=kind,
        platform="windows" if kind != "phone" else "android",
        sort_order=0,
        last_seen_at=None if last_seen_age is None else NOW - last_seen_age,
        offline_declared_at=offline_declared,
        fields=fields,
    )


# ---------------------------------------------------------------- 设备层


def test_offline_when_heartbeat_expired() -> None:
    device = snapshot({"screen_locked": field("screen_locked", False)}, last_seen_age=181)
    assert engine.device_state(device, NOW, T) == "offline"


def test_offline_at_threshold_boundary_is_still_online() -> None:
    device = snapshot({"screen_locked": field("screen_locked", False)}, last_seen_age=180)
    assert engine.device_state(device, NOW, T) != "offline"


def test_offline_when_declared() -> None:
    device = snapshot(
        {"screen_locked": field("screen_locked", False)}, offline_declared=NOW - 5
    )
    assert engine.device_state(device, NOW, T) == "offline"


def test_offline_when_never_seen() -> None:
    device = snapshot({}, last_seen_age=None)
    assert engine.device_state(device, NOW, T) == "offline"


def test_phone_offline_uses_phone_threshold() -> None:
    """手机心跳最快 15 分钟一次：用桌面 180 秒阈值会在两次唤醒之间被误判为离线。"""
    # 181 秒：桌面已离线（见上一条），但手机仍在默认 1800 秒窗口内。
    phone = snapshot({"screen_on": field("screen_on", True)}, kind="phone", last_seen_age=181)
    desktop = snapshot(
        {"screen_on": field("screen_on", True)}, kind="desktop", last_seen_age=181
    )
    assert engine.is_offline(phone, NOW, T) is False
    assert engine.is_offline(desktop, NOW, T) is True


def test_phone_offline_boundary_is_still_online() -> None:
    phone = snapshot({}, kind="phone", last_seen_age=1800)
    assert engine.is_offline(phone, NOW, T) is False


def test_phone_offline_after_phone_threshold() -> None:
    phone = snapshot({}, kind="phone", last_seen_age=1801)
    assert engine.is_offline(phone, NOW, T) is True
    assert engine.device_state(phone, NOW, T) == "offline"


def test_phone_offline_threshold_can_be_overridden() -> None:
    phone = snapshot({}, kind="phone", last_seen_age=200)
    thresholds = {**T, "phone_offline_after_seconds": 120}
    assert engine.is_offline(phone, NOW, thresholds) is True


def test_phone_offline_threshold_missing_falls_back_to_default() -> None:
    """旧数据/旧调用方没带新键时按默认 1800 判定，不会退化成 KeyError 或桌面阈值。"""
    phone = snapshot({}, kind="phone", last_seen_age=181)
    legacy = {k: v for k, v in T.items() if k != "phone_offline_after_seconds"}
    assert engine.is_offline(phone, NOW, legacy) is False
    assert engine.is_offline(phone, NOW, {"offline_after_seconds": 180}) is False


def test_unknown_when_no_core_evidence() -> None:
    # 只有 CPU 这类辅助字段，无法判断用户是否在用。
    device = snapshot({"cpu_percent": field("cpu_percent", 12.0)})
    assert engine.device_state(device, NOW, T) == "unknown"


def test_unknown_when_core_fields_unavailable() -> None:
    device = snapshot(
        {
            "screen_locked": field("screen_locked", None, quality="unavailable"),
            "last_user_input_at": field("last_user_input_at", None, quality="unavailable"),
        }
    )
    assert engine.device_state(device, NOW, T) == "unknown"


def test_locked() -> None:
    device = snapshot(
        {
            "screen_locked": field("screen_locked", True),
            "last_user_input_at": field("last_user_input_at", NOW - 5),
        }
    )
    assert engine.device_state(device, NOW, T) == "locked"


def test_active_via_keyboard_at_threshold() -> None:
    device = snapshot(
        {
            "screen_locked": field("screen_locked", False),
            "keyboard_last_1m": field("keyboard_last_1m", T["active_kb_1m"]),
        }
    )
    assert engine.device_state(device, NOW, T) == "active"


def test_recently_active_when_keyboard_below_active_threshold() -> None:
    device = snapshot(
        {
            "screen_locked": field("screen_locked", False),
            "keyboard_last_1m": field("keyboard_last_1m", T["active_kb_1m"] - 1),
            "keyboard_last_5m": field("keyboard_last_5m", T["recent_kb_5m"]),
        }
    )
    assert engine.device_state(device, NOW, T) == "recently_active"


def test_active_via_keyboard_active_boolean() -> None:
    """键盘活跃布尔值（docs/11 方式 B）单独就能把设备判为 active。"""
    device = snapshot(
        {
            "screen_locked": field("screen_locked", False),
            "keyboard_active": field("keyboard_active", True),
        }
    )
    assert engine.device_state(device, NOW, T) == "active"


def test_keyboard_active_false_is_not_active_evidence() -> None:
    device = snapshot(
        {
            "screen_locked": field("screen_locked", False),
            "keyboard_active": field("keyboard_active", False),
        }
    )
    assert engine.device_state(device, NOW, T) == "idle"


def test_stale_keyboard_active_boolean_is_ignored() -> None:
    device = snapshot(
        {
            "screen_locked": field("screen_locked", False),
            "keyboard_active": field("keyboard_active", True, age=121),
        }
    )
    assert engine.device_state(device, NOW, T) != "active"


def test_active_via_last_input_exact_window() -> None:
    device = snapshot(
        {
            "screen_locked": field("screen_locked", False),
            "last_user_input_at": field(
                "last_user_input_at", NOW - T["active_input_window_seconds"]
            ),
        }
    )
    assert engine.device_state(device, NOW, T) == "active"


def test_recently_active_when_input_just_outside_active_window() -> None:
    device = snapshot(
        {
            "screen_locked": field("screen_locked", False),
            "last_user_input_at": field(
                "last_user_input_at", NOW - T["active_input_window_seconds"] - 1
            ),
        }
    )
    assert engine.device_state(device, NOW, T) == "recently_active"


def test_idle_when_input_long_ago() -> None:
    device = snapshot(
        {
            "screen_locked": field("screen_locked", False),
            "last_user_input_at": field("last_user_input_at", NOW - 3600),
        }
    )
    assert engine.device_state(device, NOW, T) == "idle"


def test_stale_evidence_does_not_count() -> None:
    # 值超出 TTL 后不能作为证据（避免用旧值冒充新值）。
    device = snapshot(
        {
            "screen_locked": field("screen_locked", False, age=200),
            "last_user_input_at": field("last_user_input_at", NOW - 5, age=200),
        }
    )
    assert engine.device_state(device, NOW, T) == "unknown"


def test_foreground_alone_is_not_enough_for_active() -> None:
    device = snapshot(
        {
            "screen_locked": field("screen_locked", False),
            "foreground": field("foreground", {"category": "work"}),
        }
    )
    assert engine.device_state(device, NOW, T) == "idle"


# ---------------------------------------------------------------- 手机


def test_phone_active_with_screen_on_and_recent_input() -> None:
    device = snapshot(
        {
            "screen_on": field("screen_on", True),
            "last_user_input_at": field("last_user_input_at", NOW - 60),
        },
        kind="phone",
    )
    assert engine.device_state(device, NOW, T) == "active"


def test_phone_idle_when_screen_on_but_no_input() -> None:
    device = snapshot(
        {
            "screen_on": field("screen_on", True),
            "last_user_input_at": field("last_user_input_at", NOW - 3600),
        },
        kind="phone",
    )
    assert engine.device_state(device, NOW, T) == "idle"


def test_phone_recently_active_after_screen_off() -> None:
    device = snapshot(
        {
            "screen_on": field("screen_on", False),
            "last_user_input_at": field("last_user_input_at", NOW - 400),
        },
        kind="phone",
    )
    assert engine.device_state(device, NOW, T) == "recently_active"


def test_phone_idle_after_screen_off_long_ago() -> None:
    device = snapshot(
        {
            "screen_on": field("screen_on", False),
            "last_user_input_at": field("last_user_input_at", NOW - 5000),
        },
        kind="phone",
    )
    assert engine.device_state(device, NOW, T) == "idle"


def test_phone_unknown_without_screen_state() -> None:
    device = snapshot({"battery_percent": field("battery_percent", 50)}, kind="phone")
    assert engine.device_state(device, NOW, T) == "unknown"


# ---------------------------------------------------------------- 总体


def test_overall_likely_active_from_computer() -> None:
    states = {"dev_1": "active"}
    kinds = {"dev_1": "desktop"}
    assert engine.overall_level(states, kinds) == "likely_active"


def test_overall_likely_active_from_phone() -> None:
    states = {"dev_1": "active"}
    kinds = {"dev_1": "phone"}
    assert engine.overall_level(states, kinds) == "likely_active"


def test_overall_recently_active() -> None:
    states = {"dev_1": "recently_active", "dev_2": "idle"}
    kinds = {"dev_1": "desktop", "dev_2": "phone"}
    assert engine.overall_level(states, kinds) == "recently_active"


def test_overall_no_clear_activity() -> None:
    states = {"dev_1": "idle", "dev_2": "locked", "dev_3": "offline"}
    kinds = {"dev_1": "desktop", "dev_2": "laptop", "dev_3": "phone"}
    assert engine.overall_level(states, kinds) == "no_clear_activity"


def test_overall_unknown_when_all_unknown() -> None:
    states = {"dev_1": "unknown", "dev_2": "unknown"}
    kinds = {"dev_1": "desktop", "dev_2": "phone"}
    assert engine.overall_level(states, kinds) == "unknown"


def test_overall_unknown_with_no_devices() -> None:
    assert engine.overall_level({}, {}) == "unknown"


# ---------------------------------------------------------------- 联系提示


@pytest.mark.parametrize(
    ("states", "kinds", "level", "expected_key", "tone"),
    [
        ({"d1": "unknown"}, {"d1": "desktop"}, "unknown", "contact.unknown", "none"),
        ({"d1": "active"}, {"d1": "phone"}, "likely_active", "contact.phone_active", "ok"),
        (
            {"d1": "active", "d2": "active"},
            {"d1": "desktop", "d2": "phone"},
            "likely_active",
            "contact.phone_active",
            "ok",
        ),
        (
            {"d1": "active"},
            {"d1": "desktop"},
            "likely_active",
            "contact.computer_active",
            "warn",
        ),
        (
            {"d1": "recently_active"},
            {"d1": "desktop"},
            "recently_active",
            "contact.recently_active",
            "warn",
        ),
        (
            {"d1": "idle"},
            {"d1": "desktop"},
            "no_clear_activity",
            "contact.no_clear_activity",
            "none",
        ),
    ],
)
def test_contact_hint_branches(
    states: dict[str, str],
    kinds: dict[str, str],
    level: str,
    expected_key: str,
    tone: str,
) -> None:
    labels = {"contact.unknown": "A", "contact.phone_active": "B", "contact.computer_active": "C",
              "contact.recently_active": "D", "contact.no_clear_activity": "E"}
    text, actual_tone = engine.contact_hint(level, states, kinds, labels)
    assert text == labels[expected_key]
    assert actual_tone == tone


# ---------------------------------------------------------------- 手动覆盖


def test_manual_active_until_future() -> None:
    assert engine.manual_is_active("busy", NOW + 10, NOW) is True


def test_manual_expired() -> None:
    assert engine.manual_is_active("busy", NOW, NOW) is False


def test_manual_without_until_never_expires() -> None:
    assert engine.manual_is_active("available", None, NOW) is True


def test_manual_empty_status_is_inactive() -> None:
    assert engine.manual_is_active(None, None, NOW) is False


# ---------------------------------------------------------------- 新鲜度


def test_is_fresh_boundary() -> None:
    assert engine.is_fresh(field("cpu_percent", 1.0, age=120), NOW) is True
    assert engine.is_fresh(field("cpu_percent", 1.0, age=121), NOW) is False


def test_is_displayable_uses_stale_multiplier() -> None:
    assert engine.is_displayable(field("cpu_percent", 1.0, age=360), NOW, T) is True
    assert engine.is_displayable(field("cpu_percent", 1.0, age=361), NOW, T) is False


def test_unavailable_quality_is_never_displayable() -> None:
    assert engine.is_displayable(field("cpu_percent", 1.0, quality="unavailable"), NOW, T) is False
