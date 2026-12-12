"""命令行入口：``init`` / ``run`` / ``status`` / ``autostart`` / ``config-gui``（参数式）。

- ``init``：写 ``%APPDATA%\\presence\\config.yaml``（0600）；给了 ``--admin-token`` 就调
  ``POST {base}/api/v1/admin/devices`` 自动建设备并拿到 Token，否则用 ``--device-id`` +
  粘贴的 ``--token``。Token 一律进系统凭据库，**绝不写进 yaml**。
- ``run``：加载配置与凭据后进入主循环；``--once`` 跑一轮就退出。
- ``status``：打印 ``PresenceClient.status()`` 的 JSON（输出中不含 Token）。
- ``config-gui``：打开键盘接入配置窗口（只改 keyboard 段与 modules.keyboard）。
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from presence_client_core.config import ClientConfig, ConfigError
from presence_client_core.logging import configure_logging
from presence_client_core.queue import UploadQueue

from . import control as local_control
from .autostart import disable as autostart_disable
from .autostart import enable as autostart_enable
from .autostart import status as autostart_status
from .credentials import CredentialStore, get_store
from .desktop import client_collecting, ensure_tray, spawn_config_gui, stop_tray
from .gui import main as gui_main
from .runtime import Runtime, build_client
from .tray import build_tray

HttpPost = Callable[[str, dict[str, Any], dict[str, str], float], tuple[int, dict[str, Any]]]

DEVICE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def default_config_path() -> Path:
    """默认配置路径：``%APPDATA%\\presence\\config.yaml``。"""
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "presence" / "config.yaml"
    return Path.home() / ".presence" / "config.yaml"


def render_config(base_url: str, device_id: str) -> str:
    """生成初始配置文本（不含任何 Token）。"""
    return f"""# presence Windows 客户端配置（由 init 生成，**不含 Token**）
# Token 存系统凭据库（目标名 presence:{device_id}），失败时回退 %APPDATA%\\presence\\token。

server:
  base_url: {base_url}
  device_id: {device_id}
  token_file: null   # 兼容占位：Token 不写进本文件
  verify_tls: true
  timeout_seconds: 8

# 采集间隔 10 秒：锁屏后 ≤10 秒上报 screen_locked=true（docs/09 §10）。
collect_interval_seconds: 10
heartbeat_seconds: 30
log_level: info

modules:
  cpu: true
  memory: true
  disk: false
  gpu: false
  foreground: true
  screen_lock: true
  network: true
  last_input: true
  uptime: true
  keyboard: false

queue:
  path: '%APPDATA%\\presence\\queue.db'
  max_items: 2880
  max_backfill: 200

app_map:
  Code.exe:
    display: VS Code
    category: work
  WeChat.exe:
    display: 微信
    category: chat

hidden_apps:
  - ShellExperienceHost.exe
  - StartMenuExperienceHost.exe
  - SearchHost.exe
  - LockApp.exe

default_category: other
show_unmapped_name: false
# 窗口标题：默认不读。置 true 后会读取前台窗口标题，经本地清洗（黑名单/去路径/截断 40 字）
# 后再上报，服务端还要 public_options.show_window_title 打开才对外展示（docs/08 §4）。
show_window_title: false

keyboard:
  enabled: false
  # 累计计数来源（docs/11 §2）：keystats = 只读 KeyStats 数据；http = 本地回环接收端。
  # keystats 支持两种发行版：v1.0.2 的 <安装目录>/Data/key-stats.db，或 demo 版的 daily_stats.json。
  source: keystats
  source_path: '%LOCALAPPDATA%\\KeyStats\\daily_stats.json'
  # 一分钟内累计敲击 ≥ 该值即判定为「活跃」（默认 50）。
  active_threshold_per_minute: 50
  # 活跃判定的统计窗口（秒），最小 60。
  active_window_seconds: 60
