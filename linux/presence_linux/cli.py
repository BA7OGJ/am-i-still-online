"""命令行入口：`init` / `run` / `status`（与 Windows 客户端保持一致的形状）。

- `init`：注册设备（可选 `--admin-token` 走管理 API）或使用粘贴 Token，
  **Token 一律进凭据库**（Secret Service 优先、0600 文件回退），绝不写进 YAML；
- `run`：加载配置 + 凭据 → 主循环（`--once` 只跑一轮）；
- `status`：打印 `PresenceClient.status()` 的 JSON，**不含 Token**。

采集范围收缩为四项状态（uptime / battery / mode / online），
挂起与关机信号由 `runtime.run` 统一处理，CLI 不再暴露前台适配器开关。
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import yaml
from presence_client_core.config import ClientConfig, ConfigError
from presence_client_core.logging import configure_logging

from . import credentials
from .runtime import build_client
from .runtime import run as run_client

PLATFORM = "linux"
DEFAULT_KIND = "laptop"
DEFAULT_TIMEOUT_SECONDS = 15.0
CONFIG_FILE_MODE = 0o600

#: 未设置 PRESENCE_HOME 时的队列位置（遵循 XDG state 目录习惯）。
DEFAULT_QUEUE_PATH = "~/.local/state/presence/queue.db"


def default_queue_path() -> str:
    """队列路径：设置 PRESENCE_HOME 时落在该目录内，避免多实例共用同一个队列。

    两个实例共用队列会导致「A 实例入队的条目被 B 实例发出去」——数据会挂到错误设备上，
    还会互相制造 `duplicate_seq`。默认行为（不设 PRESENCE_HOME）保持不变。
    """
    override = os.environ.get("PRESENCE_HOME")
    if override:
        return str(credentials.default_dir() / "queue.db")
    return DEFAULT_QUEUE_PATH


#: 生成配置时的模块开关：四项状态 + 最近输入时间。
EXAMPLE_MODULES: dict[str, bool] = {
    "uptime": True,
    "battery": True,
    "mode": True,
    "online": True,
    # 服务端靠它判定"正在使用/最近使用"；缺了它设备状态恒为 unknown。
    "last_input": True,
    "keyboard": False,
}


class CliError(RuntimeError):
    """面向用户的命令行错误（退出码 2）。"""


# --------------------------------------------------------------------------- 参数
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="presence-client",
        description="Presence Linux 客户端（采集 → 脱敏 → 上报）",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="生成配置并保存 Token 到凭据库")
    init_parser.add_argument("--config", help="配置文件路径（默认 ~/.config/presence/config.yaml）")
    init_parser.add_argument("--base-url", required=True, help="服务端 API 根地址（含 /api/v1）")
    init_parser.add_argument("--device-id", help="已有设备 ID（配合 --token 手动模式）")
    init_parser.add_argument("--slug", help="设备 slug（--admin-token 自动注册时使用）")
    init_parser.add_argument("--display-name", help="设备展示名")
    init_parser.add_argument("--admin-token", help="管理员 Token：自动注册设备并领取设备 Token")
    init_parser.add_argument("--token", help="粘贴的设备 Token（手动模式）")
    init_parser.add_argument(
        "--kind",
        choices=("laptop", "desktop", "other"),
        default=DEFAULT_KIND,
        help="设备类型（自动注册时上报）",
    )
    init_parser.add_argument(
        "--allow-private-http",
        action="store_true",
        help="允许对私有网段（10/8、172.16/12、192.168/16、100.64/10、IPv6 ULA）使用明文 http",
    )
    init_parser.add_argument("--force", action="store_true", help="覆盖已存在的配置文件")

    run_parser = subparsers.add_parser("run", help="启动采集上报主循环")
    run_parser.add_argument("--config", help="配置文件路径（默认 ~/.config/presence/config.yaml）")
    run_parser.add_argument("--once", action="store_true", help="只采集上报一轮后退出")
    run_parser.add_argument("--tick-seconds", type=float, default=1.0, help="主循环 tick 秒数")

    status_parser = subparsers.add_parser("status", help="打印本地运行状态 JSON（不含 Token）")
    status_parser.add_argument(
        "--config", help="配置文件路径（默认 ~/.config/presence/config.yaml）"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            return _cmd_init(args)
        if args.command == "run":
            return _cmd_run(args)
        if args.command == "status":
            return _cmd_status(args)
        parser.error(f"未知命令：{args.command}")  # pragma: no cover - argparse 已保证
    except (CliError, ConfigError, credentials.CredentialError, OSError, ValueError) as error:
        print(f"错误：{error}", file=sys.stderr)
        return 2
    except yaml.YAMLError as error:
        print(f"错误：配置 YAML 解析失败：{error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("已中断", file=sys.stderr)
        return 130
    return 2  # pragma: no cover - 理论上不可达


# --------------------------------------------------------------------------- init
def _cmd_init(args: argparse.Namespace) -> int:
    config_path = Path(args.config) if args.config else credentials.default_config_path()
    if config_path.exists() and not args.force:
        raise CliError(f"配置已存在：{config_path}（使用 --force 覆盖）")

    if args.admin_token:
        slug = args.slug or _default_slug()
        display_name = args.display_name or slug
        device_id, token = register_device(
            base_url=args.base_url,
            slug=slug,
            display_name=display_name,
            kind=args.kind,
            admin_token=args.admin_token,
        )
    else:
        if not args.device_id:
            raise CliError("手动模式需要 --device-id（或改用 --admin-token 自动注册）")
        if not args.token:
            raise CliError("手动模式需要 --token（Token 不会写进配置文件）")
        device_id, token = args.device_id, args.token.strip()
        if not token:
            raise CliError("Token 不能为空")

    backend = credentials.save_token(device_id, token)
    raw = build_config_mapping(
        base_url=args.base_url,
        device_id=device_id,
        allow_private_http=bool(args.allow_private_http),
    )
    # 先校验再落盘，避免写出 core 拒绝的配置。
    ClientConfig.from_mapping(raw)
    _write_config(config_path, raw)

    print(f"配置已写入：{config_path}（权限 0600）")
    print(f"Token 已保存到：{backend}（不会出现在配置文件里）")
    print("下一步：presence-client run")
    return 0


def build_config_mapping(
    *, base_url: str, device_id: str, allow_private_http: bool = False
) -> dict[str, Any]:
    """生成 init 落盘的配置（不含任何 Token 键）。"""
    server: dict[str, Any] = {
        "base_url": base_url.rstrip("/"),
        "device_id": device_id,
        "verify_tls": True,
        "timeout_seconds": 8,
    }
    if allow_private_http:
        server["allow_private_http"] = True
    return {
        "server": server,
        "heartbeat_seconds": 30,
        "collect_interval_seconds": 15,
        "log_level": "info",
        "modules": dict(EXAMPLE_MODULES),
        "queue": {
            "path": default_queue_path(),
            "max_items": 2880,
            "max_backfill": 200,
        },
        "keyboard": {"enabled": False},
    }


def _default_slug() -> str:
    """未给 slug 时用主机名生成合法 slug（小写字母/数字/连字符）。"""
    host = socket.gethostname().lower()
    cleaned = "".join(ch if (ch.isalnum() or ch == "-") else "-" for ch in host).strip("-")
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    return cleaned or "linux-pc"


def register_device(
    *,
    base_url: str,
    slug: str,
    display_name: str,
    kind: str,
    admin_token: str,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    opener: Any | None = None,
) -> tuple[str, str]:
    """调用管理 API 创建设备，返回 (device_id, 设备 Token)。"""
    base = base_url.rstrip("/")
    url = (
        f"{base}/admin/devices"
        if base.endswith("/api/v1")
        else f"{base}/api/v1/admin/devices"
    )
    body = json.dumps(
        {"slug": slug, "display_name": display_name, "kind": kind, "platform": PLATFORM},
        ensure_ascii=False,
    ).encode("utf-8")
    request = urllib.request.Request(  # noqa: S310 - URL 来自用户显式参数
        url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {admin_token}",
            "Content-Type": "application/json; charset=utf-8",
        },
    )
    open_url = opener if opener is not None else urllib.request.urlopen
    try:
        with open_url(request, timeout=timeout) as response:  # noqa: S310 - 同上
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = _error_detail(error)
        raise CliError(f"注册设备失败：HTTP {error.code} {detail}") from error
    except urllib.error.URLError as error:
        raise CliError(f"无法连接服务端：{error.reason}") from error
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise CliError("注册设备失败：响应不是合法 JSON") from error

    device = payload.get("device") if isinstance(payload, dict) else None
    token = payload.get("token") if isinstance(payload, dict) else None
    device_id = device.get("id") if isinstance(device, dict) else None
    if not isinstance(device_id, str) or not device_id or not isinstance(token, str) or not token:
        raise CliError("注册设备失败：响应缺少 device.id 或 token")
    return device_id, token


def _error_detail(error: urllib.error.HTTPError) -> str:
    """读取服务端错误信息（只取 detail/message 文本，不含敏感数据）。"""
    try:
        payload = json.loads(error.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - 错误响应体不可解析时只报状态码
        return ""
    if isinstance(payload, dict):
        for key in ("detail", "message"):
            value = payload.get(key)
            if isinstance(value, str) and value:
                return value
    return ""


def _write_config(path: Path, raw: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(raw, allow_unicode=True, sort_keys=False, default_flow_style=False)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, CONFIG_FILE_MODE)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
    try:
        os.chmod(path, CONFIG_FILE_MODE)
    except OSError:
        if os.name == "posix":  # pragma: no cover - Windows 无 POSIX 权限位
            raise


# --------------------------------------------------------------------------- run
def _load_config(args: argparse.Namespace) -> ClientConfig:
    path = Path(args.config) if args.config else credentials.default_config_path()
    return ClientConfig.load(path)


def _cmd_run(args: argparse.Namespace) -> int:
    config = _load_config(args)
    logger = configure_logging(config.log_level)
    token = credentials.load_token(config.server.device_id)
    if not token:
        raise CliError(
            f"未找到设备 {config.server.device_id} 的 Token，请先运行 presence-client init"
        )
    client = build_client(config, token, logger=logger)
    run_client(client, once=args.once, tick_seconds=args.tick_seconds)
    if args.once:
        print(json.dumps(client.status(), ensure_ascii=False, indent=2, sort_keys=True))
        client.shutdown(send_offline=False)
    return 0


# -------------------------------------------------------------------------- status
def _cmd_status(args: argparse.Namespace) -> int:
    config = _load_config(args)
    token = credentials.load_token(config.server.device_id) or ""
    client = build_client(config, token, with_keyboard=False)
    try:
        print(json.dumps(client.status(), ensure_ascii=False, indent=2, sort_keys=True))
    finally:
        client.shutdown(send_offline=False)
    return 0
