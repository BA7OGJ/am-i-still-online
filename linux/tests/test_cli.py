"""CLI 测试：init 的参数校验与落盘、register_device 的失败分类、status 不泄漏 Token。"""

from __future__ import annotations

import io
import json
import stat
import urllib.error
from pathlib import Path
from typing import Any

import pytest
import yaml
from presence_client_core.config import ClientConfig

from presence_linux import cli, credentials

TOKEN = "pst_secret_cli_token_0123456789"
ADMIN = "adm_secret_admin_token"


class FakeResponse:
    def __init__(self, payload: Any) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body


class FakeOpener:
    """记录请求；返回固定载荷或抛出固定异常。"""

    def __init__(self, result: Any) -> None:
        self.result = result
        self.requests: list[Any] = []
        self.timeouts: list[float] = []

    def __call__(self, request: Any, timeout: float | None = None) -> Any:
        self.requests.append(request)
        self.timeouts.append(timeout or 0)
        if isinstance(self.result, Exception):
            raise self.result
        return FakeResponse(self.result)


class FakeClient:
    def __init__(self, status: dict[str, Any] | None = None) -> None:
        self._status = status or {"device_id": "dev_test", "queue_size": 0}
        self.shutdowns: list[bool] = []

    def status(self) -> dict[str, Any]:
        return self._status

    def shutdown(self, *, send_offline: bool = True) -> None:
        self.shutdowns.append(send_offline)


# ---------------------------------------------------------------------- help
@pytest.mark.parametrize(
    "argv",
    [["--help"], ["init", "--help"], ["run", "--help"], ["status", "--help"]],
)
def test_help_smoke(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        cli.main(argv)
    assert excinfo.value.code == 0


def test_run_has_no_foreground_provider_flag() -> None:
    """收缩后不应再暴露前台适配器开关。"""
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["run", "--foreground-provider", "x11"])
    assert excinfo.value.code == 2


