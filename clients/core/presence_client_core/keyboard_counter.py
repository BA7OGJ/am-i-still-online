"""键盘累计计数 → 活跃布尔值 + 速率浮点数（本地判定，不含任何按键内容）。

数据来源（`docs/11` §2 方式 B）：外部软件（如 KeyStats）发布的**当天累计敲击总次数**。
本项目不安装键盘钩子，也不接触按键名、字符或时间序列；本模块只处理两个量：

- 累计总次数的整数（单调不减；跨天重置或外部软件重启时可能回退）；
- 采样时刻（Unix 秒）。

把累计计数换成三个**对外唯一的输出**：

- ``active``：统计窗口内的敲击是否达到阈值（默认「60 秒内 ≥ 50 次」）；
- ``rate_per_minute``：换算到每分钟的敲击速率（浮点数，保留两位小数）；
- ``MinuteAverage``：**每 N 秒（默认 60）采样一次再计算**的平均敲击速度
  （浮点数，保留一位小数；周期内重复读取返回上一次结算的结果）。

三条不可放宽的规则：

1. **不猜**：窗口还没跑满、采样中断、计数来源不可用时返回 ``available=False``，
   由调用方上报 unknown；禁止用 0 或上一次的值冒充；
2. **不复读**：同一时刻的重复调用只采样一次，避免多个采集器把同一次增长重复计入；
3. **不越界**：计数回退按新基线重新开始，永不产生负值。

隐私边界：本模块的输入只有整数与时间戳，输出只有布尔值与浮点数。任何按键名称、
字符、序列或单次按键事件在这里**没有承载字段**（见 `agent.md` §6.1）。
"""

from __future__ import annotations

from dataclasses import dataclass

# 统计窗口下限：与 docs/11 §3 的「窗口 ≥ 60 秒」以及服务端的 keyboard 子通道一致。
MIN_WINDOW_SECONDS = 60
# 采样中断判定：参考样本比窗口老太多，说明中间漏采，差值不再代表「这一窗口内的敲击」。
MAX_BASELINE_SPAN_FACTOR = 2


@dataclass(frozen=True, slots=True)
class KeyboardActivity:
    """一次键盘活动判定的结果（只有布尔值、浮点数与整数，没有任何键位信息）。"""

    available: bool
    active: bool
    rate_per_minute: float
    count_in_window: int
    window_seconds: int
    observed_at: int
    reason: str | None = None


# 样本：``(采样时刻, 当时累计计数)``。
Sample = tuple[int, int]