"""


def admin_devices_url(base_url: str) -> str:
    """设备创建接口：``base_url`` 已含 ``/api/v1`` 时直接拼 ``/admin/devices``。"""
    base = base_url.rstrip("/")
    if base.endswith("/api/v1"):
        return f"{base}/admin/devices"
    return f"{base}/api/v1/admin/devices"


def post_json(
    url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
) -> tuple[int, dict[str, Any]]:
    """init 用的标准库 HTTP POST；返回 ``(状态码, 解析后的 JSON)``，失败状态码为 0。"""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(  # noqa: S310 - URL 来自用户显式传入的 --base-url
        url,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return int(response.status), _decode_json(response.read(65536))
    except urllib.error.HTTPError as error:
        return int(error.code), _decode_json(error.read(65536))
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, {}


def _decode_json(raw: bytes) -> dict[str, Any]:
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_config(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    # Windows 上权限位尽力而为，失败不影响功能。
    with contextlib.suppress(OSError):
        os.chmod(path, 0o600)


def _load_config(path_value: str | None) -> ClientConfig:
    path = Path(path_value) if path_value else default_config_path()
    try:
        return ClientConfig.load(path)
    except FileNotFoundError:
        raise ConfigError(f"配置文件不存在：{path}，请先运行 init") from None


# --------------------------------------------------------------------- init
def cmd_init(args: argparse.Namespace, *, store: CredentialStore, http_post: HttpPost) -> int:
    base_url = (args.base_url or "").rstrip("/")
    if not base_url:
        print("缺少 --base-url（例如 https://presence.example.com/api/v1）", file=sys.stderr)
        return 2

    token: str | None = None
    device_id: str | None = args.device_id
    if args.admin_token:
        if not args.slug:
            print("使用 --admin-token 时必须提供 --slug", file=sys.stderr)
            return 2
        status, data = http_post(
            admin_devices_url(base_url),
            {
                "slug": args.slug,
                "display_name": args.display_name or args.slug,
                "kind": "desktop",
                "platform": "windows",
            },
            {"Authorization": f"Bearer {args.admin_token}"},
            15.0,
        )
        if status not in (200, 201):
            print(f"创建设备失败：HTTP {status or '无响应'}", file=sys.stderr)
            return 1
        device = data.get("device") if isinstance(data.get("device"), dict) else {}
        device_id = str(device.get("id") or "") or None
        token = data.get("token") if isinstance(data.get("token"), str) else None
        if not device_id or not token:
            print("创建设备失败：响应缺少 device.id 或 token", file=sys.stderr)
            return 1
    elif not device_id:
        print("缺少 --device-id（或改用 --admin-token 自动创建设备）", file=sys.stderr)
        return 2

    if not DEVICE_ID_PATTERN.match(device_id):
        print("device_id 含非法字符（只允许字母数字与 _ -）", file=sys.stderr)
        return 2

    if token is None:
        # 粘贴的 --token 优先；否则复用凭据库里已有的 Token。
        token = getattr(args, "token", None) or store.load(device_id)
    if token:
        store.save(device_id, token)  # Token 只进凭据库，绝不写 yaml
        print("Token 已写入系统凭据库（配置文件中不含 Token）")
    else:
        print(
            "警告：未提供 --token，凭据库中也没有该设备的 Token；"
            "之后可用 credentials API 或重新 init 写入",
            file=sys.stderr,
        )

    config_path = Path(args.config) if args.config else default_config_path()
    _write_config(config_path, render_config(base_url, device_id))
    print(f"配置已写入 {config_path}")
    return 0


# ---------------------------------------------------------------------- run
def cmd_run(args: argparse.Namespace, *, store: CredentialStore, transport: Any | None) -> int:
    try:
        config = _load_config(args.config)
    except ConfigError as error:
        print(f"配置非法：{error}", file=sys.stderr)
        return 2
    token = store.load(config.server.device_id)
    if not token:
        print(
            f"未找到设备 {config.server.device_id} 的 Token，请先运行 init",
            file=sys.stderr,
        )
        return 2

    logger = configure_logging(config.log_level)
    client = build_client(config, token, transport=transport, logger=logger)
    runtime = Runtime(client, logger=logger)
    if args.once:
        runtime.run_once()
        runtime.shutdown(send_offline=False)
        print("已完成一轮采集与上报")
        return 0

    config_path = Path(args.config) if args.config else default_config_path()
    stop_event = threading.Event()
    # 托盘：优先 .NET（不依赖 pystray，受限会话里也能起来）；失败才退回 pystray。
    if not ensure_tray(config_path, collecting=True):
        logger.warning("托盘启动失败，尝试备用实现（pystray）")
        build_tray(runtime, stop_event=stop_event, config_path=config_path, logger=logger)
    try:
        runtime.run(
            stop_event=stop_event,
            tick_seconds=1.0,
            control=lambda: local_control.drain(config_path),
        )
    finally:
        # 采集停了就不要再留一个写着「后台采集中」的图标。
        stop_tray(config_path)
    return 0


# ------------------------------------------------------------------- status
def cmd_status(args: argparse.Namespace, *, store: CredentialStore, transport: Any | None) -> int:
    try:
        config = _load_config(args.config)
    except ConfigError as error:
        print(f"配置非法：{error}", file=sys.stderr)
        return 2
    token = store.load(config.server.device_id) or ""
    queue = UploadQueue(config.queue.path, config.queue.max_items)
    try:
        # status 只读本地状态：不 flush、不启动键盘监听，因此不会产生网络请求。
        client = build_client(
            config, token, queue=queue, transport=transport, with_keyboard=False
        )
        payload = client.status()
    finally:
        queue.close()
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


# ---------------------------------------------------------------- autostart
def cmd_autostart(args: argparse.Namespace) -> int:
    if args.action == "enable":
        path = autostart_enable()
        print(f"已写入启动脚本：{path}")
        return 0
    if args.action == "disable":
        removed = autostart_disable()
        print("已移除启动脚本" if removed else "启动脚本不存在")
        return 0
    print("开机自启：已启用" if autostart_status() else "开机自启：未启用")
    return 0


# ---------------------------------------------------------------- config-gui
def cmd_config_gui(args: argparse.Namespace) -> int:
    """打开客户端配置窗口。

    ``--detach``：用 ``pythonw`` 另起一个无控制台的进程后立即返回——
    适合从命令行/快捷方式启动「不想留一个黑框」的场景。窗口关闭时会自动拉起托盘。
    不加 ``--detach`` 时阻塞到窗口关闭，退出码与 ``gui.main`` 一致（0 成功 / 2 环境不支持）。
    """
    config_path = Path(args.config) if args.config else default_config_path()
    if getattr(args, "detach", False):
        if not spawn_config_gui(config_path):
            print("启动图形界面失败：找不到可用的 pythonw.exe", file=sys.stderr)
            return 2
        return 0
    return gui_main(config_path)


# ------------------------------------------------------------------ control
def cmd_control(args: argparse.Namespace) -> int:
    """向正在运行的采集进程发本地命令（托盘菜单走的就是这条路径）。"""
    config_path = Path(args.config) if args.config else default_config_path()
    if not local_control.send(args.action, config_path):
        print(f"命令发送失败：{args.action}", file=sys.stderr)
        return 1
    print(f"已发送：{args.action}")
    return 0


# -------------------------------------------------------------------- tray
def cmd_tray(args: argparse.Namespace) -> int:
    """只启动托盘图标（不开配置窗口），用于手动把托盘找回来。"""
    config_path = Path(args.config) if args.config else default_config_path()
    collecting = client_collecting()
    if not ensure_tray(config_path, collecting=collecting):
        print("启动托盘失败：PowerShell 不可用？", file=sys.stderr)
        return 1
    print("托盘已启动（后台采集中）" if collecting else "托盘已启动（采集未运行）")
    return 0


# -------------------------------------------------------------------- 主入口
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="presence-client",
        description="自部署个人状态页 · Windows 客户端",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="<command>")

    init_parser = subparsers.add_parser("init", help="生成配置并保存 Token（参数式，无交互）")
    # argparse 会对 help 串做 % 格式化，因此字面量 %APPDATA% 必须写成 %%APPDATA%%。
    init_parser.add_argument(
        "--config", help="配置文件路径（默认 %%APPDATA%%\\presence\\config.yaml）"
    )
    init_parser.add_argument("--base-url", help="服务端地址，如 https://presence.example.com/api/v1")
    init_parser.add_argument("--device-id", help="已有设备 id（与 --admin-token 二选一）")
    init_parser.add_argument("--slug", help="设备 slug（使用 --admin-token 时必填）")
    init_parser.add_argument("--display-name", help="设备显示名（默认取 slug）")
    init_parser.add_argument("--admin-token", help="管理员 Token：提供后自动创建设备")
    init_parser.add_argument("--token", help="已有设备 Token（粘贴，只写入凭据库）")

    run_parser = subparsers.add_parser("run", help="启动采集与上报主循环")
    run_parser.add_argument("--config", help="配置文件路径")
    run_parser.add_argument("--once", action="store_true", help="只跑一轮就退出")

    status_parser = subparsers.add_parser("status", help="打印本地状态 JSON（不含 Token）")
    status_parser.add_argument("--config", help="配置文件路径")

    gui_parser = subparsers.add_parser(
        "config-gui", help="打开客户端配置窗口（图形界面，tkinter）"
    )
    gui_parser.add_argument("--config", help="配置文件路径（默认与 run / status 相同）")
    gui_parser.add_argument(
        "--detach",
        action="store_true",
        help="用 pythonw 另起无控制台进程后立即返回（关闭窗口时会自动拉起托盘）",
    )

    control_parser = subparsers.add_parser(
        "control", help="向运行中的采集进程发命令：pause / resume / flush / quit"
    )
    # 注意：位置参数不能叫 command——与子命令名同 dest 会互相覆盖（踩过）。
    control_parser.add_argument("action", choices=list(local_control.COMMANDS))
    control_parser.add_argument("--config", help="配置文件路径（默认与 run / status 相同）")

    tray_parser = subparsers.add_parser("tray", help="启动托盘图标（.NET，无控制台）")
    tray_parser.add_argument("--config", help="配置文件路径（默认与 run / status 相同）")

    autostart_parser = subparsers.add_parser("autostart", help="管理开机自启（启动文件夹）")
    autostart_parser.add_argument(
        "action", choices=["enable", "disable", "status"], help="启用 / 禁用 / 查询"
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    store: CredentialStore | None = None,
    http_post: HttpPost | None = None,
    transport: Any | None = None,
) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.command is None:
        parser.print_help()
        return 2
    resolved_store = store or get_store()
    if args.command == "init":
        return cmd_init(args, store=resolved_store, http_post=http_post or post_json)
    if args.command == "run":
        return cmd_run(args, store=resolved_store, transport=transport)
    if args.command == "status":
        return cmd_status(args, store=resolved_store, transport=transport)
    if args.command == "autostart":
        return cmd_autostart(args)
    if args.command == "config-gui":
        return cmd_config_gui(args)
    if args.command == "tray":
        return cmd_tray(args)
    if args.command == "control":
        return cmd_control(args)
    parser.error(f"未知命令：{args.command}")
    return 2
