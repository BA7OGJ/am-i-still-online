"""⑤ run_once 断网入队、恢复按 seq 补传；status() 不含 Token；CLI 冒烟。"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from urllib.request import Request, urlopen

import pytest
import yaml
from conftest import NOW, FakeTransport, FakeWin32, MemoryStore, base_mapping
from presence_client_core.config import ClientConfig

from presence_win.cli import main
from presence_win.credentials import CredentialStore, FileCredentialBackend
from presence_win.runtime import Runtime, build_client, build_collectors

TOKEN = "pst_super_secret_token_value"


def _config(tmp_path: Path, **overrides: object) -> ClientConfig:
    return ClientConfig.from_mapping(base_mapping(tmp_path, **overrides))


def _write_cli_config(path: Path, tmp_path: Path, *, device_id: str = "dev_test") -> Path:
    """写一份最小可用的 CLI 测试配置（queue 指向 tmp_path，只有 psutil 采集）。"""
    path.write_text(
        f"""server:
  base_url: https://example.com/api/v1
  device_id: {device_id}
  token_file: null
  verify_tls: true
  timeout_seconds: 8
collect_interval_seconds: 10
heartbeat_seconds: 30
log_level: warning
modules:
  cpu: true
  memory: true
  foreground: false
  screen_lock: false
  network: false
  last_input: false
  uptime: false
  disk: false
  gpu: false
  keyboard: false
queue:
  path: '{tmp_path / "cli-queue.db"}'
  max_items: 100
  max_backfill: 50
