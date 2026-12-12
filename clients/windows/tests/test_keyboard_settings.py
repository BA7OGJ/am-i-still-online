"""键盘接入配置纯逻辑测试（不创建真实窗口，无头环境可跑）。"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import pytest
import yaml

from presence_win.keyboard_settings import (
    KeyboardSettingsDraft,
    KeyboardSettingsError,
    default_source_path,
    load_draft,
    save_draft,
    validate_draft,
)

FULL_CONFIG = r"""# 既有配置：保存键盘设置时，这些段必须原样保留。
server:
  base_url: https://presence.example.com/api/v1
  device_id: dev_test
  token_file: null
  verify_tls: true
  timeout_seconds: 8

collect_interval_seconds: 10
heartbeat_seconds: 30
log_level: info

modules:
  cpu: true
  keyboard: false

queue:
  path: queue.db
  max_items: 100
  max_backfill: 50

app_map:
  Code.exe:
    display: VS Code
    category: work

hidden_apps:
  - ShellExperienceHost.exe

keyboard:
  enabled: false
  source: http
  source_path: '%LOCALAPPDATA%\KeyStats\daily_stats.json'
  active_threshold_per_minute: 50
  active_window_seconds: 60
"""


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def _load(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _valid_draft(**overrides: Any) -> KeyboardSettingsDraft:
    values: dict[str, Any] = {
        "enabled": False,
        "source": "http",
        "source_path": default_source_path(),
        "active_threshold_per_minute": 50,
        "active_window_seconds": 60,
    }
    values.update(overrides)
    return KeyboardSettingsDraft(**values)


def test_default_draft_values() -> None:
    draft = KeyboardSettingsDraft()
    assert draft.enabled is False
    assert draft.source == "http"
    assert draft.source_path == default_source_path()
    assert draft.source_path.endswith("KeyStats\\daily_stats.json")
    assert draft.active_threshold_per_minute == 50
    assert draft.active_window_seconds == 60


def test_load_missing_file_returns_defaults(tmp_path: Path) -> None:
    draft = load_draft(tmp_path / "not-exists.yaml")
    assert draft == KeyboardSettingsDraft()


def test_load_existing_keyboard_config(tmp_path: Path) -> None:
    path = _write(
        tmp_path / "config.yaml",
        FULL_CONFIG.replace("enabled: false", "enabled: true", 1)
        .replace("keyboard: false", "keyboard: true", 1)
        .replace("source: http", "source: keystats", 1)
        .replace(
            "active_threshold_per_minute: 50", "active_threshold_per_minute: 800", 1
        )
        .replace("active_window_seconds: 60", "active_window_seconds: 120", 1),
    )
    draft = load_draft(path)
    assert draft.enabled is True
    assert draft.source == "keystats"
    assert draft.source_path == r"%LOCALAPPDATA%\KeyStats\daily_stats.json"
    assert draft.active_threshold_per_minute == 800
    assert draft.active_window_seconds == 120


@pytest.mark.parametrize(
    ("keyboard_enabled", "module_enabled"),
    [(True, False), (False, True), (True, True), (False, False)],
)
def test_load_requires_both_switches(
    tmp_path: Path, keyboard_enabled: bool, module_enabled: bool
) -> None:
    text = (
        f"keyboard:\n  enabled: {str(keyboard_enabled).lower()}\n"
        f"modules:\n  keyboard: {str(module_enabled).lower()}\n"
    )
    draft = load_draft(_write(tmp_path / "config.yaml", text))
    assert draft.enabled is (keyboard_enabled and module_enabled)


def test_load_broken_yaml_raises_chinese_error(tmp_path: Path) -> None:
    path = _write(tmp_path / "config.yaml", "keyboard: [未闭合\n")
    with pytest.raises(KeyboardSettingsError) as excinfo:
        load_draft(path)
    assert "YAML" in str(excinfo.value)


def test_validate_rejects_unknown_source() -> None:
    with pytest.raises(KeyboardSettingsError) as excinfo:
        validate_draft(_valid_draft(source="usb"))
    assert "keyboard.source" in str(excinfo.value)


@pytest.mark.parametrize("threshold", [0, 100001])
def test_validate_rejects_threshold_out_of_range(threshold: int) -> None:
    with pytest.raises(KeyboardSettingsError) as excinfo:
        validate_draft(_valid_draft(active_threshold_per_minute=threshold))
    assert "keyboard.active_threshold_per_minute" in str(excinfo.value)


@pytest.mark.parametrize("window", [59, 3601])
def test_validate_rejects_window_out_of_range(window: int) -> None:
    with pytest.raises(KeyboardSettingsError) as excinfo:
        validate_draft(_valid_draft(active_window_seconds=window))
    assert "keyboard.active_window_seconds" in str(excinfo.value)


@pytest.mark.parametrize("source", ["keystats", "both"])
def test_validate_keystats_requires_source_path(source: str) -> None:
    with pytest.raises(KeyboardSettingsError) as excinfo:
        validate_draft(_valid_draft(source=source, source_path="  "))
    assert "keyboard.source_path" in str(excinfo.value)


def test_validate_rejects_token_like_path() -> None:
    draft = _valid_draft(source="keystats", source_path=r"D:\keys\pst_abc.json")
    with pytest.raises(KeyboardSettingsError) as excinfo:
        validate_draft(draft)
    assert "pst_" in str(excinfo.value)


def test_save_only_touches_keyboard_and_keeps_other_sections(tmp_path: Path) -> None:
    path = _write(tmp_path / "config.yaml", FULL_CONFIG)
    before = _load(path)
    draft = load_draft(path)
    draft.source = "keystats"
    draft.source_path = r"D:\Keys\daily.json"
    draft.active_threshold_per_minute = 120

    save_draft(path, draft)
    after = _load(path)

    for key in ("server", "collect_interval_seconds", "heartbeat_seconds", "log_level"):
        assert after[key] == before[key]
    for key in ("queue", "app_map", "hidden_apps"):
        assert after[key] == before[key]
    assert after["server"]["token_file"] is None
    assert "token" not in after["server"]
    assert after["keyboard"]["source"] == "keystats"
    assert after["keyboard"]["source_path"] == r"D:\Keys\daily.json"
    assert after["keyboard"]["active_threshold_per_minute"] == 120
    assert after["keyboard"]["active_window_seconds"] == 60
    assert after["keyboard"]["enabled"] is False
    assert after["modules"]["keyboard"] is False
    assert b"\r\n" not in path.read_bytes()


def test_save_returns_changed_keys(tmp_path: Path) -> None:
    path = _write(tmp_path / "config.yaml", FULL_CONFIG)
    draft = load_draft(path)
    draft.source = "keystats"
    draft.source_path = r"D:\Keys\daily.json"
    changes = save_draft(path, draft)
    # 老配置里没有 sample_seconds，第一次保存会把它补齐（新增键必须落盘）。
    assert changes == ["keyboard.source", "keyboard.source_path", "keyboard.sample_seconds"]


def test_save_without_changes_returns_empty_list(tmp_path: Path) -> None:
    path = _write(tmp_path / "config.yaml", FULL_CONFIG)
    # 先落一次盘把新增的 sample_seconds 补上，之后重复保存必须是「无改动」。
    assert save_draft(path, load_draft(path)) == ["keyboard.sample_seconds"]
    raw_before = path.read_bytes()
    changes = save_draft(path, load_draft(path))
    assert changes == []
    assert path.read_bytes() == raw_before


def test_save_enabled_writes_both_switches(tmp_path: Path) -> None:
    path = _write(tmp_path / "config.yaml", FULL_CONFIG)
    draft = load_draft(path)
    draft.enabled = True
    changes = save_draft(path, draft)
    assert changes == ["keyboard.enabled", "keyboard.sample_seconds", "modules.keyboard"]
    after = _load(path)
    assert after["keyboard"]["enabled"] is True
    assert after["modules"]["keyboard"] is True


def test_save_refuses_to_overwrite_broken_yaml(tmp_path: Path) -> None:
    path = _write(tmp_path / "config.yaml", "keyboard: {坏的\n")
    raw_before = path.read_bytes()
    with pytest.raises(KeyboardSettingsError):
        save_draft(path, _valid_draft())
    assert path.read_bytes() == raw_before


def test_save_keeps_leading_comment_header(tmp_path: Path) -> None:
    """保存是重新序列化 YAML：只保留文件头注释（安全提醒），段内注释不保留。"""
    path = _write(tmp_path / "config.yaml", FULL_CONFIG)
    draft = load_draft(path)
    draft.source = "keystats"
    save_draft(path, draft)
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# 既有配置：保存键盘设置时，这些段必须原样保留。\n")
    assert "token_file: null" in text


def test_save_missing_file_creates_minimal_structure(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "config.yaml"
    draft = _valid_draft(
        enabled=True, source="keystats", source_path=r"D:\Keys\daily.json"
    )
    changes = save_draft(path, draft)
    assert set(changes) == {
        "keyboard.enabled",
        "keyboard.source",
        "keyboard.source_path",
        "keyboard.active_threshold_per_minute",
        "keyboard.active_window_seconds",
        "keyboard.sample_seconds",
        "modules.keyboard",
    }
    after = _load(path)
    assert set(after) == {"keyboard", "modules"}
    assert after["modules"] == {"keyboard": True}
    assert after["keyboard"]["source"] == "keystats"
    assert after["keyboard"]["source_path"] == r"D:\Keys\daily.json"
    assert "server" not in after


def test_save_invalid_draft_does_not_write(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    with pytest.raises(KeyboardSettingsError):
        save_draft(path, _valid_draft(active_threshold_per_minute=0))
    assert not path.exists()


def test_gui_module_importable_without_window() -> None:
    module = importlib.import_module("presence_win.gui")
    assert callable(module.main)
