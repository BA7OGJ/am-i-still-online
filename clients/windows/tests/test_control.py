"""本地控制通道（托盘 → 采集主循环）的单元测试；不联网、不弹托盘。"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from presence_win import control


def _cfg(tmp_path: Path) -> Path:
    config = tmp_path / "config.yaml"
    config.write_text("server: {}\n", encoding="utf-8")
    return config


def test_send_and_drain_roundtrip(tmp_path) -> None:
    config = _cfg(tmp_path)
    assert control.send("pause", config) is True
    assert control.send("flush", config) is True
    assert control.drain(config) == ["pause", "flush"]
    # 取过就清空，不会重复执行
    assert control.drain(config) == []


def test_drain_without_file_returns_empty(tmp_path) -> None:
    assert control.drain(_cfg(tmp_path)) == []


def test_send_rejects_unknown_command(tmp_path) -> None:
    config = _cfg(tmp_path)
    assert control.send("rm -rf /", config) is False
    assert control.drain(config) == []


def test_stale_commands_are_dropped(tmp_path) -> None:
    config = _cfg(tmp_path)
    path = control.control_path(config)
    old = int(time.time()) - 1000
    path.write_text(json.dumps({"cmd": "pause", "ts": old}) + "\n", encoding="utf-8")
    assert control.drain(config) == []
    # 但仍在时间窗内的要执行
    fresh = int(time.time()) - 10
    path.write_text(json.dumps({"cmd": "quit", "ts": fresh}) + "\n", encoding="utf-8")
    assert control.drain(config) == ["quit"]


def test_garbage_lines_are_skipped(tmp_path) -> None:
    config = _cfg(tmp_path)
    path = control.control_path(config)
    now = int(time.time())
    path.write_text(
        "not json\n"
        + json.dumps({"cmd": "hack", "ts": now})
        + "\n"
        + json.dumps({"cmd": "flush", "ts": now})
        + "\n[1,2,3]\n",
        encoding="utf-8",
    )
    assert control.drain(config) == ["flush"]


def test_control_file_lives_next_to_config(tmp_path) -> None:
    config = _cfg(tmp_path)
    path = control.control_path(config)
    assert path.parent == config.parent
    assert path.name == control.CONTROL_FILENAME


def test_control_path_falls_back_when_dir_unwritable(tmp_path, monkeypatch) -> None:
    blocker = tmp_path / "blocked"
    blocker.write_text("not a dir", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APPDATA", str(blocker))
    path = control.control_path(blocker / "config.yaml")
    assert path.parent == Path.cwd()


@pytest.mark.parametrize("command", control.COMMANDS)
def test_all_documented_commands_are_accepted(tmp_path, command: str) -> None:
    config = _cfg(tmp_path)
    assert control.send(command, config) is True
    assert control.drain(config) == [command]
