"""公开序列化器单元测试（补充分支覆盖，确保隐私模块 ≥95%）。"""

from __future__ import annotations

from typing import Any

from app.analysis import engine
from app.db.models import FieldDefinition
from app.privacy import serializer

NOW = 1_000_000
T = dict(engine.DEFAULT_THRESHOLDS)


def _definition(key: str = "foreground", value_type: str = "structured") -> FieldDefinition:
    return FieldDefinition(
        key=key,
        label="测试字段",
        value_type=value_type,
        privacy="public",
        ttl_seconds=120,
        min_interval_seconds=15,
        builtin=True,
    )


def _state(value: Any, *, age: int = 0) -> engine.FieldState:
    return engine.FieldState(
        key="foreground", value=value, observed_at=NOW - age, quality="ok", ttl=120
    )


def test_public_value_returns_none_for_missing_value() -> None:
    assert serializer._public_field_value(_definition(), _state(None), {}) is None


def test_public_value_returns_none_for_non_dict_structured() -> None:
    assert serializer._public_field_value(_definition(), _state(["work"]), {}) is None


def test_public_value_returns_none_without_category() -> None:
    assert (
        serializer._public_field_value(_definition(), _state({"display_name": "App"}), {}) is None
    )


def test_public_value_structured_without_display_name() -> None:
    value = serializer._public_field_value(
        _definition(), _state({"category": "work"}), {"show_app_name": True}
    )
    assert value == {"category": "work"}


def test_public_value_includes_display_name_when_enabled() -> None:
    value = serializer._public_field_value(
        _definition(),
        _state({"category": "work", "display_name": "App A"}),
        {"show_app_name": True},
    )
    assert value == {"category": "work", "display_name": "App A"}


def test_build_public_fields_skips_undisplayable_structured_value() -> None:
    device = engine.DeviceSnapshot(
        id="dev_1",
        display_name="设备",
        kind="desktop",
        platform="windows",
        sort_order=0,
        last_seen_at=NOW,
        offline_declared_at=None,
        fields={"foreground": _state({"display_name": "App"})},
    )
    fields = serializer.build_public_fields(
        device, {"foreground": _definition()}, NOW, T, {"show_app_name": True}
    )
    assert fields == {}


def test_build_public_fields_skips_old_values() -> None:
    device = engine.DeviceSnapshot(
        id="dev_1",
        display_name="设备",
        kind="desktop",
        platform="windows",
        sort_order=0,
        last_seen_at=NOW,
        offline_declared_at=None,
        fields={"cpu_percent": _state(12.0, age=1000)},
    )
    fields = serializer.build_public_fields(
        device, {"cpu_percent": _definition("cpu_percent", "percentage")}, NOW, T, {}
    )
    assert fields == {}


def test_privacy_payload_shape() -> None:
    from app.presence.service import PresenceSnapshot

    snapshot = PresenceSnapshot(
        devices=[],
        states={},
        level="likely_active",
        auto_level="likely_active",
        contact_hint="x",
        contact_tone="ok",
        manual=None,
        computed_at=1,
        updated_at=2,
        privacy_mode=True,
    )
    payload = serializer.build_public_payload(
        snapshot,
        profile={"nickname": "n"},
        labels={"presence.private": "隐私模式"},
        options={},
        now=NOW,
        thresholds=T,
    )
    assert payload["privacy_mode"] is True
    assert payload["devices"] == []
    assert payload["presence"]["label"] == "隐私模式"
    assert "profile" not in payload


def test_device_freshness_unknown_without_fields() -> None:
    device = engine.DeviceSnapshot(
        id="dev_1",
        display_name="设备",
        kind="desktop",
        platform="windows",
        sort_order=0,
        last_seen_at=NOW,
        offline_declared_at=None,
        fields={},
    )
    assert serializer.device_freshness(device, NOW, T) == "unknown"