class KeyboardActivityTracker:
    """把单调累计计数换算成滑动窗口的活跃判定。

    同时被多个采集器（`keyboard_active` / `keyboard_rate_kpm`）共用，
    因此 ``observe()`` 必须幂等：同一 ``now`` 重复调用不会重复采样。
    """

    def __init__(
        self,
        *,
        window_seconds: int = 60,
        threshold_per_minute: int = 50,
        max_samples: int = 600,
    ) -> None:
        if int(window_seconds) < MIN_WINDOW_SECONDS:
            raise ValueError(f"window_seconds 必须 ≥ {MIN_WINDOW_SECONDS}")
        if int(threshold_per_minute) < 1:
            raise ValueError("threshold_per_minute 必须是正整数")
        if int(max_samples) < 4:
            raise ValueError("max_samples 必须 ≥ 4")
        self._window = int(window_seconds)
        self._threshold = int(threshold_per_minute)
        self._max_samples = int(max_samples)
        self._samples: list[Sample] = []

    # ------------------------------------------------------------------ 读取
    @property
    def window_seconds(self) -> int:
        return self._window

    @property
    def threshold_per_minute(self) -> int:
        return self._threshold

    def sample_count(self) -> int:
        """已保留的样本数（诊断用，不含任何键位信息）。"""
        return len(self._samples)

    # ------------------------------------------------------------------ 采样
    def observe(self, total: int | None, now: int) -> KeyboardActivity:
        """记录一次累计计数并返回当前判定。

        ``total=None`` 表示计数来源不可用（文件缺失/非法/非当天），
        此时只做一次「不可用」判定，**不清空已有基线**：来源恢复后若基线仍然够新，
        可以直接得到结论，否则按「采样中断」继续返回不可用。
        """
        moment = int(now)
        if total is None:
            return self._unavailable(moment, "计数来源不可用")
        if isinstance(total, bool) or not isinstance(total, int):
            raise ValueError("累计计数必须是整数")
        if total < 0:
            raise ValueError("累计计数不能为负")

        last = self._samples[-1] if self._samples else None
        if last is not None and total < last[1]:
            # 计数回退：跨天重置或外部软件重启。清空旧基线，重新等窗口跑满。
            self._samples = [(moment, total)]
            return self._unavailable(moment, "累计计数已重置，等待新基线")
        if last is not None and moment < last[0]:
            # 时钟回拨：不把它当成新样本，避免时间轴错乱。
            return self._unavailable(moment, "采样时刻回退")
        if last is not None and moment == last[0]:
            # 同一时刻重复调用（多个采集器共用一次采样）：不重复记录。
            return self._evaluate(moment)

        self._samples.append((moment, total))
        self._prune(moment)
        return self._evaluate(moment)

    def reset(self) -> None:
        """丢弃全部基线（配置变更或外部软件重启后的显式重置）。"""
        self._samples = []

    # ------------------------------------------------------------------ 内部
    def _prune(self, now: int) -> None:
        """丢掉过老样本，保留够算窗口的那一段（内存有界）。"""
        keep_from = now - self._window * MAX_BASELINE_SPAN_FACTOR - MIN_WINDOW_SECONDS
        if len(self._samples) > self._max_samples:
            del self._samples[: len(self._samples) - self._max_samples]
        # 找到第一个不早于 keep_from 的样本下标；保留它前一个样本作为「窗口外基线」，
        # 否则窗口差值算不出来。
        index = len(self._samples)
        for offset, (ts, _total) in enumerate(self._samples):
            if ts >= keep_from:
                index = offset
                break
        if index > 0:
            self._samples = self._samples[index - 1 :]

    def _evaluate(self, now: int) -> KeyboardActivity:
        if not self._samples:
            return self._unavailable(now, "尚无采样基线")
        cutoff = now - self._window
        reference: Sample | None = None
        for sample in reversed(self._samples):
            if sample[0] <= cutoff:
                reference = sample
                break
        if reference is None:
            return self._unavailable(now, "统计窗口未跑满")
        span = now - reference[0]
        if span <= 0:
            return self._unavailable(now, "统计窗口未跑满")
        if span > self._window * MAX_BASELINE_SPAN_FACTOR:
            return self._unavailable(now, "采样中断，基线过旧")
        count = max(0, self._samples[-1][1] - reference[1])
        rate = round(count * 60.0 / span, 2)
        return KeyboardActivity(
            available=True,
            active=rate >= self._threshold,
            rate_per_minute=rate,
            count_in_window=count,
            window_seconds=self._window,
            observed_at=now,
        )

    def _unavailable(self, now: int, reason: str) -> KeyboardActivity:
        return KeyboardActivity(
            available=False,
            active=False,
            rate_per_minute=0.0,
            count_in_window=0,
            window_seconds=self._window,
            observed_at=now,
            reason=reason,
        )


# --------------------------------------------------------------- 每分钟平均值
# 「平均敲击速度」的采样口径：与 ``config.keyboard.sample_seconds`` 的合法范围一致。
MIN_SAMPLE_SECONDS = 30
MAX_SAMPLE_SECONDS = 600
DEFAULT_SAMPLE_SECONDS = 60
# 结算跨度下限：不到采样周期的 80% 就不算「一次周期采样」，宁可不给值。
MIN_SPAN_RATIO = 0.8
# 结算跨度上限：超过周期的 2 倍说明中间漏采，差值不再代表一次可靠的平均。
MAX_SPAN_RATIO = 2.0


def average_per_minute(count: int, span_seconds: int, sample_seconds: int) -> float | None:
    """把「一段跨度内的累计增量」换算成每分钟次数（保留一位小数）。

    跨度为非正、增量为负、或跨度短于 ``sample_seconds`` 的 80% 时返回 ``None``：
    样本太短时换算出来的数字不配叫「每分钟平均」，不能拿它冒充。
    80% 判据用整数比较 ``span * 5 < sample * 4``，避免浮点边界抖动。
    """
    if int(sample_seconds) <= 0 or int(span_seconds) <= 0 or int(count) < 0:
        return None
    if int(span_seconds) * 5 < int(sample_seconds) * 4:
        return None
    return round(int(count) * 60.0 / int(span_seconds), 1)


@dataclass(frozen=True, slots=True)
class AverageReading:
    """一次「每分钟平均敲击次数」结算的结果（只有数字与本地诊断原因）。"""

    available: bool
    value: float | None
    settled_at: int | None
    span_seconds: int
    count: int
    reason: str | None = None