# ---------------------------------------------------------------------- init
def test_init_manual_requires_device_id(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(
        ["init", "--config", str(tmp_path / "config.yaml"), "--base-url", "https://x/api/v1"]
    )
    assert code == 2
    assert "需要 --device-id" in capsys.readouterr().err


def test_init_manual_requires_token(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(
        [
            "init",
            "--config",
            str(tmp_path / "config.yaml"),
            "--base-url",
            "https://x/api/v1",
            "--device-id",
            "dev1",
        ]
    )
    assert code == 2
    assert "需要 --token" in capsys.readouterr().err


def test_init_manual_writes_config_and_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    saved: list[tuple[str, str]] = []

    def _save(device_id: str, token: str) -> str:
        saved.append((device_id, token))
        return "file"

    monkeypatch.setattr(credentials, "save_token", _save)
    config_path = tmp_path / "presence" / "config.yaml"

    code = cli.main(
        [
            "init",
            "--config",
            str(config_path),
            "--base-url",
            "https://example.com/api/v1/",
            "--device-id",
            "dev1",
            "--token",
            TOKEN,
        ]
    )

    out = capsys.readouterr().out
    assert code == 0
    assert saved == [("dev1", TOKEN)]
    assert TOKEN not in out
    assert config_path.is_file()
    assert stat.S_IMODE(config_path.stat().st_mode) == 0o600

    config = ClientConfig.load(config_path)
    assert config.server.device_id == "dev1"
    assert config.server.base_url == "https://example.com/api/v1"
    assert set(config.enabled_modules()) == {
        "uptime",
        "battery",
        "mode",
        "online",
        "last_input",
    }
    assert TOKEN not in config_path.read_text(encoding="utf-8")


def test_init_refuses_existing_config_without_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text("server: {}\n", encoding="utf-8")
    code = cli.main(
        [
            "init",
            "--config",
            str(config_path),
            "--base-url",
            "https://x/api/v1",
            "--device-id",
            "dev1",
            "--token",
            TOKEN,
        ]
    )
    assert code == 2
    assert "已存在" in capsys.readouterr().err


def test_init_force_overwrites(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(credentials, "save_token", lambda d, t: "keyring")
    config_path = tmp_path / "config.yaml"
    config_path.write_text("server: {}\n", encoding="utf-8")
    code = cli.main(
        [
            "init",
            "--config",
            str(config_path),
            "--base-url",
            "https://x/api/v1",
            "--device-id",
            "dev1",
            "--token",
            TOKEN,
            "--force",
        ]
    )
    assert code == 0
    assert ClientConfig.load(config_path).server.device_id == "dev1"


def test_init_with_admin_token_registers_device(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(credentials, "save_token", lambda d, t: "file")

    def _register(**kwargs: Any) -> tuple[str, str]:
        calls.append(kwargs)
        return "dev_registered", TOKEN

    monkeypatch.setattr(cli, "register_device", _register)
    config_path = tmp_path / "config.yaml"

    code = cli.main(
        [
            "init",
            "--config",
            str(config_path),
            "--base-url",
            "https://example.com/api/v1",
            "--admin-token",
            ADMIN,
            "--slug",
            "mypc",
            "--display-name",
            "我的电脑",
        ]
    )

    assert code == 0
    assert calls[0]["admin_token"] == ADMIN
    assert calls[0]["slug"] == "mypc"
    assert calls[0]["display_name"] == "我的电脑"
    assert calls[0]["kind"] == "laptop"
    assert ClientConfig.load(config_path).server.device_id == "dev_registered"


# ------------------------------------------------------------ register_device
def test_register_device_posts_expected_request() -> None:
    opener = FakeOpener({"device": {"id": "dev_x"}, "token": TOKEN})
    device_id, token = cli.register_device(
        base_url="https://example.com/api/v1",
        slug="mypc",
        display_name="我的电脑",
        kind="laptop",
        admin_token=ADMIN,
        opener=opener,
    )
    assert (device_id, token) == ("dev_x", TOKEN)

    request = opener.requests[0]
    assert request.full_url == "https://example.com/api/v1/admin/devices"
    assert request.get_method() == "POST"
    assert request.get_header("Authorization") == f"Bearer {ADMIN}"
    body = json.loads(request.data.decode("utf-8"))
    assert body == {
        "slug": "mypc",
        "display_name": "我的电脑",
        "kind": "laptop",
        "platform": "linux",
    }


def test_register_device_does_not_duplicate_api_v1() -> None:
    opener = FakeOpener({"device": {"id": "d"}, "token": "t"})
    cli.register_device(
        base_url="https://example.com/api/v1/",
        slug="s",
        display_name="s",
        kind="laptop",
        admin_token=ADMIN,
        opener=opener,
    )
    assert opener.requests[0].full_url == "https://example.com/api/v1/admin/devices"


def test_register_device_reports_http_error() -> None:
    error = urllib.error.HTTPError(
        "https://example.com/api/v1/admin/devices",
        409,
        "conflict",
        {},
        io.BytesIO(json.dumps({"detail": "slug 已存在"}).encode()),
    )
    with pytest.raises(cli.CliError, match="HTTP 409"):
        cli.register_device(
            base_url="https://example.com/api/v1",
            slug="s",
            display_name="s",
            kind="laptop",
            admin_token=ADMIN,
            opener=FakeOpener(error),
        )


def test_register_device_reports_connection_error() -> None:
    with pytest.raises(cli.CliError, match="无法连接服务端"):
        cli.register_device(
            base_url="https://example.com/api/v1",
            slug="s",
            display_name="s",
            kind="laptop",
            admin_token=ADMIN,
            opener=FakeOpener(urllib.error.URLError("dns")),
        )


def test_register_device_rejects_non_json() -> None:
    class BadBody:
        def __enter__(self) -> BadBody:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return b"<html>not json"

    def _opener(request: Any, timeout: float | None = None) -> Any:
        return BadBody()

    with pytest.raises(cli.CliError, match="不是合法 JSON"):
        cli.register_device(
            base_url="https://example.com/api/v1",
            slug="s",
            display_name="s",
            kind="laptop",
            admin_token=ADMIN,
            opener=_opener,
        )


@pytest.mark.parametrize("payload", [{}, {"device": {}}, {"token": TOKEN}, {"device": {"id": ""}}])
def test_register_device_requires_id_and_token(payload: dict[str, Any]) -> None:
    with pytest.raises(cli.CliError, match="缺少 device.id 或 token"):
        cli.register_device(
            base_url="https://example.com/api/v1",
            slug="s",
            display_name="s",
            kind="laptop",
            admin_token=ADMIN,
            opener=FakeOpener(payload),
        )


# ------------------------------------------------------------------- mapping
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


def test_build_config_mapping_enables_expected_modules() -> None:
    raw = cli.build_config_mapping(base_url="https://x/api/v1", device_id="dev1")
    enabled = [key for key, value in raw["modules"].items() if value]
    assert set(enabled) == {"uptime", "battery", "mode", "online", "last_input"}
    assert "app_map" not in raw
    assert "hidden_apps" not in raw
    assert not any("token" in key.lower() for key in _walk_keys(raw))
    ClientConfig.from_mapping(raw)  # 必须能通过 core 校验


def test_default_slug_is_sanitized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli.socket, "gethostname", lambda: "My_PC--01!")
    assert cli._default_slug() == "my-pc-01"  # noqa: SLF001 - 直接测内部工具


def test_default_slug_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli.socket, "gethostname", lambda: "!!!")
    assert cli._default_slug() == "linux-pc"  # noqa: SLF001


# ------------------------------------------------------------- run / status
def _write_config(path: Path) -> None:
    raw = cli.build_config_mapping(base_url="https://x/api/v1", device_id="dev1")
    raw["queue"] = {"path": str(path.parent / "queue.db"), "max_items": 10, "max_backfill": 5}
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")


def test_status_output_has_no_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config_path = tmp_path / "config.yaml"
    _write_config(config_path)
    fake = FakeClient()

    monkeypatch.setattr(credentials, "load_token", lambda device_id: TOKEN)
    monkeypatch.setattr(cli, "build_client", lambda *a, **k: fake)

    code = cli.main(["status", "--config", str(config_path)])

    out = capsys.readouterr().out
    assert code == 0
    assert TOKEN not in out
    assert json.loads(out)["device_id"] == "dev_test"
    assert fake.shutdowns == [False]


def test_status_works_without_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_path = tmp_path / "config.yaml"
    _write_config(config_path)
    seen: list[str] = []
    monkeypatch.setattr(credentials, "load_token", lambda device_id: None)
    monkeypatch.setattr(
        cli, "build_client", lambda config, token, **k: seen.append(token) or FakeClient()
    )
    assert cli.main(["status", "--config", str(config_path)]) == 0
    assert seen == [""]


def test_run_requires_saved_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config_path = tmp_path / "config.yaml"
    _write_config(config_path)
    monkeypatch.setattr(credentials, "load_token", lambda device_id: None)
    code = cli.main(["run", "--config", str(config_path), "--once"])
    assert code == 2
    assert "请先运行 presence-client init" in capsys.readouterr().err


def test_run_once_wires_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config_path = tmp_path / "config.yaml"
    _write_config(config_path)
    fake = FakeClient({"device_id": "dev1", "queue_size": 3})
    runs: list[dict[str, Any]] = []

    monkeypatch.setattr(credentials, "load_token", lambda device_id: TOKEN)
    monkeypatch.setattr(cli, "build_client", lambda config, token, **k: fake)
    monkeypatch.setattr(
        cli, "run_client", lambda client, **kwargs: runs.append(kwargs), raising=True
    )

    code = cli.main(["run", "--config", str(config_path), "--once"])

    out = capsys.readouterr().out
    assert code == 0
    assert runs == [{"once": True, "tick_seconds": 1.0}]
    assert TOKEN not in out
    assert json.loads(out)["queue_size"] == 3
    assert fake.shutdowns == [False]


def test_config_error_reports_exit_two(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text("server:\n  base_url: ftp://nope\n", encoding="utf-8")
    code = cli.main(["status", "--config", str(config_path)])
    assert code == 2
    assert "错误：" in capsys.readouterr().err


def test_cli_does_not_write_token_into_config_on_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(credentials, "save_token", lambda d, t: "keyring")
    config_path = tmp_path / "config.yaml"
    cli.main(
        [
            "init",
            "--config",
            str(config_path),
            "--base-url",
            "https://x/api/v1",
            "--device-id",
            "dev1",
            "--token",
            TOKEN,
        ]
    )
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert TOKEN not in json.dumps(raw, ensure_ascii=False)

def test_init_writes_allow_private_http_when_flag_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """内网明文部署：只有显式 --allow-private-http 才会写进配置。"""
    monkeypatch.setattr(credentials, "save_token", lambda d, t: "file")
    config_path = tmp_path / "config.yaml"

    code = cli.main(
        [
            "init",
            "--config",
            str(config_path),
            "--base-url",
            "http://10.2.3.27:8081/api/v1",
            "--device-id",
            "dev_1",
            "--token",
            TOKEN,
            "--allow-private-http",
        ]
    )

    assert code == 0
    config = ClientConfig.load(config_path)
    assert config.server.allow_private_http is True
    assert config.server.base_url == "http://10.2.3.27:8081/api/v1"


def test_init_rejects_private_http_without_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(credentials, "save_token", lambda d, t: "file")
    code = cli.main(
        [
            "init",
            "--config",
            str(tmp_path / "config.yaml"),
            "--base-url",
            "http://10.2.3.27:8081/api/v1",
            "--device-id",
            "dev_1",
            "--token",
            TOKEN,
        ]
    )
    assert code == 2
    assert "allow_private_http" in capsys.readouterr().err

def test_queue_path_is_isolated_when_presence_home_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """多实例：设了 PRESENCE_HOME 就必须用自己的队列，不能共用默认队列。"""
    monkeypatch.setenv("PRESENCE_HOME", str(tmp_path / "inst"))
    raw = cli.build_config_mapping(base_url="https://x/api/v1", device_id="dev1")
    assert raw["queue"]["path"] == str((tmp_path / "inst").resolve() / "queue.db")


def test_queue_path_defaults_to_xdg_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PRESENCE_HOME", raising=False)
    raw = cli.build_config_mapping(base_url="https://x/api/v1", device_id="dev1")
    assert raw["queue"]["path"] == "~/.local/state/presence/queue.db"
