"""键盘累计计数 → 活跃/速率判定的单元测试（含隐私边界断言）。"""

from __future__ import annotations

import dataclasses

import pytest

from presence_client_core.keyboard_counter import (
    MIN_WINDOW_SECONDS,
    KeyboardActivity,
    KeyboardActivityTracker,
)


def _feed(
    tracker: KeyboardActivityTracker,
    *,
    start: int,
    step: int,
    per_step: int,
    steps: int,
) -> KeyboardActivity:
    """按固定步长喂入累计计数，返回最后一次判定。"""
    total = 0
    activity = tracker.observe(total, start)
    for index in range(1, steps + 1):
        total += per_step
        activity = tracker.observe(total, start + step * index)
    return activity


# --------------------------------------------------------------------- 基本判定
def test_warmup_returns_unavailable_without_fabricating_zero() -> None:
    tracker = KeyboardActivityTracker(window_seconds=60, threshold_per_minute=50)
    activity = tracker.observe(0, 1000)
    assert activity.available is False
    assert activity.reason is not None
    assert activity.count_in_window == 0


def test_steady_typing_above_threshold_is_active() -> None:
    tracker = KeyboardActivityTracker(window_seconds=60, threshold_per_minute=50)
    # 每 15 秒 52 次/分 → 60 秒窗口内共 52 次。
    activity = _feed(tracker, start=1_000, step=15, per_step=13, steps=4)
    assert activity.available is True
    assert activity.count_in_window == 52
    assert activity.rate_per_minute == 52.0
    assert activity.active is True


def test_below_threshold_is_not_active() -> None:
    tracker = KeyboardActivityTracker(window_seconds=60, threshold_per_minute=50)
    activity = _feed(tracker, start=1_000, step=15, per_step=12, steps=4)
    assert activity.available is True
    assert activity.rate_per_minute == 48.0
    assert activity.active is False


def test_threshold_boundary_is_inclusive() -> None:
    tracker = KeyboardActivityTracker(window_seconds=60, threshold_per_minute=50)
    activity = _feed(tracker, start=1_000, step=15, per_step=12, steps=4)
    assert activity.active is False
    # 再来一次刚好补到 50 次/分（12.5 次/15s 不可拆，改用 100 次/120s 精确命中）。
    longer = KeyboardActivityTracker(window_seconds=120, threshold_per_minute=50)
    boundary = _feed(longer, start=1_000, step=30, per_step=25, steps=4)
    assert boundary.available is True
    assert boundary.rate_per_minute == 50.0
    assert boundary.active is True


def test_rate_scales_with_window_length() -> None:
    tracker = KeyboardActivityTracker(window_seconds=120, threshold_per_minute=50)
    # 120 秒内 100 次 → 50 次/分。
    activity = _feed(tracker, start=0, step=30, per_step=25, steps=4)
    assert activity.count_in_window == 100
    assert activity.rate_per_minute == 50.0


# ----------------------------------------------------------------- 采样健壮性
def test_duplicate_observe_in_same_second_is_idempotent() -> None:
    tracker = KeyboardActivityTracker(window_seconds=60)
    _feed(tracker, start=0, step=15, per_step=13, steps=4)
    before = tracker.sample_count()
    first = tracker.observe(52, 60)
    second = tracker.observe(52, 60)
    assert tracker.sample_count() == before
    assert first == second


def test_counter_reset_rebuilds_baseline() -> None:
    tracker = KeyboardActivityTracker(window_seconds=60, threshold_per_minute=50)
    _feed(tracker, start=0, step=15, per_step=13, steps=4)
    # 跨天重置：累计计数归零，必须等新窗口跑满后才给结论。
    reset = tracker.observe(0, 75)
    assert reset.available is False
    assert "重置" in (reset.reason or "")
    activity = _feed(tracker, start=75, step=15, per_step=13, steps=4)
    assert activity.available is True
    assert activity.count_in_window == 52


def test_missing_source_is_unavailable_but_keeps_baseline() -> None:
    tracker = KeyboardActivityTracker(window_seconds=60, threshold_per_minute=50)
    _feed(tracker, start=0, step=15, per_step=13, steps=4)
    missing = tracker.observe(None, 61)
    assert missing.available is False
    # 来源恢复且基线仍够新 → 直接能算（不是永久失效）。
    recovered = tracker.observe(52, 62)
    assert recovered.available is True


def test_long_gap_is_treated_as_interrupted_sampling() -> None:
    tracker = KeyboardActivityTracker(window_seconds=60, threshold_per_minute=50)
    tracker.observe(0, 0)
    activity = tracker.observe(500, 600)
    assert activity.available is False
    assert "中断" in (activity.reason or "")


def test_clock_rollback_is_reported_as_unavailable() -> None:
    tracker = KeyboardActivityTracker(window_seconds=60)
    tracker.observe(10, 1_000)
    rollback = tracker.observe(20, 900)
    assert rollback.available is False
    assert "回退" in (rollback.reason or "")


def test_sample_buffer_is_bounded() -> None:
    tracker = KeyboardActivityTracker(window_seconds=60, max_samples=8)
    for total in range(1, 201):
        tracker.observe(total, total)
    assert tracker.sample_count() <= 8


@pytest.mark.parametrize("bad", [-1, 1.5, True, "12"])
def test_rejects_non_integer_or_negative_total(bad: object) -> None:
    tracker = KeyboardActivityTracker()
    with pytest.raises(ValueError):
        tracker.observe(bad, 1000)  # type: ignore[arg-type]


def test_tracker_rejects_too_short_window() -> None:
    with pytest.raises(ValueError):
        KeyboardActivityTracker(window_seconds=MIN_WINDOW_SECONDS - 1)
    with pytest.raises(ValueError):
        KeyboardActivityTracker(threshold_per_minute=0)


def test_reset_clears_samples() -> None:
    tracker = KeyboardActivityTracker()
    _feed(tracker, start=0, step=15, per_step=13, steps=4)
    tracker.reset()
    assert tracker.sample_count() == 0
    assert tracker.observe(100, 1000).available is False


# --------------------------------------------------------------- 隐私边界断言
def test_activity_payload_has_no_free_text_fields() -> None:
    """对外结果只允许布尔值/浮点数/整数；唯一的字符串是本地诊断 reason。"""
    fields = dataclasses.fields(KeyboardActivity)
    allowed = {
        "available": "bool",
        "active": "bool",
        "rate_per_minute": "float",
        "count_in_window": "int",
        "window_seconds": "int",
        "observed_at": "int",
        "reason": "str | None",
    }
    assert {field.name for field in fields} == set(allowed)
    for field in fields:
        assert str(field.type) == allowed[field.name], field.name


def test_activity_values_are_plain_numbers() -> None:
    tracker = KeyboardActivityTracker(window_seconds=60, threshold_per_minute=50)
    activity = _feed(tracker, start=0, step=15, per_step=13, steps=4)
    assert isinstance(activity.active, bool)
    assert isinstance(activity.rate_per_minute, float)
    assert activity.reason is None