class MinuteAverage:
    """按固定采样周期结算「每分钟平均敲击次数」。

    与 :class:`KeyboardActivityTracker` 的滑动窗口不同，这里要的是**每 N 秒一次**的
    平均值：

    - 周期没跑满（``now - 上次结算 < sample_seconds``）时**不重算也不推进基线**，
      直接返回上一次结算的结果与结算时刻；
    - 只有跨度 ≥ ``sample_seconds`` 才结算：``avg = 增量 * 60 / 实际跨度``，
      并把基线推进到本次结算时刻（下一周期重新累积）；
    - 计数回退（跨天重置/外部软件重启）时丢弃旧值、重建基线；
    - 跨度超过周期的 2 倍视为采样中断，同样重建基线并判不可用。

    因此「周期内重复 collect」不会把同一次增长重复计入，也不会每轮都刷新数值。
    """

    def __init__(self, sample_seconds: int = DEFAULT_SAMPLE_SECONDS) -> None:
        if isinstance(sample_seconds, bool) or not isinstance(sample_seconds, int):
            raise ValueError("sample_seconds 必须是整数")
        if sample_seconds < MIN_SAMPLE_SECONDS or sample_seconds > MAX_SAMPLE_SECONDS:
            raise ValueError(
                f"sample_seconds 必须在 {MIN_SAMPLE_SECONDS}–{MAX_SAMPLE_SECONDS} 之间"
            )
        self._sample = int(sample_seconds)
        # 基线：上一次结算（或首次采样）的时刻与当时的累计计数。
        self._baseline_at: int | None = None
        self._baseline_total: int | None = None
        # 上一次结算的结果：周期未满时原样复述，绝不重算。
        self._value: float | None = None
        self._settled_at: int | None = None
        self._span = 0
        self._count = 0

    # ------------------------------------------------------------------ 读取
    @property
    def sample_seconds(self) -> int:
        return self._sample

    @property
    def value(self) -> float | None:
        """上一次结算的平均值（还没有结算过时为 None）。"""
        return self._value

    @property
    def settled_at(self) -> int | None:
        """上一次结算的时刻（Unix 秒；还没有结算过时为 None）。"""
        return self._settled_at

    def reset(self) -> None:
        """丢弃全部基线与上一次结算结果。"""
        self._baseline_at = None
        self._baseline_total = None
        self._value = None
        self._settled_at = None
        self._span = 0
        self._count = 0

    # ------------------------------------------------------------------ 采样
    def settle(self, total: int | None, now: int) -> AverageReading:
        """记录一次累计计数；只有跑满一个采样周期才会结算出新的平均值。

        ``total=None``（来源不可用）只返回不可用，**不清空基线**：来源恢复后若本周期
        还没跨过中断上限，仍可以正常结算。
        """
        moment = int(now)
        if total is None:
            return self._unavailable("计数来源不可用")
        if isinstance(total, bool) or not isinstance(total, int):
            raise ValueError("累计计数必须是整数")
        if total < 0:
            raise ValueError("累计计数不能为负")

        if self._baseline_at is None or self._baseline_total is None:
            self._advance_baseline(moment, total)
            return self._unavailable("尚未跑满首个采样周期")

        if total < self._baseline_total:
            # 计数回退：跨天重置或外部软件重启。旧平均值不再代表当前速度，直接作废。
            self._rebase(moment, total)
            return self._unavailable("累计计数已重置，等待新基线")
        if moment < self._baseline_at:
            # 时钟回拨：不把它当成新样本，避免时间轴错乱。
            return self._unavailable("采样时刻回退")

        span = moment - self._baseline_at
        if span < self._sample:
            # 周期没跑满：返回上一次结算的结果（既不重算，也不推进基线）。
            if self._value is None or self._settled_at is None:
                return self._unavailable("采样周期未满")
            return AverageReading(
                available=True,
                value=self._value,
                settled_at=self._settled_at,
                span_seconds=self._span,
                count=self._count,
            )
        if span > self._sample * MAX_SPAN_RATIO:
            # 采样中断：中间漏采太久，累计差值不再代表一次可靠的平均。
            self._rebase(moment, total)
            return self._unavailable("采样中断，跨度超过采样周期的 2 倍")

        count = total - self._baseline_total
        value = average_per_minute(count, span, self._sample)
        if value is None:
            # 防御分支：正常流程下跨度 ≥ 采样周期，这里只是兜底。
            return self._unavailable("结算跨度不足采样周期的 80%")
        self._value = value
        self._settled_at = moment
        self._span = span
        self._count = count
        self._advance_baseline(moment, total)
        return AverageReading(
            available=True,
            value=value,
            settled_at=moment,
            span_seconds=span,
            count=count,
        )

    # ------------------------------------------------------------------ 内部
    def _advance_baseline(self, moment: int, total: int) -> None:
        self._baseline_at = moment
        self._baseline_total = total

    def _rebase(self, moment: int, total: int) -> None:
        """重建基线并作废上一次结算结果（不可用语义：不拿旧值冒充）。"""
        self._advance_baseline(moment, total)
        self._value = None
        self._settled_at = None
        self._span = 0
        self._count = 0

    def _unavailable(self, reason: str) -> AverageReading:
        return AverageReading(
            available=False,
            value=None,
            settled_at=None,
            span_seconds=0,
            count=0,
            reason=reason,
        )
