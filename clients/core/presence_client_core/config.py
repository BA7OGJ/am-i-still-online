"""客户端配置：加载 YAML、严格校验、展开环境变量。

安全约束：
- **Token 不写在配置文件里**（只允许 `token_file` 指向凭据文件/系统凭据库）。
- 未知配置键直接报错，避免拼错后静默失效。
- 应用映射里的 display 名字会被清洗，拒绝路径/URL 字符。
"""

from __future__ import annotations

import ipaddress
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .keyboard_counter import MAX_SAMPLE_SECONDS, MIN_SAMPLE_SECONDS

CATEGORIES: tuple[str, ...] = ("work", "chat", "entertainment", "browse", "other")
MODULE_KEYS: tuple[str, ...] = (
    "cpu",
    "memory",
    "disk",
    "gpu",
    "foreground",
    "screen_lock",
    "network",
    "last_input",
    "uptime",
    "keyboard",
    # Linux 精简客户端使用（docs/10 范围收缩为 uptime / battery / mode / online）。
    # 平台端各自只启用自己支持的模块，核心对模块名保持一致的白名单即可。
    "battery",
    "mode",
    "online",
)
LOG_LEVELS = ("debug", "info", "warning", "warn", "error")
# 键盘计数来源（docs/11 §2）：http = 本地回环接收端；keystats = 只读累计计数文件；both = 两者。
KEYBOARD_SOURCES: tuple[str, ...] = ("http", "keystats", "both")
# 活跃判定窗口下限：窗口太短会让「一分钟 50 次」的阈值失去意义。
MIN_ACTIVE_WINDOW_SECONDS = 60
MAX_DISPLAY_NAME = 40
FORBIDDEN_DISPLAY_CHARS = frozenset('\\/:*?"<>|')

_TOP_LEVEL_KEYS = {
    "server",
    "heartbeat_seconds",
    "collect_interval_seconds",
    "log_level",
    "modules",
    "queue",
    "app_map",
    "hidden_apps",
    "default_category",
    "show_unmapped_name",
    "show_window_title",
    "keyboard",
}
_SERVER_KEYS = {
    "base_url",
    "device_id",
    "token_file",
    "verify_tls",
    "timeout_seconds",
    # 局域网自部署通常没有证书：允许对**私有网段**显式放行明文 http。
    "allow_private_http",
}
_QUEUE_KEYS = {"path", "max_items", "max_backfill"}
_KEYBOARD_KEYS = {
    "enabled",
    "source",
    "source_path",
    "active_threshold_per_minute",
    "active_window_seconds",
    # 「平均敲击速度」的采样周期（秒）：每满一个周期才结算一次。
    "sample_seconds",
    "listen_host",
    "listen_port",
    "local_key",
    "window_seconds",
    "max_per_second",
    "max_age_seconds",
}


class ConfigError(ValueError):
    """配置非法。"""


# 环境变量展开要做成**跨平台一致**的：
# `os.path.expandvars` 在 Windows 只认 `%VAR%`、在 POSIX 只认 `$VAR`，
# 而同一份配置可能被两种系统共用（Windows 端默认写 `%APPDATA%\presence\queue.db`），
# 所以两种写法都在这里各自补一层。
_WINDOWS_ENV_PATTERN = re.compile(r"%([A-Za-z_][A-Za-z0-9_]*)%")
_POSIX_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")


def _expand(path: str) -> str:
    def _replace_windows(match: re.Match[str]) -> str:
        return os.environ.get(match.group(1), match.group(0))

    def _replace_posix(match: re.Match[str]) -> str:
        name = match.group(1) or match.group(2)
        return os.environ.get(name, match.group(0))

    portable = _WINDOWS_ENV_PATTERN.sub(_replace_windows, path)
    portable = _POSIX_ENV_PATTERN.sub(_replace_posix, portable)
    return os.path.expanduser(os.path.expandvars(portable))


_LOOPBACK_URL = re.compile(r"^http://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?", re.IGNORECASE)
#: 没有证书、但属于"自己家/公司内网"的主机名后缀（无法离线解析域名，只能按后缀放行）。
_PRIVATE_HOST_SUFFIXES = (".local", ".lan", ".home", ".internal", ".intranet")


