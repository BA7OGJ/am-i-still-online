"""键盘活动接入：只读外部软件的**当日累计敲击总次数**（docs/11 §2 方式 B）。

本项目**不安装键盘钩子**，也不读取任何按键名称、字符或序列。实测 KeyStats 有两种数据形态，
本模块都支持（按 ``source_path`` 自动识别）：

| 形态 | 数据源 | 只取的列/键 |
|---|---|---|
| JSON（demo 源码版本） | ``%LOCALAPPDATA%\\KeyStats\\daily_stats.json`` | ``keyPresses`` |
| SQLite（v1.0.2 安装包） | ``<安装目录>\\Data\\key-stats.db`` | ``total_count`` |

隐私处理：

- JSON：``json.loads(..., object_pairs_hook=...)`` 只让两个标量进入内存，
  ``keyPressCounts`` / ``appStats`` 在构造对象之前就被丢弃；
- SQLite：SQL 里只出现聚合列 ``total_count``，承载逐键计数的 ``counts`` BLOB
  永远不被 select；连接以 ``mode=ro`` 只读打开，不写、不 checkpoint。

输出（由 :class:`~presence_client_core.keyboard_counter.KeyboardActivityTracker` 计算）：

| 字段 | 类型 | 含义 |
|---|---|---|
| ``keyboard_active`` | boolean | 统计窗口内累计敲击是否达到阈值（默认 60 秒 ≥ 50 次） |
| ``keyboard_rate_kpm`` | float | 每分钟敲击速率（两位小数） |
| ``keyboard_avg_kpm`` | float | 每分钟平均敲击次数（按采样周期结算，一位小数） |

``keyboard_avg_kpm`` 的采样口径与另外两个不同：由
:class:`~presence_client_core.keyboard_counter.MinuteAverage` **每满一个采样周期
（默认 60 秒）才结算一次**，周期内重复采集返回上一次结算的结果（不是每轮重算，
也不会每个采集周期都推进窗口）。

读不到、格式不对、不是今天的数据 → 一律 ``unavailable``：既不猜测也不回填旧值
（``agent.md`` §6.3）。
"""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from presence_client_core.config import ClientConfig
from presence_client_core.keyboard_counter import (
    KeyboardActivity,
    KeyboardActivityTracker,
    MinuteAverage,
)
from presence_client_core.models import Collector, CollectResult

from .guard import collect_guard

# KeyStats 两种发行版的数据位置（都用只读方式）：
# - JSON 版（demo 源码 / 部分版本）：%LOCALAPPDATA%\KeyStats\daily_stats.json，字段 keyPresses；
# - SQLite 版（v1.0.2 安装包，实测）：<安装目录>\Data\key-stats.db，表 minute_buckets.total_count。
DEFAULT_SOURCE_PATH = r"%LOCALAPPDATA%\KeyStats\daily_stats.json"
DEFAULT_SQLITE_PATH = r"%LOCALAPPDATA%\KeyStats\key-stats.db"
SQLITE_SUFFIXES = frozenset({".db", ".sqlite", ".sqlite3"})
SQLITE_FILENAME = "key-stats.db"
# 只读上限：正常文件 < 100 KB；超过这个体积直接判为不可用，避免把异常文件读进内存。
MAX_FILE_BYTES = 4 * 1024 * 1024
# 同一次采集循环里两个采集器共用一次文件读取。
READ_CACHE_SECONDS = 2.0
# 解析时只保留这两个键，其余（含逐键计数、分应用统计）在解析阶段丢弃。
_KEPT_KEYS = frozenset({"date", "keyPresses"})
# 只取聚合列；`counts`（逐键次数的 BLOB）永远不出现在 SQL 里。
_SQLITE_TOTAL_SQL = (
    "SELECT COALESCE(SUM(total_count), 0) FROM minute_buckets WHERE bucket_start_utc >= ?"
)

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
    """KeyStats 数据文件的默认位置（不依赖配置）。

    优先返回 JSON 版路径；若它不存在而 SQLite 版存在，则返回 SQLite 路径。
    """
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        base = Path(local_appdata) / "KeyStats"
    else:
        base = Path.home() / "AppData" / "Local" / "KeyStats"
    json_path = base / "daily_stats.json"
    sqlite_path = base / SQLITE_FILENAME
    if not json_path.exists() and sqlite_path.exists():
        return sqlite_path
    return json_path


def _is_sqlite_path(path: Path) -> bool:
    """判断数据源是不是 SQLite（按扩展名，或指向包含 key-stats.db 的目录）。"""
    if path.is_dir():
        return (path / SQLITE_FILENAME).exists()
    return path.suffix.lower() in SQLITE_SUFFIXES