app_map: {{}}
hidden_apps: []
""",
        encoding="utf-8",
    )
    return path


# ------------------------------------------------------- 断网入队 / 补传
def test_run_once_enqueues_offline_then_backfills_by_seq(tmp_path: Path) -> None:
    config = _config(tmp_path)
    offline = FakeTransport([500])
    first = build_client(config, TOKEN, transport=offline, win32=FakeWin32())
    Runtime(first, now=lambda: NOW).run_once(NOW)

    queued = first.status()["queue_size"]
    assert queued > 0, "断网时必须入队"
    assert offline.sent, "应当尝试过上报（失败保留队列）"

    # 模拟网络恢复 + 进程重启：同一队列文件，新的 client。
    online = FakeTransport([201])
    second = build_client(config, TOKEN, transport=online, win32=FakeWin32())
    Runtime(second, now=lambda: NOW).run_once(NOW + 60)

    assert second.status()["queue_size"] == 0, "恢复后应补传完毕"
    seqs = [item["seq"] for item in online.sent]
    assert seqs == sorted(seqs), "必须按 seq 升序补传"
    assert len(set(seqs)) == len(seqs), "不得重复上报"


def test_status_never_contains_token(tmp_path: Path) -> None:
    config = _config(tmp_path)
    client = build_client(config, TOKEN, transport=FakeTransport(), win32=FakeWin32())
    text = json.dumps(client.status(), ensure_ascii=False)
    assert TOKEN not in text
    assert "token" not in text.lower()


def test_local_pause_only_affects_local(tmp_path: Path) -> None:
    """本地暂停：不采集、不上报、不调服务端；恢复后继续。"""
    config = _config(tmp_path)
    transport = FakeTransport([201])
    client = build_client(config, TOKEN, transport=transport, win32=FakeWin32())
    clock = {"now": NOW}
    runtime = Runtime(client, now=lambda: clock["now"])

    runtime.pause(600)
    assert runtime.is_paused()
    assert runtime.run_once(NOW) is False
    assert transport.sent == []
    assert client.status()["queue_size"] == 0
    assert runtime.status()["local_pause"]["active"] is True

    clock["now"] = NOW + 601  # 暂停到期自动恢复
    assert runtime.is_paused() is False
    assert runtime.run_once(NOW + 601) is True
    assert transport.sent, "恢复后应重新开始上报"


def test_pause_forever_and_resume(tmp_path: Path) -> None:
    config = _config(tmp_path)
    client = build_client(config, TOKEN, transport=FakeTransport(), win32=FakeWin32())
    runtime = Runtime(client, now=lambda: NOW)
    runtime.pause(None)
    assert runtime.status()["local_pause"]["forever"] is True
    assert runtime.run_once(NOW) is False
    runtime.resume()
    assert runtime.is_paused() is False


def test_build_collectors_respects_modules(tmp_path: Path) -> None:
    config = _config(tmp_path, modules={"cpu": True, "foreground": False})
    keys = {item.key for item in build_collectors(config, win32=FakeWin32())}
    assert keys == {"cpu_percent"}

    full = _config(tmp_path)
    full_keys = {item.key for item in build_collectors(full, win32=FakeWin32())}
    assert "foreground" in full_keys
    assert "screen_locked" in full_keys
    assert "network_type" in full_keys


def test_keyboard_receiver_follows_enabled_module_lifecycle(tmp_path: Path) -> None:
    mapping = base_mapping(tmp_path)
    mapping["modules"]["keyboard"] = True
    mapping["keyboard"] = {"enabled": True}
    config = ClientConfig.from_mapping(mapping)
    config = replace(config, keyboard=replace(config.keyboard, listen_port=0))
    transport = FakeTransport()
    client = build_client(config, TOKEN, transport=transport, win32=FakeWin32())
    receiver = client._keyboard
    assert receiver is not None
    assert receiver.address is None

    client.run_once(NOW)
    address = receiver.address
    assert address is not None
    assert address[0] == "127.0.0.1"
    request = Request(
        f"http://{address[0]}:{address[1]}/counts",
        data=(
            b'{"schema":"kbd-count/v1","ts":1700000000,"total_in_window":10,'
            b'"window_seconds":900,"last_1m":1,"last_5m":2,"last_15m":3,'
            b'"last_activity_at":1699999999}'
        ),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=3) as response:  # noqa: S310 - loopback-only test server
        assert response.status == 200
    client.run_once(NOW + config.heartbeat_seconds)
    assert client.status()["keyboard"]["accepted"] == 1
    assert any("window_seconds" in item for item in transport.sent)

    client.shutdown(send_offline=False)
    assert receiver.address is None


def test_keyboard_receiver_is_not_built_when_module_disabled(tmp_path: Path) -> None:
    mapping = base_mapping(tmp_path)
    mapping["modules"]["keyboard"] = False
    mapping["keyboard"] = {"enabled": True}
    config = ClientConfig.from_mapping(mapping)
    config = replace(config, keyboard=replace(config.keyboard, listen_port=0))
    client = build_client(config, TOKEN, transport=FakeTransport(), win32=FakeWin32())
    assert client._keyboard is None
    client.run_once(NOW)
    assert client.status()["keyboard"] is None
    client.shutdown(send_offline=False)


# ------------------------------------------------------------------ CLI
def test_cli_help_smoke(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "init" in out and "run" in out and "status" in out


@pytest.mark.parametrize("subcommand", ["init", "run", "status", "autostart"])
def test_cli_subcommand_help_smoke(
    subcommand: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """每个子命令的 ``--help`` 都要能打印。

    argparse 会对 help 串做 ``%`` 格式化，help 里出现裸 ``%``（如 ``%APPDATA%``）
    会在打印时抛 ``ValueError``。顶层 ``--help`` 不展开子命令 help，所以必须逐个测。
    """
    with pytest.raises(SystemExit) as excinfo:
        main([subcommand, "--help"])
    assert excinfo.value.code == 0
    assert "usage" in capsys.readouterr().out.lower()


def test_cli_init_stores_pasted_token_only_in_credential_store(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = MemoryStore()
    config_path = tmp_path / "config.yaml"
    code = main(
        [
            "init",
            "--base-url",
            "https://example.com/api/v1",
            "--device-id",
            "dev_test",
            "--token",
            "pst_pasted_token_abc",
            "--config",
            str(config_path),
        ],
        store=store,
    )
    assert code == 0
    text = config_path.read_text(encoding="utf-8")
    assert "pst_pasted_token_abc" not in text, "Token 绝不能写进配置文件"
    assert store.data["dev_test"] == "pst_pasted_token_abc"
    raw = yaml.safe_load(text)
    assert "token" not in set(raw)  # 顶层没有 token 键
    assert raw["server"]["device_id"] == "dev_test"


def test_cli_init_without_any_token_still_writes_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """没给 `--token` 且凭据库为空：只写配置并打警告，**不抛异常**（Token 之后再补）。"""
    store = MemoryStore()
    config_path = tmp_path / "config.yaml"
    code = main(
        [
            "init",
            "--base-url",
            "https://example.com/api/v1",
            "--device-id",
            "dev_test",
            "--config",
            str(config_path),
        ],
        store=store,
    )
    assert code == 0
    assert store.data == {}, "没有任何 Token 被写入"
    assert config_path.exists()
    assert "警告" in capsys.readouterr().err


def test_cli_init_with_admin_token_registers_device(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[tuple[str, dict, dict]] = []

    def fake_http(url: str, payload: dict, headers: dict, timeout: float):
        calls.append((url, payload, headers))
        return 201, {"device": {"id": "dev_new42"}, "token": "pst_from_server"}

    store = MemoryStore()
    config_path = tmp_path / "config.yaml"
    code = main(
        [
            "init",
            "--base-url",
            "https://example.com/api/v1",
            "--slug",
            "my-pc",
            "--display-name",
            "我的电脑",
            "--admin-token",
            "pst_admin_secret",
            "--config",
            str(config_path),
        ],
        store=store,
        http_post=fake_http,
    )
    assert code == 0
    assert len(calls) == 1
    url, payload, headers = calls[0]
    assert url == "https://example.com/api/v1/admin/devices"
    assert payload["slug"] == "my-pc"
    assert payload["platform"] == "windows"
    assert headers["Authorization"] == "Bearer pst_admin_secret"

    text = config_path.read_text(encoding="utf-8")
    assert store.data["dev_new42"] == "pst_from_server"
    assert "pst_from_server" not in text
    assert "pst_admin_secret" not in text
    assert yaml.safe_load(text)["server"]["device_id"] == "dev_new42"


def test_cli_init_requires_base_url(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["init"], store=MemoryStore()) == 2
    assert "--base-url" in capsys.readouterr().err


def test_cli_status_output_has_no_token(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = MemoryStore()
    store.data["dev_test"] = TOKEN
    config_path = _write_cli_config(tmp_path / "config.yaml", tmp_path)

    code = main(["status", "--config", str(config_path)], store=store)
    assert code == 0
    out = capsys.readouterr().out
    assert TOKEN not in out
    payload = json.loads(out)
    assert payload["device_id"] == "dev_test"


def test_cli_run_once_uploads_and_exits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = MemoryStore()
    store.data["dev_test"] = TOKEN
    config_path = _write_cli_config(tmp_path / "config.yaml", tmp_path)
    transport = FakeTransport([201])

    code = main(
        ["run", "--config", str(config_path), "--once"], store=store, transport=transport
    )
    assert code == 0
    assert transport.sent, "--once 应完成一轮采集与上报"
    assert TOKEN not in capsys.readouterr().out


def test_cli_run_without_token_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config_path = _write_cli_config(tmp_path / "config.yaml", tmp_path)
    code = main(["run", "--config", str(config_path), "--once"], store=MemoryStore())
    assert code == 2
    assert "Token" in capsys.readouterr().err


def test_cli_status_with_missing_config(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["status", "--config", str(tmp_path / "nope.yaml")], store=MemoryStore())
    assert code == 2
    assert "配置" in capsys.readouterr().err


def test_credential_store_used_by_cli_isolated(tmp_path: Path) -> None:
    """CLI 依赖的凭据接口可用文件后端隔离实现（不触碰真实凭据库）。"""
    store = CredentialStore(
        primary=BrokenPrimary(), fallback=FileCredentialBackend(tmp_path / "token")
    )
    store.save("dev_iso", "pst_iso_token")
    assert store.load("dev_iso") == "pst_iso_token"


class BrokenPrimary:
    def write(self, target: str, token: str) -> None:
        raise RuntimeError("no credential manager")

    def read(self, target: str) -> str | None:
        raise RuntimeError("no credential manager")

    def delete(self, target: str) -> bool:
        raise RuntimeError("no credential manager")


# ---------------------------------------------------------------- 托盘控制通道
def test_handle_commands_pause_and_resume(tmp_path: Path) -> None:
    config = _config(tmp_path)
    client = build_client(config, TOKEN, transport=FakeTransport(), win32=FakeWin32())
    runtime = Runtime(client, now=lambda: NOW)

    assert runtime.handle_commands(["pause"]) is False
    assert runtime.status()["local_pause"]["active"] is True

    assert runtime.handle_commands(["resume"]) is False
    assert runtime.status()["local_pause"]["active"] is False


def test_handle_commands_flush_uploads_queue(tmp_path: Path) -> None:
    """「立即上报」要绕过本地暂停，把排队的东西发出去。"""
    config = _config(tmp_path)
    transport = FakeTransport([503, 201])
    client = build_client(config, TOKEN, transport=transport, win32=FakeWin32())
    runtime = Runtime(client, now=lambda: NOW)

    runtime.run_once(NOW)  # 第一次 503，进队列
    assert client.status()["queue_size"] >= 1
    runtime.pause(None)
    runtime.handle_commands(["flush"])
    assert transport.sent, "flush 应真正发出请求"


def test_handle_commands_quit_sets_stop_event(tmp_path: Path) -> None:
    import threading

    config = _config(tmp_path)
    client = build_client(config, TOKEN, transport=FakeTransport(), win32=FakeWin32())
    runtime = Runtime(client, now=lambda: NOW)
    stop = threading.Event()
    assert runtime.handle_commands(["quit"], stop_event=stop) is True
    assert stop.is_set()


def test_handle_commands_ignores_unknown(tmp_path: Path) -> None:
    config = _config(tmp_path)
    client = build_client(config, TOKEN, transport=FakeTransport(), win32=FakeWin32())
    runtime = Runtime(client, now=lambda: NOW)
    assert runtime.handle_commands(["rm -rf", ""]) is False
    assert runtime.status()["local_pause"]["active"] is False


def test_run_polls_control_until_quit(tmp_path: Path) -> None:
    """主循环每 tick 取一次命令；收到 quit 就退出（不依赖托盘进程）。"""
    config = _config(tmp_path)
    client = build_client(config, TOKEN, transport=FakeTransport(), win32=FakeWin32())
    runtime = Runtime(client, now=lambda: NOW)
    fed: list[list[str]] = [["pause"], [], ["quit"]]

    def control() -> list[str]:
        return fed.pop(0) if fed else []

    runtime.run(tick_seconds=0, max_ticks=5, control=control)
    assert fed == []  # 第三轮就收到 quit 并退出，没有跑满 5 轮


def test_cli_control_writes_command_file(tmp_path: Path, capsys) -> None:
    """`presence_win control pause` 要真的写进控制文件（托盘菜单走的就是这条路）。"""
    from presence_win import control

    config = _write_cli_config(tmp_path / "config.yaml", tmp_path)
    assert main(["control", "pause", "--config", str(config)]) == 0
    assert "已发送" in capsys.readouterr().out
    assert control.drain(config) == ["pause"]


def test_cli_control_rejects_unknown_action(tmp_path: Path) -> None:
    config = _write_cli_config(tmp_path / "config.yaml", tmp_path)
    with pytest.raises(SystemExit):  # argparse 直接退出，别静默当成成功
        main(["control", "explode", "--config", str(config)])
