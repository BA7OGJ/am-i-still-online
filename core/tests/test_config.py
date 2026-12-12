"""配置加载与严格校验测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from presence_client_core.config import (
    ClientConfig,
    ConfigError,
    KeyboardConfig,
    is_private_http_host,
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


# ------------------------------------------------------------ 键盘接入（docs/11）
def test_keyboard_source_defaults_to_http_receiver() -> None:
    config = ClientConfig.from_mapping(BASE)
    assert config.keyboard.source == "http"
    assert config.keyboard.uses_local_receiver is True
    assert config.keyboard.uses_counter_file is False
    assert config.keyboard.active_threshold_per_minute == 50
    assert config.keyboard.active_window_seconds == 60
    assert config.keyboard.source_path is None


@pytest.mark.parametrize(
    ("source", "receiver", "counter_file"),
    [("http", True, False), ("keystats", False, True), ("both", True, True)],
)
def test_keyboard_source_switches_paths(
    source: str, receiver: bool, counter_file: bool
) -> None:
    raw = {**BASE, "keyboard": {"enabled": True, "source": source}}
    config = ClientConfig.from_mapping(raw)
    assert config.keyboard.uses_local_receiver is receiver
    assert config.keyboard.uses_counter_file is counter_file


def test_keyboard_source_rejects_unknown_value() -> None:
    raw = {**BASE, "keyboard": {"source": "fsnotify"}}
    with pytest.raises(ConfigError):
        ClientConfig.from_mapping(raw)


def test_keyboard_source_path_expands_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRESENCE_TEST_DIR", str(tmp_path))
    raw = {
        **BASE,
        "keyboard": {
            "enabled": True,
            "source": "keystats",
            "source_path": "%PRESENCE_TEST_DIR%/daily_stats.json",
        },
    }
    config = ClientConfig.from_mapping(raw)
    # 展开后仍保留配置里写的分隔符（`/`），因此按 Path 比较而不是按字符串比较。
    assert Path(config.keyboard.source_path or "") == tmp_path / "daily_stats.json"


def test_keyboard_source_path_must_be_string() -> None:
    raw = {**BASE, "keyboard": {"source_path": 123}}
    with pytest.raises(ConfigError):
        ClientConfig.from_mapping(raw)


def test_keyboard_active_threshold_must_be_positive() -> None:
    for bad in (0, -5):
        raw = {**BASE, "keyboard": {"active_threshold_per_minute": bad}}
        with pytest.raises(ConfigError):
            ClientConfig.from_mapping(raw)


def test_keyboard_active_window_minimum_is_one_minute() -> None:
    raw = {**BASE, "keyboard": {"active_window_seconds": 59}}
    with pytest.raises(ConfigError):
        ClientConfig.from_mapping(raw)
    ok = {**BASE, "keyboard": {"active_window_seconds": 60}}
    assert ClientConfig.from_mapping(ok).keyboard.active_window_seconds == 60


def test_keyboard_sample_seconds_defaults_to_one_minute() -> None:
    """不配就是 60：平均敲击速度默认每分钟结算一次。"""
    assert ClientConfig.from_mapping(BASE).keyboard.sample_seconds == 60
    assert KeyboardConfig().sample_seconds == 60


def test_keyboard_sample_seconds_range() -> None:
    """范围 30–600：29 与 601 报错，30 与 600 通过。"""
    for bad in (29, 601):
        raw = {**BASE, "keyboard": {"sample_seconds": bad}}
        with pytest.raises(ConfigError):
            ClientConfig.from_mapping(raw)
    for good in (30, 600):
        raw = {**BASE, "keyboard": {"sample_seconds": good}}
        assert ClientConfig.from_mapping(raw).keyboard.sample_seconds == good


@pytest.mark.parametrize("bad", [0, -60, 60.5, True, "60"])
def test_keyboard_sample_seconds_must_be_positive_int(bad: object) -> None:
    raw = {**BASE, "keyboard": {"sample_seconds": bad}}
    with pytest.raises(ConfigError):
        ClientConfig.from_mapping(raw)

def test_private_http_requires_explicit_opt_in(tmp_path: Path) -> None:
    """内网明文默认拒绝；显式开关后才放行，且只放行私有网段。"""
    base = {
        "server": {"base_url": "http://10.2.3.27:8081/api/v1", "device_id": "dev_1"},
        "queue": {"path": str(tmp_path / "queue.db")},
    }
    with pytest.raises(ConfigError, match="必须使用 https"):
        ClientConfig.from_mapping(base)

    allowed = {
        **base,
        "server": {**base["server"], "allow_private_http": True},
    }
    config = ClientConfig.from_mapping(allowed)
    assert config.server.allow_private_http is True
    assert config.server.base_url == "http://10.2.3.27:8081/api/v1"


@pytest.mark.parametrize(
    "base_url",
    [
        "http://8.8.8.8/api/v1",
        "http://example.com/api/v1",
        "http://172.32.0.1/api/v1",  # 172.16/12 之外
    ],
)
def test_private_http_flag_never_allows_public_hosts(tmp_path: Path, base_url: str) -> None:
    with pytest.raises(ConfigError, match="只允许私有网段"):
        ClientConfig.from_mapping(
            {
                "server": {
                    "base_url": base_url,
                    "device_id": "dev_1",
                    "allow_private_http": True,
                },
                "queue": {"path": str(tmp_path / "queue.db")},
            }
        )


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://127.0.0.1:8081/api/v1", True),
        ("http://localhost:8000/api/v1", True),
        ("http://10.0.0.5/api/v1", True),
        ("http://172.16.5.4/api/v1", True),
        ("http://192.168.1.20/api/v1", True),
        ("http://100.84.124.2:8081/api/v1", True),
        ("http://nas.local/api/v1", True),
        ("http://8.8.8.8/api/v1", False),
        ("http://172.32.0.1/api/v1", False),
        ("https://example.com/api/v1", False),
    ],
)
def test_is_private_http_host(url: str, expected: bool) -> None:
    assert is_private_http_host(url) is expected


def test_loopback_http_needs_no_flag(tmp_path: Path) -> None:
    config = ClientConfig.from_mapping(
        {
            "server": {"base_url": "http://127.0.0.1:8000/api/v1", "device_id": "dev_1"},
            "queue": {"path": str(tmp_path / "queue.db")},
        }
    )
    assert config.server.allow_private_http is False
