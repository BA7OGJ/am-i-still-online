"""uptime 采集测试：读假 `/proc/uptime`，失败必须如实降级。"""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import make_proc_uptime

from presence_linux.collectors.uptime import UptimeCollector


def test_reads_first_field_as_int(tmp_path: Path) -> None:
    proc = make_proc_uptime(tmp_path / "proc")
    result = UptimeCollector(proc_uptime=proc / "uptime").collect()
    assert result.quality == "ok"
    assert result.value == 12345


def test_truncates_fraction(tmp_path: Path) -> None:
    proc = make_proc_uptime(tmp_path / "proc", content="0.99 1.00\n")
    assert UptimeCollector(proc_uptime=proc / "uptime").collect().value == 0


def test_missing_file_is_unavailable(tmp_path: Path) -> None:
    proc = make_proc_uptime(tmp_path / "proc", content=None)
    result = UptimeCollector(proc_uptime=proc / "uptime").collect()
    assert result.quality == "unavailable"
    assert result.value is None
    assert "不存在" in (result.reason or "")


def test_empty_file_is_error(tmp_path: Path) -> None:
    proc = make_proc_uptime(tmp_path / "proc", content="   \n")
    result = UptimeCollector(proc_uptime=proc / "uptime").collect()
    assert result.quality == "error"
    assert result.value is None


def test_garbage_is_error(tmp_path: Path) -> None:
    proc = make_proc_uptime(tmp_path / "proc", content="abc def\n")
    result = UptimeCollector(proc_uptime=proc / "uptime").collect()
    assert result.quality == "error"
    assert result.value is None


def test_negative_is_error(tmp_path: Path) -> None:
    proc = make_proc_uptime(tmp_path / "proc", content="-5 10\n")
    result = UptimeCollector(proc_uptime=proc / "uptime").collect()
    assert result.quality == "error"
    assert result.value is None


def test_permission_denied_is_not_ok(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    proc = make_proc_uptime(tmp_path / "proc")
    collector = UptimeCollector(proc_uptime=proc / "uptime")

    def _deny(*args: object, **kwargs: object) -> str:
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "read_text", _deny)
    result = collector.collect()
    assert result.quality == "permission_denied"
    assert result.value is None


def test_never_reuses_previous_value(tmp_path: Path) -> None:
    """失败时 value 必须为 None（不能拿上一次的新鲜值冒充）。"""
    proc = make_proc_uptime(tmp_path / "proc")
    path = proc / "uptime"
    collector = UptimeCollector(proc_uptime=path)
    assert collector.collect().value == 12345

    path.write_text("garbage\n", encoding="utf-8")
    second = collector.collect()
    assert second.quality == "error"
    assert second.value is None