def is_private_http_host(url: str) -> bool:
    """判断 http URL 的主机是否属于私有网段/内网后缀。

    只认字面量 IP（RFC1918、CGNAT 100.64/10、IPv6 ULA）与常见内网后缀；
    公网 IP 与普通域名一律 False —— 明文只在"确实关在局域网里"时放行。
    """
    match = re.match(r"^http://([^/:]+|\[[^\]]+\])(:\d+)?", url, re.IGNORECASE)
    if match is None:
        return False
    host = match.group(1).strip("[]").lower()
    if host in {"localhost", "::1"}:
        return True
    if host.endswith(_PRIVATE_HOST_SUFFIXES):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if address.is_loopback:
        return True
    if address.version == 6:
        return address in ipaddress.ip_network("fc00::/7")
    return any(
        address in ipaddress.ip_network(net)
        for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")
    )


def _require_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"{label} 必须是映射")
    return value


def _check_unknown(raw: dict[str, Any], allowed: set[str], label: str) -> None:
    unknown = set(raw) - allowed
    if unknown:
        raise ConfigError(f"{label} 含未知配置项：{sorted(unknown)}")


def _non_empty_str(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{label} 必须是非空字符串")
    return value.strip()


def _positive_int(value: Any, label: str, *, maximum: int = 86_400) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConfigError(f"{label} 必须是正整数")
    if value > maximum:
        raise ConfigError(f"{label} 过大")
    return value


def _bool(value: Any, label: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{label} 必须是布尔值")
    return value


def sanitize_display_name(value: str) -> str | None:
    """清洗应用展示名：去控制字符、截断，命中路径/URL 字符则丢弃。"""
    cleaned = "".join(ch for ch in value if ord(ch) >= 32).strip()
    if not cleaned or len(cleaned) > MAX_DISPLAY_NAME:
        return None
    if any(ch in FORBIDDEN_DISPLAY_CHARS for ch in cleaned):
        return None
    return cleaned


@dataclass(frozen=True, slots=True)
class ServerConfig:
    base_url: str
    device_id: str
    verify_tls: bool = True
    timeout_seconds: float = 8.0
    token_file: str | None = None
    #: 显式允许对私有网段（RFC1918 / CGNAT / IPv6 ULA）使用明文 http。
    #: 默认 False；公网地址永远不允许明文，即使打开该开关。
    allow_private_http: bool = False


@dataclass(frozen=True, slots=True)
class QueueConfig:
    path: str
    max_items: int = 2880
    max_backfill: int = 200


@dataclass(frozen=True, slots=True)
class KeyboardConfig:
    """键盘接入配置（docs/11）。

    ``source`` 决定计数从哪来：
    - ``http``：外部软件 POST 到本机回环接收端（原有方式）；
    - ``keystats``：只读 KeyStats 的当日累计计数文件（轮询差值）；
    - ``both``：两者都开（任一路径有数据即可）。

    ``sample_seconds`` 是「平均敲击速度」的采样周期：每满一个周期才结算一次，
    周期内重复采集返回上一次结算的结果（默认 60 秒，范围 30–600）。
    """

    enabled: bool = False
    source: str = "http"
    source_path: str | None = None
    active_threshold_per_minute: int = 50
    active_window_seconds: int = 60
    sample_seconds: int = 60
    listen_host: str = "127.0.0.1"
    listen_port: int = 17891
    local_key: str | None = None
    window_seconds: int = 900
    max_per_second: int = 5
    max_age_seconds: int = 120

    @property
    def uses_local_receiver(self) -> bool:
        """是否启动本地回环 HTTP 接收端。"""
        return self.source in ("http", "both")

    @property
    def uses_counter_file(self) -> bool:
        """是否轮询外部软件的累计计数文件。"""
        return self.source in ("keystats", "both")


@dataclass(frozen=True, slots=True)
class AppMapEntry:
    display: str
    category: str


@dataclass(frozen=True, slots=True)
class ClientConfig:
    server: ServerConfig
    heartbeat_seconds: int = 30
    collect_interval_seconds: int = 15
    log_level: str = "info"
    modules: dict[str, bool] = field(default_factory=dict)
    queue: QueueConfig = field(default_factory=lambda: QueueConfig(path="presence_queue.db"))
    app_map: dict[str, AppMapEntry] = field(default_factory=dict)
    hidden_apps: frozenset[str] = field(default_factory=frozenset)
    default_category: str = "other"
    show_unmapped_name: bool = False
    # 默认不读窗口标题；置 true 才会调用 GetWindowTextW，且仍经本地清洗（docs/06 §4）。
    show_window_title: bool = False
    keyboard: KeyboardConfig = field(default_factory=KeyboardConfig)

    @classmethod
    def from_mapping(cls, raw: Any) -> ClientConfig:
        root = _require_mapping(raw, "配置")
        _check_unknown(root, _TOP_LEVEL_KEYS, "配置")

        server_raw = _require_mapping(root.get("server"), "server")
        _check_unknown(server_raw, _SERVER_KEYS, "server")
        base_url = _non_empty_str(server_raw.get("base_url"), "server.base_url")
        if not re.match(r"^https?://[^\s]+$", base_url):
            raise ConfigError("server.base_url 必须是 http(s) URL")
        allow_private_http = _bool(
            server_raw.get("allow_private_http", False), "server.allow_private_http"
        )
        if base_url.startswith("http://") and _LOOPBACK_URL.match(base_url) is None:
            if not allow_private_http:
                raise ConfigError(
                    "非本机服务必须使用 https（内网明文需显式 server.allow_private_http: true）"
                )
            if not is_private_http_host(base_url):
                raise ConfigError(
                    "server.allow_private_http 只允许私有网段地址，公网必须使用 https"
                )

        device_id = _non_empty_str(server_raw.get("device_id"), "server.device_id")
        if not re.match(r"^[A-Za-z0-9_-]{1,40}$", device_id):
            raise ConfigError("server.device_id 含非法字符")

        token_file_raw = server_raw.get("token_file")
        token_file = _expand(token_file_raw) if isinstance(token_file_raw, str) else None

        server = ServerConfig(
            base_url=base_url.rstrip("/"),
            device_id=device_id,
            verify_tls=_bool(server_raw.get("verify_tls", True), "server.verify_tls"),
            timeout_seconds=float(server_raw.get("timeout_seconds", 8.0)),
            token_file=token_file,
            allow_private_http=allow_private_http,
        )

        modules_raw = _require_mapping(root.get("modules", {}), "modules")
        _check_unknown(modules_raw, set(MODULE_KEYS), "modules")
        modules: dict[str, bool] = dict.fromkeys(MODULE_KEYS, False)
        for key, value in modules_raw.items():
            modules[str(key)] = _bool(value, f"modules.{key}")

        queue_raw = _require_mapping(root.get("queue"), "queue")
        _check_unknown(queue_raw, _QUEUE_KEYS, "queue")
        queue = QueueConfig(
            path=_expand(_non_empty_str(queue_raw.get("path"), "queue.path")),
            max_items=_positive_int(
                queue_raw.get("max_items", 2880), "queue.max_items", maximum=100_000
            ),
            max_backfill=_positive_int(
                queue_raw.get("max_backfill", 200), "queue.max_backfill", maximum=10_000
            ),
        )

        keyboard_raw = _require_mapping(root.get("keyboard", {}), "keyboard")
        _check_unknown(keyboard_raw, _KEYBOARD_KEYS, "keyboard")
        listen_host = keyboard_raw.get("listen_host", "127.0.0.1")
        if listen_host != "127.0.0.1":
            raise ConfigError("keyboard.listen_host 只允许 127.0.0.1")
        source = keyboard_raw.get("source", "http")
        if source not in KEYBOARD_SOURCES:
            raise ConfigError(f"keyboard.source 只能是 {list(KEYBOARD_SOURCES)}")
        source_path_raw = keyboard_raw.get("source_path")
        if source_path_raw is not None and not isinstance(source_path_raw, str):
            raise ConfigError("keyboard.source_path 必须是字符串或 null")
        source_path = _expand(source_path_raw) if source_path_raw else None
        active_window = _positive_int(
            keyboard_raw.get("active_window_seconds", 60),
            "keyboard.active_window_seconds",
            maximum=3600,
        )
        if active_window < MIN_ACTIVE_WINDOW_SECONDS:
            raise ConfigError(
                f"keyboard.active_window_seconds 不能小于 {MIN_ACTIVE_WINDOW_SECONDS}"
            )
        sample_seconds = _positive_int(
            keyboard_raw.get("sample_seconds", 60),
            "keyboard.sample_seconds",
            maximum=MAX_SAMPLE_SECONDS,
        )
        if sample_seconds < MIN_SAMPLE_SECONDS:
            raise ConfigError(
                f"keyboard.sample_seconds 不能小于 {MIN_SAMPLE_SECONDS}"
            )
        keyboard = KeyboardConfig(
            enabled=_bool(keyboard_raw.get("enabled", False), "keyboard.enabled"),
            source=str(source),
            source_path=source_path,
            active_threshold_per_minute=_positive_int(
                keyboard_raw.get("active_threshold_per_minute", 50),
                "keyboard.active_threshold_per_minute",
                maximum=100_000,
            ),
            active_window_seconds=active_window,
            sample_seconds=sample_seconds,
            listen_host="127.0.0.1",
            listen_port=_positive_int(
                keyboard_raw.get("listen_port", 17891), "keyboard.listen_port", maximum=65535
            ),
            local_key=keyboard_raw.get("local_key")
            if isinstance(keyboard_raw.get("local_key"), str)
            else None,
            window_seconds=_positive_int(
                keyboard_raw.get("window_seconds", 900), "keyboard.window_seconds", maximum=3600
            ),
            max_per_second=_positive_int(
                keyboard_raw.get("max_per_second", 5), "keyboard.max_per_second", maximum=100
            ),
            max_age_seconds=_positive_int(
                keyboard_raw.get("max_age_seconds", 120), "keyboard.max_age_seconds", maximum=3600
            ),
        )

        app_map_raw = _require_mapping(root.get("app_map", {}), "app_map")
        app_map: dict[str, AppMapEntry] = {}
        for process, entry_raw in app_map_raw.items():
            entry = _require_mapping(entry_raw, f"app_map.{process}")
            _check_unknown(entry, {"display", "category"}, f"app_map.{process}")
            display = _non_empty_str(entry.get("display"), f"app_map.{process}.display")
            cleaned = sanitize_display_name(display)
            if cleaned is None:
                raise ConfigError(f"app_map.{process}.display 含路径/URL 字符或过长")
            category = _non_empty_str(entry.get("category"), f"app_map.{process}.category")
            if category not in CATEGORIES:
                raise ConfigError(f"app_map.{process}.category 非法")
            app_map[str(process)] = AppMapEntry(display=cleaned, category=category)

        hidden_raw = root.get("hidden_apps", [])
        if not isinstance(hidden_raw, list) or not all(isinstance(x, str) for x in hidden_raw):
            raise ConfigError("hidden_apps 必须是字符串数组")

        default_category = _non_empty_str(root.get("default_category", "other"), "default_category")
        if default_category not in CATEGORIES:
            raise ConfigError("default_category 非法")

        log_level = str(root.get("log_level", "info")).lower()
        if log_level not in LOG_LEVELS:
            raise ConfigError("log_level 非法")

        return cls(
            server=server,
            heartbeat_seconds=_positive_int(
                root.get("heartbeat_seconds", 30), "heartbeat_seconds", maximum=3600
            ),
            collect_interval_seconds=_positive_int(
                root.get("collect_interval_seconds", 15), "collect_interval_seconds", maximum=3600
            ),
            log_level=log_level,
            modules=modules,
            queue=queue,
            app_map=app_map,
            hidden_apps=frozenset(str(item).lower() for item in hidden_raw),
            default_category=default_category,
            show_unmapped_name=_bool(
                root.get("show_unmapped_name", False), "show_unmapped_name"
            ),
            show_window_title=_bool(
                root.get("show_window_title", False), "show_window_title"
            ),
            keyboard=keyboard,
        )

    @classmethod
    def load(cls, path: str | Path) -> ClientConfig:
        config_path = Path(_expand(str(path)))
        with config_path.open("r", encoding="utf-8") as handle:
            raw = yaml.safe_load(handle)
        return cls.from_mapping(raw)

    def enabled_modules(self) -> list[str]:
        return [key for key, enabled in self.modules.items() if enabled]
