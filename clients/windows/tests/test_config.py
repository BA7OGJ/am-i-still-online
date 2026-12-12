"""④ 配置：Token 写进 yaml 必须抛 ConfigError；config.example.yaml 可解析且无 token 键。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import base_mapping  # noqa: F401 - 复用共享配置工厂
from presence_client_core.config import ClientConfig, ConfigError

EXAMPLE_PATH = Path(__file__).resolve().parent.parent / "config.example.yaml"


def _walk_keys(node: Any) -> set[str]:
    """递归收集所有键名。"""
    keys: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            keys.add(str(key))
            keys |= _walk_keys(value)
    elif isinstance(node, list):
        for item in node:
            keys |= _walk_keys(item)
    return keys


def test_token_in_server_section_raises(tmp_path: Path) -> None:
    """配置里出现 Token 明文（server.token）→ ConfigError。"""
    mapping = base_mapping(
        tmp_path,
        server={
            "base_url": "https://example.com/api/v1",
            "device_id": "dev_test",
            "token": "pst_leaked_in_yaml",
        },
    )
    with pytest.raises(ConfigError):
        ClientConfig.from_mapping(mapping)


def test_token_at_top_level_raises(tmp_path: Path) -> None:
    mapping = base_mapping(tmp_path, token="pst_leaked_in_yaml")
    with pytest.raises(ConfigError):
        ClientConfig.from_mapping(mapping)


def test_unknown_key_raises(tmp_path: Path) -> None:
    """拼错的键必须报错，避免静默失效。"""
    mapping = base_mapping(tmp_path, collect_intervall=10)
    with pytest.raises(ConfigError):
        ClientConfig.from_mapping(mapping)


def test_example_config_loads() -> None:
    config = ClientConfig.load(EXAMPLE_PATH)
    assert config.collect_interval_seconds == 10  # docs/09 §10：锁屏 ≤10 秒上报
    assert config.heartbeat_seconds == 30
    assert config.modules["cpu"] is True
    assert config.modules["memory"] is True
    assert config.modules["uptime"] is True
    assert config.modules["foreground"] is True
    assert config.modules["screen_lock"] is True
    assert config.modules["network"] is True
    assert config.modules["last_input"] is True
    assert config.modules["disk"] is False
    assert config.modules["gpu"] is False
    assert config.modules["keyboard"] is False
    assert "Code.exe" in config.app_map
    assert "WeChat.exe" in config.app_map
    # hidden_apps 在 core 中会统一转成小写存储。
    assert "shellexperiencehost.exe" in config.hidden_apps
    assert Path(config.queue.path).is_absolute()  # %APPDATA% 已展开


def test_example_config_has_no_token() -> None:
    text = EXAMPLE_PATH.read_text(encoding="utf-8")
    assert "pst_" not in text
    raw = yaml.safe_load(text)
    assert "token" not in _walk_keys(raw)
    # 除 token_file 占位外，配置必须能通过严格校验（load 成功即证明）。
    ClientConfig.load(EXAMPLE_PATH)
