"""共享测试夹具：FakeWin32、假 transport、配置工厂。

测试红线：**不访问真实网络、真实凭据库、真实注册表**；
所有 Win32 调用要么被子类覆盖，要么注入假 DLL。
"""

from __future__ import annotations

import json
import logging
import tempfile
import time
from collections.abc import Callable
from itertools import count
from pathlib import Path
from typing import Any

import pytest
from presence_client_core.client import PresenceClient
from presence_client_core.config import AppMapEntry, ClientConfig
from presence_client_core.sanitizer import AppSanitizer
from presence_client_core.uploader import HttpResult, Uploader

from presence_win.win32 import Win32API, Win32PermissionError, Win32UnavailableError

# 沙盒环境里系统 TEMP 下的 ``pytest-of-<user>`` 目录归 Administrators 所有，
# 当前用户无法在其中创建子目录（WinError 5）。这里把 pytest 的临时根目录
# 改到本包内的可写目录，保证 ``pytest`` 可重复运行；只影响测试，不进被测代码。
_TEMP_ROOT = Path(__file__).resolve().parent.parent / ".pytest-tmp"
_TEMP_ROOT.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(_TEMP_ROOT)
_TMP_CASES = count(1)


@pytest.fixture
def tmp_path() -> Path:
    """Use a writable, non-``pytest-of-*`` directory in this checkout."""
    while True:
        path = _TEMP_ROOT / f"case-{next(_TMP_CASES)}"
        try:
            path.mkdir()
        except FileExistsError:
            continue
        return path

NOW = 1_700_000_000
# 测试用假 Token（仅测试数据；tests/ 目录对 S105/S106 豁免）。
DEFAULT_TOKEN = "pst_test_token"


class FakeWin32(Win32API):
    """子类覆盖全部公开方法：只伪造返回值，不加载任何真实 DLL。

    - ``errors`` 里按方法名注入异常，用于异常分支（如 OpenProcess 失败）；
    - 默认值对应「前台 VS Code、未锁屏、wifi、空闲 5 秒、开机 1 小时」。
    """

    def __init__(
        self,
        *,
        pid: int | None = 111,
        process: str | None = "Code.exe",
        input_desktop_ok: bool = True,
        network: str = "wifi",
        idle_ms: int | None = 5000,
        uptime: int | None = 3600,
        title: str | None = None,
        errors: dict[str, Exception] | None = None,
    ) -> None:
        super().__init__()
        self.pid = pid
        self.process = process
        self.input_desktop_ok = input_desktop_ok
        self.network = network
        self.idle_ms = idle_ms
        self.uptime = uptime
        self.title = title
        self.errors = dict(errors or {})
        self.calls: list[str] = []

    def _maybe_raise(self, method: str) -> None:
        error = self.errors.get(method)
        if error is not None:
            raise error

    def foreground_pid(self) -> int | None:
        self.calls.append("foreground_pid")
        self._maybe_raise("foreground_pid")
        return self.pid

    def process_basename(self, pid: int) -> str | None:
        self.calls.append("process_basename")
        self._maybe_raise("process_basename")
        return self.process

    def foreground_title(self, **_kwargs: Any) -> str | None:
        self.calls.append("foreground_title")
        self._maybe_raise("foreground_title")
        return self.title

    def open_input_desktop_ok(self) -> bool:
        self.calls.append("open_input_desktop_ok")
        self._maybe_raise("open_input_desktop_ok")
        return self.input_desktop_ok

    def network_connectivity(self) -> str:
        self.calls.append("network_connectivity")
        self._maybe_raise("network_connectivity")
        return self.network

    def last_input_idle_ms(self) -> int | None:
        self.calls.append("last_input_idle_ms")
        self._maybe_raise("last_input_idle_ms")
        return self.idle_ms

    def uptime_seconds(self) -> int | None:
        self.calls.append("uptime_seconds")
        self._maybe_raise("uptime_seconds")
        return self.uptime


