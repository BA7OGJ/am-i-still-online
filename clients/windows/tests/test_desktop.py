"""桌面集成（.NET 托盘 / 无控制台启动 / 关闭窗口后的通知）的单元测试。

不真的弹托盘、不起进程：所有副作用都注入假的 ``popen`` / ``run``。
"""

from __future__ import annotations

import subprocess
import sys

from presence_win import desktop

# ------------------------------------------------------------------ 脚本内容


def test_tray_script_has_menu_and_notification() -> None:
    script = desktop.build_tray_script(config_path=r"C:\cfg\config.yaml", collecting=True)
    for text in (
        desktop.MENU_OPEN_CONFIG,
        desktop.MENU_STATUS,
        desktop.MENU_QUIT,
        desktop.NOTIFY_COLLECTING,
        "NotifyIcon",
        "ShowBalloonTip",
    ):
        assert text in script
    # 正在采集时不该出现「启动采集」（文案必须与真实状态一致）
    assert desktop.MENU_START_COLLECT not in script


def test_tray_script_idle_state_offers_start_collect() -> None:
    script = desktop.build_tray_script(config_path="C:/cfg/config.yaml", collecting=False)
    assert desktop.MENU_START_COLLECT in script
    assert desktop.NOTIFY_IDLE in script
    assert "presence_win','run'" in script


def test_tray_script_uses_pythonw_for_windows() -> None:
    """打开的窗口必须走 pythonw（否则每次点托盘都闪一个黑框）。"""
    script = desktop.build_tray_script(config_path="C:/cfg/config.yaml", collecting=True)
    assert "pythonw" in script.lower()
    assert "'presence_win','config-gui'" in script


def test_tray_script_escapes_single_quotes_in_path() -> None:
    script = desktop.build_tray_script(config_path="C:/it's/config.yaml", collecting=True)
    assert "C:/it''s/config.yaml" in script


def test_tray_script_custom_notification_text() -> None:
    script = desktop.build_tray_script(
        config_path="C:/cfg.yaml", collecting=True, notify_text="自定义提示"
    )
    assert "自定义提示" in script
    assert desktop.NOTIFY_COLLECTING not in script


# ------------------------------------------------------------------ 路径


def test_pythonw_prefers_pythonw_next_to_interpreter(monkeypatch, tmp_path) -> None:
    fake_python = tmp_path / "python.exe"
    fake_python.write_text("", encoding="utf-8")
    (tmp_path / "pythonw.exe").write_text("", encoding="utf-8")
    monkeypatch.setattr(sys, "executable", str(fake_python))
    assert desktop.pythonw_executable().name == "pythonw.exe"


def test_pythonw_falls_back_to_python(monkeypatch, tmp_path) -> None:
    fake_python = tmp_path / "python.exe"
    fake_python.write_text("", encoding="utf-8")
    monkeypatch.setattr(sys, "executable", str(fake_python))
    assert desktop.pythonw_executable() == fake_python


