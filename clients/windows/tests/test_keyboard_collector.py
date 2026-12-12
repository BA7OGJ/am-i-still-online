"""键盘活动采集（KeyStats 累计计数）测试：解析、来源、阈值与隐私边界。"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import fields, replace
from datetime import date, datetime, time
from pathlib import Path

from presence_client_core.config import ClientConfig, QueueConfig
from presence_client_core.keyboard_counter import KeyboardActivityTracker, MinuteAverage

from presence_win.collectors.keyboard import (
    KeyboardActiveCollector,
    KeyboardAvgKpmCollector,
    KeyboardRateCollector,
    KeyStatsTotalSource,
    build_keyboard_collectors,
    default_source_path,
    parse_daily_total,
    read_sqlite_total,
)

TODAY = date(2026, 12, 12)


class _Clock:
    """可手动推进的时钟（秒）。"""

    def __init__(self, value: float = 0.0) -> None:
        self.value = value

    def __call__(self) -> float:
        return self.value


def _payload(total: int, *, day: str = "2026-12-12", extra: dict | None = None) -> bytes:
    """构造一份「像 KeyStats 写的」数据文件（含逐键与分应用数据，用来验证丢弃）。"""
    data: dict = {
        "date": f"{day}T00:00:00",
        "keyPresses": total,
        "keyPressCounts": {"P": 3, "Password-Should-Never-Leak": 2},
        "appStats": {"Code.exe": {"appName": "Code.exe", "keyPresses": 5}},
    }
    data.update(extra or {})
    return json.dumps(data).encode("utf-8")


def _config(**keyboard: object) -> ClientConfig:
    raw = {
        "server": {"base_url": "https://status.example.com/api/v1", "device_id": "dev_win01"},
        "modules": {"keyboard": True},
        "queue": {"path": "./queue.db"},
        "keyboard": {"enabled": True, "source": "keystats", **keyboard},
    }
    return ClientConfig.from_mapping(raw)


# ------------------------------------------------------------------ 文件解析
def test_parse_reads_only_the_daily_total() -> None:
    reading = parse_daily_total(_payload(321), today=TODAY)
    assert reading.available is True
    assert reading.total == 321
    assert reading.reason is None


def test_parse_ignores_nested_key_counts() -> None:
    """只有嵌套（分应用）里的 keyPresses 时不能凑出一个总数。"""
    raw = json.dumps(
        {
            "date": "2026-12-12T00:00:00",
            "appStats": {"Code.exe": {"keyPresses": 999}},
        }
    ).encode()
    reading = parse_daily_total(raw, today=TODAY)
    assert reading.available is False
    assert reading.total is None


def test_parse_rejects_yesterday() -> None:
    reading = parse_daily_total(_payload(10, day="2026-12-11"), today=TODAY)
    assert reading.available is False
    assert "今天" in (reading.reason or "")


def test_parse_rejects_broken_json() -> None:
    assert parse_daily_total(b"{not json", today=TODAY).available is False
    assert parse_daily_total(b"\xff\xfe", today=TODAY).reason == "数据文件不是 UTF-8"


def test_parse_rejects_non_object_or_bad_fields() -> None:
    assert parse_daily_total(b"[]", today=TODAY).available is False
    no_total = json.dumps({"date": "2026-12-12"}).encode()
    assert parse_daily_total(no_total, today=TODAY).available is False
    assert (
        parse_daily_total(
            json.dumps({"date": "2026-13-99", "keyPresses": 1}).encode(), today=TODAY
        ).available
        is False
    )
    assert (
        parse_daily_total(
            json.dumps({"date": "2026-12-12T00:00:00", "keyPresses": -1}).encode(), today=TODAY
        ).available
        is False
    )
    assert (
        parse_daily_total(
            json.dumps({"date": "2026-12-12T00:00:00", "keyPresses": True}).encode(), today=TODAY
        ).available
        is False
    )


def test_parse_result_carries_no_key_names() -> None:
    """隐私断言：解析结果里不可能出现逐键/分应用的任何字符串。"""
    reading = parse_daily_total(_payload(52), today=TODAY)
    assert "Password-Should-Never-Leak" not in repr(reading)
    assert "Code.exe" not in repr(reading)
    assert [field.name for field in fields(reading)] == ["total", "reason"]


# ------------------------------------------------------- SQLite 版（v1.0.2 安装包）
def _make_sqlite(path: Path, *, buckets: list[tuple[int, int]], marker: str = "SECRET-KEY") -> Path:
    """造一个与 KeyStats v1.0.2 同结构的库：counts 里放可识别的假「逐键数据」。"""
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "CREATE TABLE minute_buckets ("
            " bucket_start_utc INTEGER PRIMARY KEY CHECK(bucket_start_utc % 60 = 0),"
            " keymap_version INTEGER NOT NULL,"
            " counts BLOB NOT NULL,"
            " total_count INTEGER NOT NULL CHECK(total_count >= 0),"
            " updated_at_utc INTEGER NOT NULL)"
        )
        for bucket, total in buckets:
            connection.execute(
                "INSERT INTO minute_buckets VALUES (?, 1, ?, ?, ?)",
                (bucket, marker.encode(), total, bucket + 30),
            )
        connection.commit()
    finally:
        connection.close()
    return path


def _insert_sqlite_bucket(path: Path, bucket: int, total: int) -> None:
    """往已有库里追加一个分钟桶（模拟 KeyStats 持续累计）。"""
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "INSERT INTO minute_buckets VALUES (?, 1, ?, ?, ?)",
            (bucket, b"SECRET-KEY", total, bucket + 30),
        )
        connection.commit()
    finally:
        connection.close()


def _midnight_epoch(*, days_ago: int = 0) -> int:
    base = datetime.combine(TODAY, time.min).timestamp()
    return int(base) - days_ago * 86400


def test_sqlite_reads_today_total_only(tmp_path: Path) -> None:
    path = _make_sqlite(
        tmp_path / "key-stats.db",
        buckets=[(_midnight_epoch(), 40), (_midnight_epoch() + 60, 12)],
    )
    reading = read_sqlite_total(path, today=TODAY)
    assert reading.available is True
    assert reading.total == 52


def test_sqlite_excludes_previous_days(tmp_path: Path) -> None:
    path = _make_sqlite(
        tmp_path / "key-stats.db",
        buckets=[(_midnight_epoch(days_ago=1), 900), (_midnight_epoch(), 7)],
    )
    assert read_sqlite_total(path, today=TODAY).total == 7


def test_sqlite_result_carries_no_key_data(tmp_path: Path) -> None:
    """隐私断言：SQL 只 select 聚合列，逐键 BLOB 不可能出现在结果里。"""
    path = _make_sqlite(
        tmp_path / "key-stats.db",
        buckets=[(_midnight_epoch(), 5)],
        marker="PASSWORD-SHOULD-NEVER-LEAK",
    )
    reading = read_sqlite_total(path, today=TODAY)
    assert reading.total == 5
    assert "PASSWORD-SHOULD-NEVER-LEAK" not in repr(reading)
    assert [field.name for field in fields(reading)] == ["total", "reason"]


def test_sqlite_wrong_schema_is_unavailable(tmp_path: Path) -> None:
    path = tmp_path / "other.db"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE something_else (x INTEGER)")
    connection.commit()
    connection.close()
    reading = read_sqlite_total(path, today=TODAY)
    assert reading.available is False
    assert "结构" in (reading.reason or "")


def test_sqlite_unreadable_file_is_unavailable(tmp_path: Path) -> None:
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"not a sqlite file")
    reading = read_sqlite_total(broken, today=TODAY)
    assert reading.available is False


def test_source_auto_detects_sqlite_by_suffix(tmp_path: Path) -> None:
    path = _make_sqlite(tmp_path / "key-stats.db", buckets=[(_midnight_epoch(), 33)])
    source = KeyStatsTotalSource(path, clock=_Clock(), today=lambda: TODAY)
    assert source.read().total == 33


def test_source_accepts_data_directory(tmp_path: Path) -> None:
    """把 KeyStats 的 Data 目录配进 source_path 也能工作。"""
    _make_sqlite(tmp_path / "key-stats.db", buckets=[(_midnight_epoch(), 21)])
    source = KeyStatsTotalSource(tmp_path, clock=_Clock(), today=lambda: TODAY)
    assert source.read().total == 21


def test_source_handles_path_with_spaces(tmp_path: Path) -> None:
    folder = tmp_path / "KeyStats v1.0.2"
    folder.mkdir()
    _make_sqlite(folder / "key-stats.db", buckets=[(_midnight_epoch(), 9)])
    source = KeyStatsTotalSource(folder / "key-stats.db", clock=_Clock(), today=lambda: TODAY)
    assert source.read().total == 9


# ------------------------------------------------------------- 数据来源（只读）
def test_source_reports_missing_file(tmp_path: Path) -> None:
    source = KeyStatsTotalSource(tmp_path / "nope.json", clock=_Clock())
    reading = source.read()
    assert reading.available is False
    assert "未找到" in (reading.reason or "")


def test_source_reads_total_and_caches_within_window(tmp_path: Path) -> None:
    clock = _Clock(100.0)
    path = tmp_path / "daily_stats.json"
    path.write_bytes(_payload(10))
    source = KeyStatsTotalSource(path, clock=clock, today=lambda: TODAY, cache_seconds=2.0)

    assert source.read().total == 10
    # 缓存窗口内改写文件不应被读到（同一轮采集只读一次盘）。
    path.write_bytes(_payload(20))
    assert source.read().total == 10
    clock.value = 200.0
    assert source.read().total == 20


def test_source_rejects_oversized_file(tmp_path: Path) -> None:
    path = tmp_path / "big.json"
    path.write_bytes(b"x" * (4 * 1024 * 1024 + 1))
    reading = KeyStatsTotalSource(path, clock=_Clock()).read()
    assert reading.available is False
    assert "过大" in (reading.reason or "")


def test_default_source_path_prefers_local_appdata(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert default_source_path() == tmp_path / "KeyStats" / "daily_stats.json"


# --------------------------------------------------------------------- 采集器
def test_collectors_report_active_flag_and_rate(tmp_path: Path) -> None:
    clock = _Clock()
    path = tmp_path / "daily_stats.json"
    source = KeyStatsTotalSource(path, clock=clock, today=lambda: TODAY, cache_seconds=0)
    tracker = KeyboardActivityTracker(window_seconds=60, threshold_per_minute=50)
    active = KeyboardActiveCollector(tracker, source, clock=clock)
    rate = KeyboardRateCollector(tracker, source, clock=clock)

    results = []
    for index, total in enumerate([0, 13, 26, 39, 52]):
        clock.value = float(index * 15)
        path.write_bytes(_payload(total))
        results.append((active.collect(), rate.collect()))

    last_active, last_rate = results[-1]
    assert last_active.quality == "ok"
    assert last_active.value is True
    assert last_rate.quality == "ok"
    assert last_rate.value == 52.0
    # 前几轮窗口未跑满 → 明确不可用，而不是 0。
    assert results[0][0].quality == "unavailable"
    assert results[0][0].value is None


def test_collectors_report_inactive_below_threshold(tmp_path: Path) -> None:
    clock = _Clock()
    path = tmp_path / "daily_stats.json"
    source = KeyStatsTotalSource(path, clock=clock, today=lambda: TODAY, cache_seconds=0)
    tracker = KeyboardActivityTracker(window_seconds=60, threshold_per_minute=50)
    active = KeyboardActiveCollector(tracker, source, clock=clock)

    for index, total in enumerate([0, 12, 24, 36, 48]):
        clock.value = float(index * 15)
        path.write_bytes(_payload(total))
        result = active.collect()

    assert result.quality == "ok"
    assert result.value is False


def test_collectors_report_unavailable_for_stale_file(tmp_path: Path) -> None:
    clock = _Clock(1_000.0)
    path = tmp_path / "daily_stats.json"
    path.write_bytes(_payload(500, day="2026-12-11"))
    source = KeyStatsTotalSource(path, clock=clock, today=lambda: TODAY)
    tracker = KeyboardActivityTracker(window_seconds=60)
    result = KeyboardActiveCollector(tracker, source, clock=clock).collect()
    assert result.quality == "unavailable"
    assert result.value is None


# ------------------------------------------------- 每分钟平均值（采样周期结算）
def test_avg_collector_unavailable_when_file_missing(tmp_path: Path) -> None:
    clock = _Clock(1_000.0)
    source = KeyStatsTotalSource(tmp_path / "nope.json", clock=clock)
    collector = KeyboardAvgKpmCollector(
        MinuteAverage(sample_seconds=60), source, clock=clock
    )
    result = collector.collect()
    assert result.quality == "unavailable"
    assert result.value is None
    assert collector.settled_at is None


def test_avg_collector_produces_value_from_sqlite_source(tmp_path: Path) -> None:
    """SQLite 版（v1.0.2）来源下也能结算出平均值。"""
    clock = _Clock(0.0)
    path = _make_sqlite(tmp_path / "key-stats.db", buckets=[(_midnight_epoch(), 0)])
    source = KeyStatsTotalSource(path, clock=clock, today=lambda: TODAY, cache_seconds=0)
    collector = KeyboardAvgKpmCollector(
        MinuteAverage(sample_seconds=60), source, clock=clock
    )

    assert collector.collect().quality == "unavailable"  # 只建立了基线

    _insert_sqlite_bucket(path, _midnight_epoch() + 60, 24)
    clock.value = 60.0
    result = collector.collect()
    assert result.quality == "ok"
    assert result.value == 24.0
    assert collector.settled_at == 60


def test_avg_collector_settles_once_per_sample_period(tmp_path: Path) -> None:
    """每满一个采样周期才刷新一次：周期内复述上一次结算结果，结算时刻同步推进。"""
    clock = _Clock()
    path = tmp_path / "daily_stats.json"
    source = KeyStatsTotalSource(path, clock=clock, today=lambda: TODAY, cache_seconds=0)
    collector = KeyboardAvgKpmCollector(
        MinuteAverage(sample_seconds=60), source, clock=clock
    )

    results = []
    for index, total in enumerate([0, 13, 26, 39, 52]):
        clock.value = float(index * 15)
        path.write_bytes(_payload(total))
        results.append(collector.collect())

    # 15/30/45 秒时周期未满 → 一律不可用（不是 0）。
    assert [result.quality for result in results[:4]] == ["unavailable"] * 4
    assert results[-1].quality == "ok"
    assert results[-1].value == 52.0
    assert collector.settled_at == 60

    # 周期内（75 秒）：返回上一次结算的结果，结算时刻不动。
    clock.value = 75.0
    path.write_bytes(_payload(70))
    assert collector.collect().value == 52.0
    assert collector.settled_at == 60

    # 再满一个周期（120 秒）：只统计上次结算之后的增量 18 次。
    clock.value = 120.0
    assert collector.collect().value == 18.0
    assert collector.settled_at == 120


def test_client_status_includes_avg_kpm_and_settled_at(
    tmp_path: Path, client_factory
) -> None:
    """status() 的 keyboard 子字典带 avg_kpm / avg_settled_at。"""
    clock = _Clock()
    path = tmp_path / "daily_stats.json"
    source = KeyStatsTotalSource(path, clock=clock, today=lambda: TODAY, cache_seconds=0)
    config = replace(
        _config(sample_seconds=60),
        queue=QueueConfig(path=str(tmp_path / "queue.db")),
    )
    collectors = build_keyboard_collectors(config, source=source, clock=clock)
    client, _transport = client_factory(list(collectors), config=config)

    # 有键盘来源、但还没结算过：两个键都在，值为 null。
    assert client.status()["keyboard"] == {"avg_kpm": None, "avg_settled_at": None}

    for index, total in enumerate([0, 13, 26, 39, 52]):
        clock.value = float(index * 15)
        path.write_bytes(_payload(total))
        client.collect_fields(now=int(clock.value))

    status = client.status()["keyboard"]
    assert status["avg_kpm"] == 52.0
    assert status["avg_settled_at"] == 60


# ------------------------------------------------------------------ 工厂函数
def test_build_requires_both_switches() -> None:
    assert build_keyboard_collectors(_config()) != ()
    module_off = ClientConfig.from_mapping(
        {
            "server": {"base_url": "https://x.example/api/v1", "device_id": "dev_win01"},
            "modules": {"keyboard": False},
            "queue": {"path": "./queue.db"},
            "keyboard": {"enabled": True, "source": "keystats"},
        }
    )
    assert build_keyboard_collectors(module_off) == ()


def test_build_skips_file_source_for_http_only() -> None:
    assert build_keyboard_collectors(_config(source="http")) == ()


def test_build_uses_config_thresholds() -> None:
    config = _config(active_window_seconds=120, active_threshold_per_minute=80)
    built = build_keyboard_collectors(config)
    assert [collector.key for collector in built] == [
        "keyboard_active",
        "keyboard_rate_kpm",
        "keyboard_avg_kpm",
    ]
    tracker = built[0]._tracker  # noqa: SLF001 - 测试内部一致性
    assert tracker.window_seconds == 120
    assert tracker.threshold_per_minute == 80
    # 平均值的采样周期来自 keyboard.sample_seconds（不配就是 60）。
    assert built[2]._average.sample_seconds == 60  # noqa: SLF001


def test_build_includes_avg_collector_with_one_minute_interval() -> None:
    built = build_keyboard_collectors(_config(sample_seconds=120))
    assert [collector.module for collector in built] == ["keyboard"] * 3
    # 平均值每满一个采样周期才变一次：采集间隔固定 60 秒（与服务端 min_interval 一致）。
    assert [collector.interval_seconds for collector in built] == [15, 15, 60]
    average = built[2]
    assert isinstance(average, KeyboardAvgKpmCollector)
    assert average._average.sample_seconds == 120  # noqa: SLF001
