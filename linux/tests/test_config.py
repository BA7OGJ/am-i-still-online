"""配置测试：示例配置可加载、只开四项、Token 写进 YAML 必须被拒绝。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import make_config
from presence_client_core.config import ClientConfig, ConfigError

EXAMPLE_PATH = Path(__file__).resolve().parents[1] / "config.example.yaml"

#: 收缩后唯一允许开启的四个模块。
ACTIVE_MODULES = {"uptime", "battery", "mode", "online"}


def _walk_keys(node: Any) -> list[str]:
    keys: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            keys.append(str(key))
            keys.extend(_walk_keys(value))
    elif isinstance(node, list):
        for item in node:
            keys.extend(_walk_keys(item))
    return keys


def test_example_config_loads() -> None:
    config = ClientConfig.load(EXAMPLE_PATH)
    assert config.server.base_url.startswith("https://")
    assert config.server.device_id == "dev_example"
    assert config.queue.path.endswith("queue.db")
    assert config.heartbeat_seconds == 30
    assert config.collect_interval_seconds == 15


def test_example_config_enables_only_four_modules() -> None:
    config = ClientConfig.load(EXAMPLE_PATH)
    assert set(config.enabled_modules()) == ACTIVE_MODULES
    for key in ("cpu", "memory", "disk", "gpu", "foreground", "screen_lock", "network"):
        assert config.modules[key] is False, key
    assert config.modules["last_input"] is False
    assert config.modules["keyboard"] is False


def test_example_config_has_no_foreground_mapping() -> None:
    """前台识别已删除：示例配置里不该再有 app_map / hidden_apps。"""
    config = ClientConfig.load(EXAMPLE_PATH)
    assert config.app_map == {}
    assert config.hidden_apps == frozenset()
    raw = yaml.safe_load(EXAMPLE_PATH.read_text(encoding="utf-8"))
    assert "app_map" not in raw
    assert "hidden_apps" not in raw


def test_example_config_contains_no_token_key() -> None:
    raw = yaml.safe_load(EXAMPLE_PATH.read_text(encoding="utf-8"))
    lowered = [key.lower() for key in _walk_keys(raw)]
    assert not any("token" in key for key in lowered), lowered
    text = EXAMPLE_PATH.read_text(encoding="utf-8")
    assert "pst_" not in text


def test_token_written_in_yaml_raises(tmp_path: Path) -> None:
    base: dict[str, Any] = {
        "server": {"base_url": "https://example.com/api/v1", "device_id": "dev_test"},
        "queue": {"path": str(tmp_path / "queue.db")},
    }
    # 顶层 token 明文
    top = {**base, "token": "pst_super_secret"}
    with pytest.raises(ConfigError, match="未知配置项"):
        ClientConfig.from_mapping(top)

    # server 段里的 token 明文
    nested = {**base, "server": {**base["server"], "token": "pst_super_secret"}}
    with pytest.raises(ConfigError, match="未知配置项"):
        ClientConfig.from_mapping(nested)


def test_token_file_path_is_allowed_but_not_a_token(tmp_path: Path) -> None:
    config = ClientConfig.from_mapping(
        {
            "server": {
                "base_url": "https://example.com/api/v1",
                "device_id": "dev_test",
                "token_file": str(tmp_path / "token"),
            },
            "queue": {"path": str(tmp_path / "queue.db")},
        }
    )
    assert config.server.token_file is not None
    assert "pst_" not in config.server.token_file


def test_new_module_keys_are_accepted(tmp_path: Path) -> None:
    """core 的 MODULE_KEYS 必须认识 battery / mode / online。"""
    config = make_config(tmp_path, modules={"battery": True, "mode": True, "online": True})
    assert {"battery", "mode", "online"} <= set(config.modules)
    assert all(config.modules[key] for key in ("battery", "mode", "online"))


def test_unknown_module_key_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="未知配置项"):
        make_config(tmp_path, modules={"battery_cycle_count": True})


def test_make_config_helper_is_valid(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    assert config.server.device_id == "dev_test"
    assert config.modules["disk"] is False
    assert set(config.enabled_modules()) == ACTIVE_MODULES
