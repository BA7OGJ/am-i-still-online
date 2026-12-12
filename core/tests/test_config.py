"""配置加载与严格校验测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from presence_client_core.config import (
    ClientConfig,
    ConfigError,
    KeyboardConfig,
    sanitize_display_name,
)

BASE = {
    "server": {
        "base_url": "https://status.example.com/api/v1",
        "device_id": "dev_win01",
        "verify_tls": True,
    },
    "heartbeat_seconds": 30,
    "collect_interval_seconds": 15,
    "log_level": "info",
    "modules": {"cpu": True, "foreground": True, "keyboard": False},
    "queue": {"path": "./queue.db", "max_items": 100, "max_backfill": 20},
    "app_map": {
        "Code.exe": {"display": "VS Code", "category": "work"},
    },
    "hidden_apps": ["ShellExperienceHost.exe"],
    "default_category": "other",
    "show_unmapped_name": False,
}


def test_minimal_config_loads() -> None:
    config = ClientConfig.from_mapping(BASE)
    assert config.server.device_id == "dev_win01"
    assert config.modules["cpu"] is True
    assert config.modules["keyboard"] is False
    assert config.app_map["Code.exe"].display == "VS Code"
    assert "shellexperiencehost.exe" in config.hidden_apps
    assert config.keyboard.enabled is False


def test_unknown_top_level_key_rejected() -> None:
    raw = dict(BASE)
    raw["sneaky"] = 1
    with pytest.raises(ConfigError):
        ClientConfig.from_mapping(raw)


def test_unknown_module_rejected() -> None:
    raw = {**BASE, "modules": {"cdn_speed": True}}
    with pytest.raises(ConfigError):
        ClientConfig.from_mapping(raw)


def test_plain_http_only_for_localhost() -> None:
    raw = {**BASE, "server": {**BASE["server"], "base_url": "http://example.com/api/v1"}}
    with pytest.raises(ConfigError):
        ClientConfig.from_mapping(raw)

    local = {**BASE, "server": {**BASE["server"], "base_url": "http://127.0.0.1:8000/api/v1"}}
    assert ClientConfig.from_mapping(local).server.base_url.endswith("/api/v1")


def test_token_cannot_live_in_config() -> None:
    raw = {**BASE, "server": {**BASE["server"], "token": "pst_leaked"}}
    with pytest.raises(ConfigError):
        ClientConfig.from_mapping(raw)


def test_invalid_category_rejected() -> None:
    raw = {
        **BASE,
        "app_map": {"x.exe": {"display": "X", "category": "banking"}},
    }
    with pytest.raises(ConfigError):
        ClientConfig.from_mapping(raw)


def test_path_in_display_name_rejected() -> None:
    raw = {
        **BASE,
        "app_map": {"x.exe": {"display": "C:\\Users\\secret.exe", "category": "work"}},
    }
    with pytest.raises(ConfigError):
        ClientConfig.from_mapping(raw)


def test_keyboard_must_bind_loopback() -> None:
    raw = {**BASE, "keyboard": {"enabled": True, "listen_host": "0.0.0.0"}}  # noqa: S104
    with pytest.raises(ConfigError):
        ClientConfig.from_mapping(raw)


def test_keyboard_defaults_are_off() -> None:
    config = ClientConfig.from_mapping(BASE)
    assert isinstance(config.keyboard, KeyboardConfig)
    assert config.keyboard.listen_port == 17891
    assert config.keyboard.max_per_second == 5


def test_load_from_yaml(tmp_path: Path) -> None:
    import yaml

    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(BASE), encoding="utf-8")
    config = ClientConfig.load(path)
    assert config.server.device_id == "dev_win01"


def test_env_var_expansion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = {
        **BASE,
        "queue": {"path": "%PRESENCE_TEST_DIR%/queue.db"},
    }
    monkeypatch.setenv("PRESENCE_TEST_DIR", str(tmp_path))
    config = ClientConfig.from_mapping(raw)
    assert str(tmp_path) in config.queue.path


@pytest.mark.parametrize(
    "template",
    ["$PRESENCE_TEST_DIR/queue.db", "${PRESENCE_TEST_DIR}/queue.db"],
)
def test_env_var_expansion_supports_dollar_syntax(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, template: str
) -> None:
    """`$VAR` / `${VAR}` / `%VAR%` 三种写法在两个平台上都要能展开。

    来自 Linux 端的一次修复：POSIX 上 `%VAR%` 原本不会展开，
    导致 Windows 生成的配置拷到 Linux 后会变成字面量路径。
    """
    raw = {**BASE, "queue": {"path": template}}
    monkeypatch.setenv("PRESENCE_TEST_DIR", str(tmp_path))
    assert str(tmp_path) in ClientConfig.from_mapping(raw).queue.path


def test_env_var_expansion_windows_syntax_on_any_platform(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRESENCE_TEST_DIR", str(tmp_path))
    raw = {**BASE, "queue": {"path": "%PRESENCE_TEST_DIR%/queue.db"}}
    assert str(tmp_path) in ClientConfig.from_mapping(raw).queue.path


def test_sanitize_display_name() -> None:
    assert sanitize_display_name("  VS Code ") == "VS Code"
    assert sanitize_display_name("C:\\secret.exe") is None
    assert sanitize_display_name("https://example.com") is None
    assert sanitize_display_name("A" * 41) is None
    assert sanitize_display_name("A\x00B") == "AB"
