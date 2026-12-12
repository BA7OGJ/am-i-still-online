"""桌面集成：无控制台启动 GUI、.NET 托盘图标与原生通知。

为什么用 .NET（而不是 pystray）：所有者明确要求「托盘与通知可以直接调 .NET」。
这里用 PowerShell + ``System.Windows.Forms.NotifyIcon``：
- 不新增任何 Python 依赖；
- 托盘与气泡通知都是 Windows 原生实现（Win10/11 上气泡会以系统通知形式出现）；
- 托盘跑在**独立进程**里，关闭配置窗口不影响它，采集进程也不受影响。

所有进程都用 ``CREATE_NO_WINDOW``/``-WindowStyle Hidden`` 启动，不会闪黑框。
"""

# ruff: noqa: E501 —— 内嵌的 PowerShell 脚本行天生很长，按行折开会破坏可读性与照抄可用性。
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

CREATE_NO_WINDOW = 0x08000000  # subprocess.CREATE_NO_WINDOW（Windows）

# 托盘菜单里的文案集中在这里，测试直接断言这些常量。
MENU_OPEN_CONFIG = "打开配置"
MENU_STATUS = "查看状态"
MENU_START_COLLECT = "启动采集"
MENU_QUIT = "退出托盘"
TRAY_TITLE = "presence"
NOTIFY_COLLECTING = "正在后台采集键盘与系统状态；右键托盘图标可打开配置或退出。"
NOTIFY_IDLE = "采集没有运行：在托盘菜单里选择「启动采集」即可开始。"

Popen = Callable[..., subprocess.Popen]


# ------------------------------------------------------------------ 路径与解释器


def pythonw_executable() -> Path:
    """与当前解释器同目录的 ``pythonw.exe``（无控制台）。找不到就退回 ``python.exe``。"""
    candidate = Path(sys.executable).with_name("pythonw.exe")
    return candidate if candidate.exists() else Path(sys.executable)


def _package_root() -> Path:
    """``presence_win`` 的上一级（可以是 *releases* 目录，也可以是仓库的 clients/windows）。"""
    return Path(__file__).resolve().parent.parent


def child_env() -> dict[str, str]:
    """给子进程的环境：把共享核心放进 PYTHONPATH，子进程才能 ``-m presence_win``。

    venv 里不一定安装了 ``presence-client-core``（当前靠 PYTHONPATH），
    所以这里显式补上；已经在环境里的 PYTHONPATH 会保留在前面。
    """
    env = dict(os.environ)
    try:
        import presence_client_core  # noqa: PLC0415 - 延迟导入，便于无 core 时给出清晰错误

        core_dir = str(Path(presence_client_core.__file__).resolve().parent.parent)
    except Exception:  # noqa: BLE001 - 拿不到就不加，子进程会自己报导入错误
        core_dir = ""
    parts = [str(_package_root())]
    if core_dir:
        parts.append(core_dir)
    existing = env.get("PYTHONPATH")
    if existing:
        parts.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    return env


def _writable_dir(candidates: list[Path]) -> Path | None:
    """返回第一个真正可写的目录（写入探测通过才算），全不可写时返回 None。

    受限环境（沙箱、只读用户配置）里 ``%LOCALAPPDATA%`` 可能不可写；
    只拼路径而不探测的话，托盘会静默失效。
    """
    for candidate in candidates:
        probe = candidate / ".write-probe"
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return candidate
        except OSError:
            continue
    return None


def tray_script_path(config_path: str | Path | None = None) -> Path:
    """托盘脚本落盘位置。

    顺序：``%LOCALAPPDATA%\\presence`` → ``%APPDATA%\\presence`` → **配置文件所在目录**
    （客户端本来就在那里写），最后才是临时目录与家目录。
    每一项都做真实写入探测，不可写就跳过——受限环境里 ``%LOCALAPPDATA%`` 常常写不进去。
    """
    candidates: list[Path] = []
    for env_name in ("LOCALAPPDATA", "APPDATA"):
        base = os.environ.get(env_name)
        if base:
            candidates.append(Path(base) / "presence")
    if config_path is not None:
        candidates.append(Path(config_path).resolve().parent)
    candidates.append(Path(tempfile.gettempdir()) / "presence-tray")
    candidates.append(Path.home() / ".presence")
    chosen = _writable_dir(candidates)
    if chosen is None:
        return candidates[0] / "tray.ps1"  # 全不可写：交给 launch_tray 走失败分支
    return chosen / "tray.ps1"


def _log_dir(config_path: str | Path | None = None) -> Path | None:
    """子进程日志目录：优先 ``%APPDATA%\\presence``，回退配置文件目录。

    后台进程如果把 stdout/stderr 丢给 DEVNULL，出问题时**完全没法排查**
    （本机就踩过：客户端启动时后端刚好挂了，队列涨到 138 条却看不到任何日志）。
    """
    candidates: list[Path] = []
    for env_name in ("APPDATA", "LOCALAPPDATA"):
        base = os.environ.get(env_name)
        if base:
            candidates.append(Path(base) / "presence")
    if config_path is not None:
        candidates.append(Path(config_path).resolve().parent)
    return _writable_dir(candidates)