def test_tray_script_path_lives_under_localappdata(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert desktop.tray_script_path() == tmp_path / "presence" / "tray.ps1"


# ------------------------------------------------------------------ 启动托盘


class _FakePopen:
    def __init__(self, argv, **kwargs):
        self.argv = argv
        self.kwargs = kwargs
        self.returncode = None

    def poll(self):
        return self.returncode


def test_launch_tray_writes_script_and_spawns_hidden_powershell(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    calls: list[_FakePopen] = []

    def fake_popen(argv, **kwargs):
        calls.append(_FakePopen(argv, **kwargs))
        return calls[-1]

    process = desktop.launch_tray(
        tmp_path / "config.yaml", collecting=True, popen=fake_popen
    )
    assert process is not None
    script = (tmp_path / "presence" / "tray.ps1").read_text(encoding="utf-8-sig")
    assert "NotifyIcon" in script
    argv = calls[0].argv
    assert argv[0] == "powershell.exe"
    assert "-WindowStyle" in argv and "Hidden" in argv
    assert calls[0].kwargs["creationflags"] == desktop.CREATE_NO_WINDOW
    # 不继承任何标准流，避免控制台窗口
    assert calls[0].kwargs["stdout"] is subprocess.DEVNULL


def test_launch_tray_returns_none_when_powershell_missing(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    def boom(*args, **kwargs):
        raise FileNotFoundError("no powershell")

    assert desktop.launch_tray(tmp_path / "c.yaml", collecting=True, popen=boom) is None


# ------------------------------------------------------------------ 状态探测


def test_client_collecting_true_when_process_count_positive() -> None:
    class Result:
        stdout = "2\n"

    assert desktop.client_collecting(run=lambda *a, **k: Result()) is True


def test_client_collecting_false_on_zero() -> None:
    class Result:
        stdout = "0\n"

    assert desktop.client_collecting(run=lambda *a, **k: Result()) is False


def test_client_collecting_false_when_query_fails() -> None:
    def boom(*args, **kwargs):
        raise OSError("powershell 不可用")

    assert desktop.client_collecting(run=boom) is False


def test_client_collecting_false_on_garbage_output() -> None:
    class Result:
        stdout = "Get-CimInstance : 拒绝访问\n"

    assert desktop.client_collecting(run=lambda *a, **k: Result()) is False


# ------------------------------------------------------------------ 关窗收尾


def test_on_window_closed_launches_tray_with_detected_state(tmp_path) -> None:
    seen: dict[str, object] = {}

    def fake_launch(config_path, *, collecting, notify_text=None):
        seen["config"] = config_path
        seen["collecting"] = collecting
        return object()

    assert (
        desktop.on_window_closed(
            tmp_path / "c.yaml", launch=fake_launch, detect=lambda: True
        )
        is True
    )
    assert seen["collecting"] is True


def test_on_window_closed_reports_failure(tmp_path) -> None:
    assert (
        desktop.on_window_closed(
            tmp_path / "c.yaml", launch=lambda *a, **k: None, detect=lambda: False
        )
        is False
    )


def test_on_window_closed_explicit_collecting_overrides_detection(tmp_path) -> None:
    seen: dict[str, object] = {}

    def fake_launch(config_path, *, collecting, notify_text=None):
        seen["collecting"] = collecting
        return object()

    desktop.on_window_closed(
        tmp_path / "c.yaml", collecting=False, launch=fake_launch, detect=lambda: True
    )
    assert seen["collecting"] is False


# ------------------------------------------------------------------ 无控制台启动


def test_spawn_config_gui_uses_pythonw_and_hidden_flags() -> None:
    calls: list[dict] = []

    def fake_popen(argv, **kwargs):
        calls.append({"argv": argv, **kwargs})
        return _FakePopen(argv, **kwargs)

    assert desktop.spawn_config_gui("C:/cfg.yaml", popen=fake_popen) is True
    assert calls[0]["argv"][-3:] == ["config-gui", "--config", "C:/cfg.yaml"]
    assert "pythonw" in str(calls[0]["argv"][0]).lower()
    assert calls[0]["creationflags"] == desktop.CREATE_NO_WINDOW


def test_spawn_client_uses_pythonw() -> None:
    calls: list[dict] = []

    def fake_popen(argv, **kwargs):
        calls.append({"argv": argv, **kwargs})
        return _FakePopen(argv, **kwargs)

    assert desktop.spawn_client("C:/cfg.yaml", popen=fake_popen) is True
    assert calls[0]["argv"][-3:] == ["run", "--config", "C:/cfg.yaml"]


def test_spawn_returns_false_on_error() -> None:
    def boom(*args, **kwargs):
        raise OSError("failed")

    assert desktop.spawn_config_gui("C:/cfg.yaml", popen=boom) is False
    assert desktop.spawn_client("C:/cfg.yaml", popen=boom) is False


def test_child_env_includes_package_root() -> None:
    env = desktop.child_env()
    parts = env["PYTHONPATH"].split(__import__("os").pathsep)
    assert any(p.endswith("windows") for p in parts)


# ------------------------------------------------------------------ 子进程日志


def test_child_log_handles_write_to_config_dir(monkeypatch, tmp_path) -> None:
    """受限环境里 APPDATA 不可写时，日志要落在配置文件旁边而不是被丢掉。"""
    # 用一个「文件」当 APPDATA，mkdir 必然失败（这才是不可写的真实形态）
    blocker = tmp_path / "blocked"
    blocker.write_text("not a directory", encoding="utf-8")
    monkeypatch.setenv("APPDATA", str(blocker))
    monkeypatch.setenv("LOCALAPPDATA", str(blocker))
    config = tmp_path / "cfg" / "config.yaml"
    config.parent.mkdir(parents=True)
    config.write_text("server: {}\n", encoding="utf-8")
    handles = desktop._child_log_handles(config, "client.log")
    stream = handles["stdout"]
    assert stream is not subprocess.DEVNULL
    stream.write("hello\n")
    stream.close()
    assert "hello" in (config.parent / "client.log").read_text(encoding="utf-8")
    assert handles["stderr"] == subprocess.STDOUT


def test_child_log_handles_truncate_when_too_large(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    log = tmp_path / "presence" / "client.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("x" * (3 * 1024 * 1024), encoding="utf-8")
    handles = desktop._child_log_handles(None, "client.log")
    handles["stdout"].close()
    assert log.stat().st_size == 0  # 超限后截断重开


# ------------------------------------------------------------------ 单实例与控制菜单


def test_tray_script_has_control_menu_when_collecting() -> None:
    script = desktop.build_tray_script(config_path="C:/c.yaml", collecting=True)
    for label in (desktop.MENU_PAUSE, desktop.MENU_FLUSH, desktop.MENU_STOP_COLLECT):
        assert label in script
    assert "'-m','presence_win','control'" in script
    assert "'pause'" in script and "'quit'" in script


def test_tray_script_has_no_control_menu_when_idle() -> None:
    script = desktop.build_tray_script(config_path="C:/c.yaml", collecting=False)
    assert desktop.MENU_PAUSE not in script
    assert desktop.MENU_STOP_COLLECT not in script


def test_tray_script_is_single_instance() -> None:
    script = desktop.build_tray_script(config_path="C:/c.yaml", collecting=True)
    assert "presence-tray-icon" in script
    assert "WaitOne" in script
    assert "exit 0" in script


def test_tray_script_writes_and_removes_pid_file() -> None:
    script = desktop.build_tray_script(config_path="C:/c.yaml", collecting=True)
    assert "Set-Content -Path $pidFile" in script
    assert "Remove-Item -Path $pidFile" in script


def test_tray_running_false_without_pid_file(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    pid_path = tmp_path / "presence" / "tray.pid"
    pid_path.parent.mkdir(parents=True, exist_ok=True)
    if pid_path.exists():
        pid_path.unlink()
    assert desktop.tray_running(tmp_path / "config.yaml") is False


def test_tray_running_true_when_pid_alive(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    pid_path = tmp_path / "presence" / "tray.pid"
    pid_path.parent.mkdir(parents=True, exist_ok=True)
    pid_path.write_text("12345", encoding="ascii")
    monkeypatch.setattr(desktop, "_pid_alive", lambda pid: pid == 12345)
    assert desktop.tray_running(tmp_path / "config.yaml") is True
    monkeypatch.setattr(desktop, "_pid_alive", lambda pid: False)
    assert desktop.tray_running(tmp_path / "config.yaml") is False


def test_ensure_tray_skips_when_already_running(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(desktop, "tray_running", lambda *a, **k: True)
    called: list[int] = []
    ok = desktop.ensure_tray(
        tmp_path / "c.yaml", collecting=True, popen=lambda *a, **k: called.append(1)
    )
    assert ok is True
    assert called == []  # 已有托盘就不再起第二个


def test_ensure_tray_launches_when_missing(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(desktop, "tray_running", lambda *a, **k: False)
    monkeypatch.setattr(desktop, "launch_tray", lambda *a, **k: object())
    assert desktop.ensure_tray(tmp_path / "c.yaml", collecting=True) is True


def test_stop_tray_removes_stale_pid_file(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    pid_path = tmp_path / "presence" / "tray.pid"
    pid_path.parent.mkdir(parents=True, exist_ok=True)
    pid_path.write_text("999999", encoding="ascii")
    monkeypatch.setattr(desktop, "_pid_alive", lambda pid: False)
    assert desktop.stop_tray(tmp_path / "c.yaml") is False
    assert not pid_path.exists()
