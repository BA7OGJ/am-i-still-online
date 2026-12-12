"""键盘累计计数 → 活跃/速率判定的单元测试（含隐私边界断言）。"""

from __future__ import annotations

import dataclasses

import pytest

from presence_client_core.keyboard_counter import (
    MIN_WINDOW_SECONDS,
    AverageReading,
    KeyboardActivity,
    KeyboardActivityTracker,
    MinuteAverage,
    average_per_minute,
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


# --------------------------------------------------- 每分钟平均值（采样周期结算）
def test_minute_average_warmup_is_unavailable() -> None:
    average = MinuteAverage(sample_seconds=60)
    first = average.settle(0, 1_000)
    assert first.available is False
    assert first.value is None
    assert first.settled_at is None
    assert "周期" in (first.reason or "")


def test_minute_average_settles_after_one_full_period() -> None:
    average = MinuteAverage(sample_seconds=60)
    average.settle(0, 1_000)
    reading = average.settle(52, 1_060)
    assert reading.available is True
    assert reading.value == 52.0
    assert isinstance(reading.value, float)
    assert reading.settled_at == 1_060
    assert reading.count == 52
    assert reading.span_seconds == 60
    assert average.value == 52.0
    assert average.settled_at == 1_060


def test_minute_average_repeats_last_settlement_within_period() -> None:
    """周期内重复采集：返回上一次结算的值与时刻，不重算、不推进基线。"""
    average = MinuteAverage(sample_seconds=60)
    average.settle(0, 1_000)
    first = average.settle(52, 1_060)
    assert first.value == 52.0

    again = average.settle(70, 1_090)
    assert again.available is True
    assert again.value == 52.0
    assert again.settled_at == 1_060
    # 基线没有被 1_090 这次调用吃掉：上一周期仍是「1_060 的 52 次」。
    assert again.count == 52
    assert again.span_seconds == 60

    # 再跑满一个周期：只统计上次结算之后的增量（100 - 52 = 48）。
    next_period = average.settle(100, 1_120)
    assert next_period.value == 48.0
    assert next_period.settled_at == 1_120


def test_minute_average_rounds_to_one_decimal_with_real_span() -> None:
    average = MinuteAverage(sample_seconds=60)
    average.settle(0, 0)
    # 正好一个周期：6 次 → 6.0。
    assert average.settle(6, 60).value == 6.0
    # 90 秒才结算一次（客户端抖动/漏拍）：分母用真实跨度，13*60/90 = 8.666… → 8.7。
    reading = average.settle(19, 150)
    assert reading.span_seconds == 90
    assert reading.value == 8.7


def test_average_span_guard_rejects_short_span() -> None:
    """跨度为采样周期的 80% 才给值（47/60 不足，48/60 正好）。"""
    assert average_per_minute(10, 47, 60) is None
    assert average_per_minute(10, 48, 60) == 12.5
    assert average_per_minute(10, 0, 60) is None
    assert average_per_minute(10, 60, 60) == 10.0

    # 跨度没到 80% 时 MinuteAverage 一律不可用（不用 0 或上次值冒充）。
    average = MinuteAverage(sample_seconds=60)
    average.settle(0, 0)
    early = average.settle(10, 30)
    assert early.available is False
    assert early.value is None
    assert early.settled_at is None
    assert early.reason


def test_minute_average_counter_reset_rebuilds_baseline() -> None:
    average = MinuteAverage(sample_seconds=60)
    average.settle(0, 0)
    assert average.settle(30, 60).value == 30.0

    # 跨天重置：旧平均值作废，重新等新基线跑满（不产生负值、不复读旧值）。
    reset = average.settle(0, 70)
    assert reset.available is False
    assert "重置" in (reset.reason or "")
    assert average.value is None
    assert average.settled_at is None

    assert average.settle(24, 100).available is False
    settled = average.settle(48, 130)
    assert settled.value == 48.0
    assert settled.settled_at == 130


def test_minute_average_long_gap_is_treated_as_interrupted() -> None:
    average = MinuteAverage(sample_seconds=60)
    average.settle(0, 0)
    assert average.settle(60, 60).value == 60.0
    # 超过 2 个周期才回来：中间漏采，累计差值不再可信。
    interrupted = average.settle(120, 200)
    assert interrupted.available is False
    assert "中断" in (interrupted.reason or "")
    assert average.value is None


def test_minute_average_source_unavailable_keeps_baseline() -> None:
    average = MinuteAverage(sample_seconds=60)
    average.settle(0, 0)
    missing = average.settle(None, 30)
    assert missing.available is False
    # 来源恢复且本周期仍在跨度上限内 → 可以直接结算。
    assert average.settle(52, 60).value == 52.0


@pytest.mark.parametrize("bad", [29, 601, 0, -60])
def test_minute_average_rejects_out_of_range_sample_seconds(bad: int) -> None:
    with pytest.raises(ValueError):
        MinuteAverage(sample_seconds=bad)


@pytest.mark.parametrize("ok", [30, 60, 600])
def test_minute_average_accepts_sample_seconds_bounds(ok: int) -> None:
    assert MinuteAverage(sample_seconds=ok).sample_seconds == ok


def test_minute_average_payload_has_no_free_text_fields() -> None:
    """隐私断言：结算结果只有布尔值/数字；唯一的字符串是本地诊断 reason。"""
    allowed = {
        "available": "bool",
        "value": "float | None",
        "settled_at": "int | None",
        "span_seconds": "int",
        "count": "int",
        "reason": "str | None",
    }
    fields = dataclasses.fields(AverageReading)
    assert {field.name for field in fields} == set(allowed)
    for field in fields:
        assert str(field.type) == allowed[field.name], field.name

