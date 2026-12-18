"""活动判定（docs/07-activity-analysis.md）。

纯函数实现：输入设备快照 + 阈值，输出设备状态、总体级别与联系提示。
不读数据库、不读时钟，便于单元测试覆盖每个分支。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

DEVICE_STATES = (
    "active",
    "recently_active",
    "idle",
    "locked",
    "offline",
    "unknown",
)

OVERALL_LEVELS = ("likely_active", "recently_active", "no_clear_activity", "unknown")

MANUAL_STATUSES = ("available", "busy", "resting", "later", "do_not_disturb")

# 手动状态到总体颜色的映射（文案由所有者配置）。
MANUAL_LEVELS: dict[str, str] = {
    "available": "likely_active",
    "busy": "no_clear_activity",
    "resting": "no_clear_activity",
    "later": "no_clear_activity",
    "do_not_disturb": "no_clear_activity",
}

MANUAL_TONES: dict[str, str] = {
    "available": "ok",
    "busy": "busy",
    "resting": "busy",
    "later": "warn",
    "do_not_disturb": "busy",
}

DEFAULT_THRESHOLDS: dict[str, int] = {
    "offline_after_seconds": 180,
    "field_default_ttl_seconds": 120,
    "active_kb_1m": 5,
    "recent_kb_5m": 10,
    "active_input_window_seconds": 120,
    "recent_input_window_seconds": 900,
    "phone_active_window_seconds": 300,
    "phone_recent_window_seconds": 900,
    # 手机心跳最快 15 分钟一次（JobScheduler 下限），不能用电脑的 180 秒；
    # 默认 1800 秒 = 2 个周期，容忍一次调度延迟。见 docs/07 §5.2、docs/clients/android.md §4.1。
    "phone_offline_after_seconds": 1800,
    "stale_multiplier": 3,
    "event_debounce_seconds": 60,
}


@dataclass(frozen=True, slots=True)
class FieldState:
    key: str
    value: Any
    observed_at: int
    quality: str
    ttl: int


@dataclass(frozen=True, slots=True)
class DeviceSnapshot:
    id: str
    display_name: str
    kind: str
    platform: str
    sort_order: int
    last_seen_at: int | None
    offline_declared_at: int | None
    fields: Mapping[str, FieldState]
    visible_public: bool = True
    enabled: bool = True

    def field(self, key: str) -> FieldState | None:
        return self.fields.get(key)


def _threshold(thresholds: Mapping[str, int], key: str) -> int:
    return thresholds.get(key, DEFAULT_THRESHOLDS[key])


def is_offline(device: DeviceSnapshot, now: int, thresholds: Mapping[str, int]) -> bool:
    if device.offline_declared_at is not None:
        return True
    if device.last_seen_at is None:
        return True
    # 手机按自己的离线阈值判定：15 分钟一次心跳，用 180 秒会把手机在两次唤醒之间判成离线。
    key = "phone_offline_after_seconds" if device.kind == "phone" else "offline_after_seconds"
    return now - device.last_seen_at > _threshold(thresholds, key)


def is_fresh(field: FieldState, now: int) -> bool:
    """值在 TTL 内且来源可用，才算「新鲜证据」。"""
    if field.quality != "ok" or field.value is None:
        return False
    return now - field.observed_at <= max(1, field.ttl)


def is_displayable(field: FieldState, now: int, thresholds: Mapping[str, int]) -> bool:
    """公开页可展示：超出 `stale_multiplier × ttl` 后不再显示旧值。"""
    if field.quality == "unavailable" or field.value is None:
        return False
    limit = max(1, field.ttl) * max(1, _threshold(thresholds, "stale_multiplier"))
    return now - field.observed_at <= limit


def device_state(device: DeviceSnapshot, now: int, thresholds: Mapping[str, int]) -> str:
    """单设备状态判定，顺序与 docs/07 §4 一致。"""
    if is_offline(device, now, thresholds):
        return "offline"

    fresh = {key: state for key, state in device.fields.items() if is_fresh(state, now)}

    core_keys = (
        "screen_locked",
        "screen_on",
        "last_user_input_at",
        "keyboard_last_1m",
        "keyboard_active",
        "foreground",
    )
    if not any(key in fresh for key in core_keys):
        return "unknown"

    locked = fresh.get("screen_locked")
    if locked is not None and locked.value is True:
        return "locked"

    last_input = fresh.get("last_user_input_at")
    last_input_value = last_input.value if last_input is not None else None
    if not isinstance(last_input_value, int):
        last_input_value = None

    kb1 = fresh.get("keyboard_last_1m")
    if kb1 is not None and isinstance(kb1.value, int) and kb1.value >= _threshold(
        thresholds, "active_kb_1m"
    ):
        return "active"
    # 键盘活跃布尔值（docs/11 方式 B）：客户端已按「窗口内是否达到阈值」在本地判定，
    # 服务端只需把它当作与 keyboard_last_1m 同级的证据，不重复解释阈值。
    kb_active = fresh.get("keyboard_active")
    if kb_active is not None and kb_active.value is True:
        return "active"
    if last_input_value is not None and now - last_input_value <= _threshold(
        thresholds, "active_input_window_seconds"
    ):
        return "active"

    if device.kind == "phone":
        return _phone_state(device, now, thresholds, fresh, last_input_value)

    kb5 = fresh.get("keyboard_last_5m")
    if kb5 is not None and isinstance(kb5.value, int) and kb5.value >= _threshold(
        thresholds, "recent_kb_5m"
    ):
        return "recently_active"
    if last_input_value is not None and now - last_input_value <= _threshold(
        thresholds, "recent_input_window_seconds"
    ):
        return "recently_active"

    return "idle"


def _phone_state(
    device: DeviceSnapshot,
    now: int,
    thresholds: Mapping[str, int],
    fresh: Mapping[str, FieldState],
    last_input_value: int | None,
) -> str:
    """手机判定（MVP 简化版，docs/07 §5）。

    服务端暂不保存「屏幕亮起 / 前台变化」的历史事件，因此用 `last_user_input_at`
    近似「最近有交互」。阶段 4 引入时间轴后再细化为事件驱动。
    """
    screen_on = fresh.get("screen_on")
    if screen_on is None or not isinstance(screen_on.value, bool):
        return "unknown"
    if screen_on.value:
        if last_input_value is not None and now - last_input_value <= _threshold(
            thresholds, "phone_active_window_seconds"
        ):
            return "active"
        return "idle"
    if last_input_value is not None and now - last_input_value <= _threshold(
        thresholds, "phone_recent_window_seconds"
    ):
        return "recently_active"
    return "idle"


def overall_level(states: Mapping[str, str], kinds: Mapping[str, str]) -> str:
    """总体级别：任一电脑 active 或手机 active → likely_active。"""
    if not states:
        return "unknown"
    active_computers = [
        device_id
        for device_id, state in states.items()
        if state == "active" and kinds.get(device_id) != "phone"
    ]
    active_phones = [
        device_id
        for device_id, state in states.items()
        if state == "active" and kinds.get(device_id) == "phone"
    ]
    if active_computers or active_phones:
        return "likely_active"
    if any(state == "recently_active" for state in states.values()):
        return "recently_active"
    if all(state == "unknown" for state in states.values()):
        return "unknown"
    return "no_clear_activity"


def contact_hint(
    level: str, states: Mapping[str, str], kinds: Mapping[str, str], labels: Mapping[str, str]
) -> tuple[str, str]:
    """返回 (文案, 视觉色调)；色调仅用于 UI，不含任何断言式措辞。"""
    phone_active = any(
        state == "active" and kinds.get(device_id) == "phone"
        for device_id, state in states.items()
    )
    computer_active = any(
        state == "active" and kinds.get(device_id) != "phone"
        for device_id, state in states.items()
    )
    if level == "unknown":
        return labels.get("contact.unknown", "状态暂时无法更新"), "none"
    if phone_active:
        return labels.get("contact.phone_active", "现在可能在用手机，可以尝试联系"), "ok"
    if computer_active:
        return labels.get("contact.computer_active", "电脑正在使用，可能会看到消息"), "warn"
    if level == "recently_active":
        return labels.get("contact.recently_active", "最近有活动，但目前没有明显操作"), "warn"
    return labels.get("contact.no_clear_activity", "目前设备均没有活动"), "none"


def manual_is_active(manual_status: str | None, manual_until: int | None, now: int) -> bool:
    if not manual_status:
        return False
    return not (manual_until is not None and manual_until <= now)