def _resolve_sqlite_file(path: Path) -> Path:
    """允许把 ``Data`` 目录直接配进 source_path。"""
    if path.is_dir():
        return path / SQLITE_FILENAME
    return path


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
        path = self._path
        if _is_sqlite_path(path):
            return read_sqlite_total(_resolve_sqlite_file(path), today=self._today())
        try:
            size = path.stat().st_size
        except OSError:
            return TotalReading(None, "未找到 KeyStats 数据文件")
        if size > MAX_FILE_BYTES:
            return TotalReading(None, "KeyStats 数据文件过大")
        try:
            raw = path.read_bytes()
        except OSError:
            # 外部软件可能正在替换文件（写 .tmp 再 Replace），下一次采集再试。
            return TotalReading(None, "KeyStats 数据文件暂时不可读")
        return parse_daily_total(raw, today=self._today())


def _sqlite_uri(path: Path) -> str:
    """只读 URI；只转义会破坏 URI 的字符，保留盘符与空格。"""
    raw = path.as_posix().replace("%", "%25").replace("?", "%3f").replace("#", "%23")
    return f"file:{raw}?mode=ro"


def read_sqlite_total(path: Path, *, today: date) -> TotalReading:
    """从 KeyStats 的 SQLite 数据里只取「今天累计敲击次数」。

    隐私：SQL 里**只有** ``minute_buckets.total_count``（聚合列），
    承载逐键计数的 ``counts`` BLOB 永远不会被 select，也就不会进入本进程内存。
    连接以 ``mode=ro`` 只读打开（WAL 模式读只读连接由 SQLite 支持），
    不会写入、不会 checkpoint、不会改变对方的数据文件。
    """
    midnight = int(datetime.combine(today, datetime.min.time()).timestamp())
    try:
        connection = sqlite3.connect(_sqlite_uri(path), uri=True, timeout=3.0)
    except sqlite3.Error:
        return TotalReading(None, "KeyStats 数据库无法打开")
    try:
        row = connection.execute(_SQLITE_TOTAL_SQL, (midnight,)).fetchone()
    except sqlite3.Error:
        # 表不存在 / 结构不符（版本差异）：明确不可用，不要瞎猜。
        return TotalReading(None, "KeyStats 数据库结构不符")
    finally:
        with contextlib.suppress(sqlite3.Error):
            connection.close()
    if not row:
        return TotalReading(None, "KeyStats 数据库没有当日数据")
    value = row[0]
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return TotalReading(None, "累计计数非法")
    return TotalReading(value)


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


class KeyboardAvgKpmCollector:
    """浮点数：每分钟平均敲击次数（每个采样周期结算一次，保留一位小数）。

    与滑动窗口的两个采集器不同，这里不共用 ``KeyboardActivityTracker``：
    平均值要的是「每 N 秒一段」的结算，周期没跑满时**复述上一次结算的结果**，
    而不是像滑动窗口那样每轮都重算。是否可用由 ``MinuteAverage`` 判定
    （周期未跑满、跨度不足、采样中断、计数回退一律不可用，不用 0 冒充）。
    """

    module = "keyboard"
    # 服务端 min_interval = 60：平均值每满一个采样周期才变一次。
    interval_seconds = 60
    key = "keyboard_avg_kpm"

    def __init__(
        self,
        average: MinuteAverage,
        source: KeyStatsTotalSource,
        *,
        clock: Clock | None = None,
    ) -> None:
        self._average = average
        self._source = source
        self._clock = clock or time.time
        # 最近一次结算时刻（Unix 秒）。只用于本地状态展示，不参与上报。
        self.settled_at: int | None = None

    def collect(self) -> CollectResult:
        return collect_guard(self.module, self._collect)

    def _collect(self) -> CollectResult:
        reading = self._source.read()
        if reading.total is None:
            return CollectResult.unavailable(reading.reason or "键盘计数来源不可用")
        settled = self._average.settle(reading.total, int(self._clock()))
        self.settled_at = settled.settled_at
        if not settled.available or settled.value is None:
            return CollectResult.unavailable(settled.reason or "平均敲击速度不可用")
        return CollectResult.ok(settled.value)


def build_keyboard_collectors(
    config: ClientConfig,
    *,
    source: KeyStatsTotalSource | None = None,
    tracker: KeyboardActivityTracker | None = None,
    average: MinuteAverage | None = None,
    clock: Clock | None = None,
) -> Sequence[Collector]:
    """按配置决定是否产出三个键盘采集器。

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
    resolved_average = average or MinuteAverage(
        sample_seconds=config.keyboard.sample_seconds
    )
    return (
        KeyboardActiveCollector(resolved_tracker, resolved_source, clock=clock),
        KeyboardRateCollector(resolved_tracker, resolved_source, clock=clock),
        KeyboardAvgKpmCollector(resolved_average, resolved_source, clock=clock),
    )
