"""配置测试：示例配置可加载、Token 写进 YAML 必须被拒绝。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import make_config
from presence_client_core.config import ClientConfig, ConfigError

EXAMPLE_PATH = Path(__file__).resolve().parents[1] / "config.example.yaml"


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
    assert config.modules["cpu"] is True
    assert config.modules["memory"] is True
    assert config.modules["uptime"] is True
    assert config.modules["foreground"] is True
    assert config.modules["screen_lock"] is True
    assert config.modules["network"] is True
    assert config.modules["last_input"] is True
    # disk / gpu / keyboard 默认关闭
    assert config.modules["disk"] is False
    assert config.modules["gpu"] is False
    assert config.modules["keyboard"] is False
    assert config.queue.path.endswith("queue.db")
    assert config.heartbeat_seconds == 30
    assert config.collect_interval_seconds == 15
    assert "firefox" in config.app_map
    assert config.app_map["firefox"].category == "browse"
    assert "gnome-shell" in set(config.hidden_apps)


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


def test_make_config_helper_is_valid(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    assert config.server.device_id == "dev_test"
    assert config.modules["disk"] is False
