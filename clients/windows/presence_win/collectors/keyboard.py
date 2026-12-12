"""键盘活动接入：只读外部软件的**当日累计敲击总次数**（docs/11 §2 方式 B）。

数据来源：KeyStats 的 ``daily_stats.json``（``%LOCALAPPDATA%\\KeyStats\\``）。
本项目**不安装键盘钩子**，也不读取任何按键名称、字符或序列，只取两个标量：

- ``date``：用来确认这份数据是**今天**的（不是今天 → 判定为不可用）；
- ``keyPresses``：当日累计敲击总次数（单调递增，跨天重置）。

隐私处理：KeyStats 的数据文件里还有 ``keyPressCounts``（逐键次数）与 ``appStats``
（分应用统计）。本模块在 ``json`` 解析阶段就用 ``object_pairs_hook`` 把它们**丢弃**，
只让 ``date`` / ``keyPresses`` 进入内存，因此逐键信息既不落内存也不进日志。

输出（由 :class:`~presence_client_core.keyboard_counter.KeyboardActivityTracker` 计算）：

| 字段 | 类型 | 含义 |
|---|---|---|
| ``keyboard_active`` | boolean | 统计窗口内累计敲击是否达到阈值（默认 60 秒 ≥ 50 次） |
| ``keyboard_rate_kpm`` | float | 每分钟敲击速率（两位小数） |

读不到、格式不对、不是今天的数据 → 一律 ``unavailable``：既不猜测也不回填旧值
（``agent.md`` §6.3）。
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from presence_client_core.config import ClientConfig
from presence_client_core.keyboard_counter import KeyboardActivity, KeyboardActivityTracker
from presence_client_core.models import Collector, CollectResult

from .guard import collect_guard

# KeyStats 默认数据文件（Windows：%LOCALAPPDATA%\KeyStats\daily_stats.json）。
DEFAULT_SOURCE_PATH = r"%LOCALAPPDATA%\KeyStats\daily_stats.json"
# 只读上限：正常文件 < 100 KB；超过这个体积直接判为不可用，避免把异常文件读进内存。
MAX_FILE_BYTES = 4 * 1024 * 1024
# 同一次采集循环里两个采集器共用一次文件读取。
READ_CACHE_SECONDS = 2.0
# 解析时只保留这两个键，其余（含逐键计数、分应用统计）在解析阶段丢弃。
_KEPT_KEYS = frozenset({"date", "keyPresses"})

Clock = Callable[[], float]


@dataclass(frozen=True, slots=True)
class TotalReading:
    """一次累计计数读取的结果：``total=None`` 表示不可用，``reason`` 只留本地。"""

    total: int | None
    reason: str | None = None

    @property
    def available(self) -> bool:
        return self.total is not None


def default_source_path() -> Path:
    """KeyStats 数据文件的默认位置（不依赖配置）。"""
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        return Path(local_appdata) / "KeyStats" / "daily_stats.json"
    return Path.home() / "AppData" / "Local" / "KeyStats" / "daily_stats.json"


def _keep_only_total(pairs: Iterable[tuple[str, Any]]) -> dict[str, Any]:
    """``object_pairs_hook``：只保留 ``date`` 与 ``keyPresses``。

    这个钩子对**每一层**对象都会生效，所以 ``keyPressCounts`` / ``appStats``
    里的内容在此之前就被丢掉了（不会被构造成可访问的字典）。
    """
    kept: dict[str, Any] = {}
    for key, value in pairs:
        if key in _KEPT_KEYS:
            kept[key] = value
    return kept


def parse_daily_total(raw: bytes, *, today: date) -> TotalReading:
    """解析 KeyStats 数据文件，只返回当日累计敲击次数。

    任何非法情况都返回不可用（带本地可见的中文原因），**不抛异常**：
    采集器不能因为外部软件的格式变化而拖垮整轮上报。
    """
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return TotalReading(None, "数据文件不是 UTF-8")
    try:
        payload = json.loads(text, object_pairs_hook=_keep_only_total)
    except ValueError:
        return TotalReading(None, "数据文件不是合法 JSON")
    if not isinstance(payload, dict):
        return TotalReading(None, "数据文件结构不是对象")

    raw_date = payload.get("date")
    if not isinstance(raw_date, str) or len(raw_date) < 10:
        return TotalReading(None, "数据文件缺少日期")
    try:
        observed = date.fromisoformat(raw_date[:10])
    except ValueError:
        return TotalReading(None, "数据文件日期非法")
    if observed != today:
        # 昨天的计数不能当成今天的：否则「今天一次没敲」会被历史值掩盖。
        return TotalReading(None, "数据不是今天的")

    value = payload.get("keyPresses")
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return TotalReading(None, "累计计数非法")
    return TotalReading(value)


class KeyStatsTotalSource:
    """只读 KeyStats 数据文件，带一个短缓存（同一轮采集只读一次盘）。"""

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        clock: Clock | None = None,
        today: Callable[[], date] | None = None,
        cache_seconds: float = READ_CACHE_SECONDS,
    ) -> None:
        self._path = Path(path) if path else default_source_path()
        self._clock = clock or time.time
        self._today = today or date.today
        self._cache_seconds = max(0.0, float(cache_seconds))
        self._cached: TotalReading | None = None
        self._cached_at = 0.0

    @property
    def path(self) -> Path:
        return self._path

    def read(self) -> TotalReading:
        now = float(self._clock())
        if self._cached is not None and now - self._cached_at < self._cache_seconds:
            return self._cached
        reading = self._read_uncached()
        self._cached = reading
        self._cached_at = now
        return reading

    # ------------------------------------------------------------------ 内部
    def _read_uncached(self) -> TotalReading:
        try:
            size = self._path.stat().st_size
        except OSError:
            return TotalReading(None, "未找到 KeyStats 数据文件")
        if size > MAX_FILE_BYTES:
            return TotalReading(None, "KeyStats 数据文件过大")
        try:
            raw = self._path.read_bytes()
        except OSError:
            # 外部软件可能正在替换文件（写 .tmp 再 Replace），下一次采集再试。
            return TotalReading(None, "KeyStats 数据文件暂时不可读")
        return parse_daily_total(raw, today=self._today())


class _KeyboardActivityCollector:
    """两个字段共用同一份采样与判定，避免把同一次增长重复计入。"""

    module = "keyboard"
    interval_seconds = 15
    key = ""

    def __init__(
        self,
        tracker: KeyboardActivityTracker,
        source: KeyStatsTotalSource,
        *,
        clock: Clock | None = None,
    ) -> None:
        self._tracker = tracker
        self._source = source
        self._clock = clock or time.time

    def collect(self) -> CollectResult:
        return collect_guard(self.module, self._collect)

    def _collect(self) -> CollectResult:
        reading = self._source.read()
        activity = self._tracker.observe(reading.total, int(self._clock()))
        if not activity.available:
            return CollectResult.unavailable(activity.reason or "键盘活动不可用")
        return CollectResult.ok(self._render(activity))

    def _render(self, activity: KeyboardActivity) -> Any:  # noqa: ANN401 - 由子类收窄
        raise NotImplementedError


class KeyboardActiveCollector(_KeyboardActivityCollector):
    """布尔值：窗口内累计敲击是否达到阈值（默认 60 秒内 ≥ 50 次）。"""

    key = "keyboard_active"

    def _render(self, activity: KeyboardActivity) -> bool:
        return activity.active


class KeyboardRateCollector(_KeyboardActivityCollector):
    """浮点数：换算到每分钟的敲击速率。"""

    key = "keyboard_rate_kpm"

    def _render(self, activity: KeyboardActivity) -> float:
        return activity.rate_per_minute


def build_keyboard_collectors(
    config: ClientConfig,
    *,
    source: KeyStatsTotalSource | None = None,
    tracker: KeyboardActivityTracker | None = None,
    clock: Clock | None = None,
) -> Sequence[Collector]:
    """按配置决定是否产出两个键盘采集器。

    与本地 HTTP 接收端一致，**双开关**同时为真才生效：
    ``modules.keyboard`` 与 ``keyboard.enabled``；另外 ``keyboard.source``
    必须是 ``keystats`` 或 ``both``（``http`` 走旧的接收端，不读文件）。
    """
    if not config.keyboard.enabled or not config.modules.get("keyboard", False):
        return ()
    if not config.keyboard.uses_counter_file:
        return ()
    resolved_source = source or KeyStatsTotalSource(config.keyboard.source_path)
    resolved_tracker = tracker or KeyboardActivityTracker(
        window_seconds=config.keyboard.active_window_seconds,
        threshold_per_minute=config.keyboard.active_threshold_per_minute,
    )
    return (
        KeyboardActiveCollector(resolved_tracker, resolved_source, clock=clock),
        KeyboardRateCollector(resolved_tracker, resolved_source, clock=clock),
    )