class FakeTransport:
    """假上报通道：记录原始 body，并按脚本返回状态码（不产生网络请求）。"""

    def __init__(self, statuses: list[int] | None = None) -> None:
        self.statuses = list(statuses or [201])
        self.sent: list[dict[str, Any]] = []
        self.raw_bodies: list[bytes] = []

    def post(
        self, url: str, body: bytes, headers: dict[str, str], timeout: float, verify_tls: bool
    ) -> HttpResult:
        self.sent.append(json.loads(body))
        self.raw_bodies.append(body)
        status = self.statuses[min(len(self.sent) - 1, len(self.statuses) - 1)]
        payload = json.dumps({"ok": True, "server_time": int(time.time())}).encode()
        return HttpResult(status=status, body=payload)


class MemoryStore:
    """内存版凭据库：CLI 测试绝不触碰真实凭据库。"""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.saved: list[tuple[str, str]] = []

    def load(self, device_id: str) -> str | None:
        return self.data.get(device_id)

    def save(self, device_id: str, token: str) -> None:
        self.data[device_id] = token
        self.saved.append((device_id, token))

    def delete(self, device_id: str) -> bool:
        return self.data.pop(device_id, None) is not None


def base_mapping(tmp_path: Path, **overrides: Any) -> dict[str, Any]:
    """构造一份合法的 ClientConfig 映射（queue 指向 tmp_path）。"""
    mapping: dict[str, Any] = {
        "server": {"base_url": "https://example.com/api/v1", "device_id": "dev_test"},
        "heartbeat_seconds": 30,
        "collect_interval_seconds": 10,
        "log_level": "warning",
        "modules": {
            "cpu": True,
            "memory": True,
            "foreground": True,
            "screen_lock": True,
            "network": True,
            "last_input": True,
            "uptime": True,
        },
        "queue": {
            "path": str(tmp_path / "queue.db"),
            "max_items": 100,
            "max_backfill": 50,
        },
        "app_map": {"Code.exe": {"display": "VS Code", "category": "work"}},
        "hidden_apps": ["ShellExperienceHost.exe"],
    }
    mapping.update(overrides)
    return mapping


@pytest.fixture
def fake_win32() -> FakeWin32:
    return FakeWin32()


@pytest.fixture
def config_factory(tmp_path: Path) -> Callable[..., ClientConfig]:
    """配置工厂：``config_factory(modules={...}, **overrides)``。"""

    def _make(**overrides: Any) -> ClientConfig:
        return ClientConfig.from_mapping(base_mapping(tmp_path, **overrides))

    return _make


@pytest.fixture
def sanitizer() -> AppSanitizer:
    """默认脱敏器：Code.exe → VS Code/work，ShellExperienceHost 隐藏。"""
    return AppSanitizer(
        {"Code.exe": AppMapEntry(display="VS Code", category="work")},
        frozenset({"ShellExperienceHost.exe"}),
    )


@pytest.fixture
def client_factory(tmp_path: Path) -> Callable[..., tuple[PresenceClient, FakeTransport]]:
    """构造 PresenceClient + FakeTransport（同一队列文件，可模拟重启补传）。"""

    def _make(
        collectors: list[Any],
        *,
        transport: FakeTransport | None = None,
        config: ClientConfig | None = None,
        token: str | None = None,
        logger: logging.Logger | None = None,
    ) -> tuple[PresenceClient, FakeTransport]:
        cfg = config or ClientConfig.from_mapping(base_mapping(tmp_path))
        resolved_token = token if token is not None else DEFAULT_TOKEN
        resolved_transport = transport or FakeTransport()
        client = PresenceClient(
            cfg,
            collectors,
            resolved_token,
            uploader=Uploader(cfg.server, resolved_token, transport=resolved_transport),
            logger=logger or logging.getLogger("presence.test"),
        )
        return client, resolved_transport

    return _make


__all__ = [
    "NOW",
    "FakeTransport",
    "FakeWin32",
    "MemoryStore",
    "Win32PermissionError",
    "Win32UnavailableError",
    "base_mapping",
]