def _child_log_handles(config_path: str | Path | None, name: str) -> dict[str, Any]:
    """为子进程准备 ``(stdout, stderr)`` 日志句柄；拿不到目录时退回 DEVNULL。

    超过 2 MB 就截断重开，避免后台日志无限增长。
    """
    directory = _log_dir(config_path)
    if directory is None:
        return {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    path = directory / name
    try:
        if path.exists() and path.stat().st_size > 2 * 1024 * 1024:
            path.unlink()
        handle = path.open("a", encoding="utf-8")
    except OSError:
        return {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    return {"stdout": handle, "stderr": subprocess.STDOUT}


def _ps_quote(text: str) -> str:
    """PowerShell 单引号字符串转义（'' 表示一个 '）。"""
    return "'" + str(text).replace("'", "''") + "'"


# ------------------------------------------------------------------ 托盘脚本


def build_tray_script(
    *,
    config_path: str | Path,
    collecting: bool,
    notify_text: str | None = None,
) -> str:
    """生成托盘用的 PowerShell 脚本（纯函数，便于测试与人工排查）。

    ``collecting`` 决定托盘提示与是否提供「启动采集」菜单项——
    界面文案必须与真实状态一致，不能假装在采集。
    """
    pythonw = pythonw_executable()
    python = Path(sys.executable)
    cfg = str(config_path)
    tip = f"{TRAY_TITLE} · 后台采集中" if collecting else f"{TRAY_TITLE} · 采集未运行"
    balloon = notify_text if notify_text is not None else (
        NOTIFY_COLLECTING if collecting else NOTIFY_IDLE
    )
    start_item = (
        ""
        if collecting
        else f"""
$start = $menu.Items.Add({_ps_quote(MENU_START_COLLECT)})
$start.add_Click({{
  Start-Process -FilePath {_ps_quote(str(pythonw))} -ArgumentList @('-m','presence_win','run','--config',{_ps_quote(cfg)}) -WindowStyle Hidden
}})
"""
    )
    return f"""# 由 presence_win.desktop 生成，请勿手改（改了会被下次启动覆盖）。
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$notify = New-Object System.Windows.Forms.NotifyIcon
$notify.Icon = [System.Drawing.SystemIcons]::Application
$notify.Text = {_ps_quote(tip)}
$notify.Visible = $true

$menu = New-Object System.Windows.Forms.ContextMenuStrip
$open = $menu.Items.Add({_ps_quote(MENU_OPEN_CONFIG)})
$open.add_Click({{
  Start-Process -FilePath {_ps_quote(str(pythonw))} -ArgumentList @('-m','presence_win','config-gui','--config',{_ps_quote(cfg)}) -WindowStyle Hidden
}})
$status = $menu.Items.Add({_ps_quote(MENU_STATUS)})
$status.add_Click({{
  $tmp = Join-Path $env:TEMP ('presence-status-' + [guid]::NewGuid().ToString('N') + '.json')
  try {{
    Start-Process -FilePath {_ps_quote(str(python))} -ArgumentList @('-m','presence_win','status','--config',{_ps_quote(cfg)}) -WindowStyle Hidden -RedirectStandardOutput $tmp -Wait
    $s = Get-Content -Raw -Path $tmp | ConvertFrom-Json
    $queued = if ($null -ne $s.queue_size) {{ $s.queue_size }} else {{ 0 }}
    $auth = if ($s.auth_failed) {{ '鉴权失败' }} else {{ '鉴权正常' }}
    $text = "设备 $($s.device_id) · 队列 $queued 条 · $auth"
  }} catch {{
    $text = '状态读取失败（可在命令行运行 presence_win status 查看）'
  }}
  Remove-Item $tmp -ErrorAction SilentlyContinue
  $notify.ShowBalloonTip(5000, {_ps_quote(TRAY_TITLE + ' 状态')}, $text, [System.Windows.Forms.ToolTipIcon]::Info)
}})
$menu.Items.Add('-') | Out-Null
{start_item}$quit = $menu.Items.Add({_ps_quote(MENU_QUIT)})
$quit.add_Click({{
  $notify.Visible = $false
  $notify.Dispose()
  [System.Windows.Forms.Application]::Exit()
}})
$notify.ContextMenuStrip = $menu
$notify.add_MouseDoubleClick({{
  Start-Process -FilePath {_ps_quote(str(pythonw))} -ArgumentList @('-m','presence_win','config-gui','--config',{_ps_quote(cfg)}) -WindowStyle Hidden
}})

# 关闭窗口后给一次原生通知：说明「还在后台采集」，避免用户以为关闭=停止。
$notify.ShowBalloonTip(6000, {_ps_quote(TRAY_TITLE)}, {_ps_quote(balloon)}, [System.Windows.Forms.ToolTipIcon]::Info)

# 用隐藏窗体跑消息循环，菜单与气泡才有事件泵；关闭托盘时退出循环。
$form = New-Object System.Windows.Forms.Form
$form.ShowInTaskbar = $false
$form.WindowState = [System.Windows.Forms.FormWindowState]::Minimized
$form.Opacity = 0
$form.add_FormClosing({{ $notify.Visible = $false; $notify.Dispose() }})
[System.Windows.Forms.Application]::Run($form)
"""


def launch_tray(
    config_path: str | Path,
    *,
    collecting: bool,
    notify_text: str | None = None,
    popen: Popen = subprocess.Popen,
) -> subprocess.Popen | None:
    """写出脚本并启动托盘进程（无窗口）。失败返回 ``None``，由调用方决定是否提示。"""
    script = build_tray_script(
        config_path=config_path, collecting=collecting, notify_text=notify_text
    )
    path = tray_script_path(config_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(script, encoding="utf-8-sig")  # 带 BOM，Windows PowerShell 5.1 才不会乱码
    except OSError:
        return None
    try:
        return popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-WindowStyle",
                "Hidden",
                "-File",
                str(path),
            ],
            creationflags=CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            env=child_env(),
        )
    except OSError:
        return None


# ------------------------------------------------------------------ 状态探测


def client_collecting(*, timeout: float = 12.0, run: Callable[..., Any] = subprocess.run) -> bool:
    """判断采集进程是否在跑（``presence_win run``）。

    用 WMI 查进程命令行；查询失败（无 PowerShell / 权限不足）时返回 ``False``，
    让界面说「未运行」而不是假装在采集。
    """
    command = (
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe' or Name='pythonw.exe'\" "
        "| Where-Object { $_.CommandLine -like '*presence_win run*' } "
        "| Measure-Object | Select-Object -ExpandProperty Count"
    )
    try:
        result = run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception:  # noqa: BLE001 - 探测失败一律当作「没在跑」
        return False
    output = (result.stdout or "").strip()
    try:
        return int(output) > 0
    except ValueError:
        return False


# ------------------------------------------------------------------ 启动子进程


def spawn_config_gui(config_path: str | Path, *, popen: Popen = subprocess.Popen) -> bool:
    """用 ``pythonw`` 打开配置窗口（无控制台）。"""
    try:
        popen(
            [
                str(pythonw_executable()),
                "-m",
                "presence_win",
                "config-gui",
                "--config",
                str(config_path),
            ],
            cwd=str(_package_root()),
            env=child_env(),
            creationflags=CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
            close_fds=True,
            **_child_log_handles(config_path, "gui.log"),
        )
        return True
    except OSError:
        return False


def spawn_client(config_path: str | Path, *, popen: Popen = subprocess.Popen) -> bool:
    """用 ``pythonw`` 启动采集主循环（无控制台）。"""
    try:
        popen(
            [
                str(pythonw_executable()),
                "-m",
                "presence_win",
                "run",
                "--config",
                str(config_path),
            ],
            cwd=str(_package_root()),
            env=child_env(),
            creationflags=CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
            close_fds=True,
            **_child_log_handles(config_path, "client.log"),
        )
        return True
    except OSError:
        return False


def on_window_closed(
    config_path: str | Path,
    *,
    collecting: bool | None = None,
    launch: Callable[..., subprocess.Popen | None] | None = None,
    detect: Callable[..., bool] | None = None,
) -> bool:
    """配置窗口关闭后的收尾：探测采集状态 → 弹原生通知 + 托盘图标。

    返回是否成功启动了托盘（False 时调用方可以给一行文字提示）。
    """
    is_collecting = detect() if detect is not None else client_collecting()
    if collecting is not None:
        is_collecting = collecting
    starter = launch or launch_tray
    return starter(config_path, collecting=is_collecting) is not None


def wait_for_tray(process: subprocess.Popen | None, *, timeout: float = 2.0) -> None:
    """给托盘一点启动时间（仅在需要「立即退出」的诊断场景里用）。"""
    if process is None:
        return
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and process.poll() is None:
        time.sleep(0.05)


__all__ = [
    "MENU_OPEN_CONFIG",
    "MENU_QUIT",
    "MENU_START_COLLECT",
    "MENU_STATUS",
    "NOTIFY_COLLECTING",
    "NOTIFY_IDLE",
    "build_tray_script",
    "child_env",
    "client_collecting",
    "launch_tray",
    "on_window_closed",
    "pythonw_executable",
    "spawn_client",
    "spawn_config_gui",
    "tray_script_path",
]
