"""测试公共设施：伪造 sysfs / proc / 子进程输出 / 传输层。

原则：所有测试都**不访问真实网络、真实 sysfs、真实 /proc、真实 gdbus**，
全部通过可注入接缝用假对象驱动。
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest
from presence_client_core.config import ClientConfig
from presence_client_core.uploader import HttpResult

NOW = 1_700_000_000

#: 收缩后的采集开关：四项状态全开，键盘关闭。
DEFAULT_MODULES: dict[str, bool] = {
    "uptime": True,
    "battery": True,
    "mode": True,
    "online": True,
    "last_input": True,
    "keyboard": False,
}


# --------------------------------------------------------------------------- 配置
def make_config(
    tmp_path: Path,
    *,
    modules: dict[str, bool] | None = None,
    **overrides: Any,
) -> ClientConfig:
    """构造一份合法的 core 配置（队列落在 tmp 目录）。"""
    raw: dict[str, Any] = {
        "server": {"base_url": "https://example.com/api/v1", "device_id": "dev_test"},
        "heartbeat_seconds": 30,
        "collect_interval_seconds": 15,
        "log_level": "warning",
        "modules": {**DEFAULT_MODULES, **(modules or {})},
        "queue": {"path": str(tmp_path / "queue.db"), "max_items": 200, "max_backfill": 50},
        "keyboard": {"enabled": False},
    }
    raw.update(overrides)
    return ClientConfig.from_mapping(raw)


# --------------------------------------------------------------------- 假 sysfs
def make_sysfs(root: Path, interfaces: dict[str, dict[str, str]]) -> Path:
    """伪造 `sysfs` 目录树：`{设备名: {文件名: 内容}}`。"""
    for name, files in interfaces.items():
        entry = root / name
        entry.mkdir(parents=True, exist_ok=True)
        for filename, content in files.items():
            if content == "<DIR>":
                (entry / filename).mkdir(parents=True, exist_ok=True)
                continue
            (entry / filename).write_text(content, encoding="utf-8")
    return root


def make_power_supply(
    root: Path,
    *,
    percent: str | None = "30",
    status: str | None = "Discharging",
    name: str = "BAT0",
    extra: dict[str, str] | None = None,
) -> Path:
    """伪造一块电池（`capacity` / `status` 可按需置 None 表示文件缺失）。"""
    files: dict[str, str] = {"type": "Battery", "present": "1"}
    if percent is not None:
        files["capacity"] = percent
    if status is not None:
        files["status"] = status
    files.update(extra or {})
    return make_sysfs(root, {name: files})


def make_proc_uptime(root: Path, content: str | None = "12345.67 23456.78") -> Path:
    """伪造 `/proc` 目录（只放 uptime）。"""
    root.mkdir(parents=True, exist_ok=True)
    if content is not None:
        (root / "uptime").write_text(content, encoding="utf-8")
    return root


# ------------------------------------------------------------------------ 假时钟
class FakeClock:
    def __init__(self, now: int = NOW) -> None:
        self.offset_seconds = 0
        self._now = now

    def now(self) -> int:
        return self._now

    def advance(self, seconds: int) -> None:
        """推进虚拟时间（用于验证退避/心跳节奏，不真的 sleep）。"""
        self._now += seconds

    def observe_server_time(self, server_time: int, local_time: float | None = None) -> int:
        """core 的 Clock 接口：测试里视服务端时钟与本地一致，偏移恒为 0。"""
        return 0


# ----------------------------------------------------------------------- 假传输
class RecordingTransport:
    """记录上报内容；`statuses` 里 `None` 表示网络错误（断网）。"""

    def __init__(self, statuses: list[int | None] | None = None) -> None:
        self.sent: list[dict[str, Any]] = []
        self.bodies: list[bytes] = []
        self.urls: list[str] = []
        self._statuses = list(statuses or [201])

    def post(
        self,
        url: str,
        body: bytes,
        headers: dict[str, str],
        timeout: float,
        verify_tls: bool,
    ) -> HttpResult:
        self.sent.append(json.loads(body))
        self.bodies.append(body)
        self.urls.append(url)
        index = min(len(self.sent) - 1, len(self._statuses) - 1)
        status = self._statuses[index]
        if status is None:
            return HttpResult(status=None, error="network down")
        payload = json.dumps({"ok": True, "server_time": int(time.time())}).encode("utf-8")
        return HttpResult(status=status, body=payload)


# ------------------------------------------------------------------------ 假 runner
class RecordingRunner:
    """假的子进程实现：返回固定输出，或抛固定异常。"""

    def __init__(self, output: str = "", *, error: Exception | None = None) -> None:
        self.calls: list[list[str]] = []
        self._output = output
        self._error = error

    def __call__(self, command: Any) -> str:
        self.calls.append(list(command))
        if self._error is not None:
            raise self._error
        return self._output


# --------------------------------------------------------------------------- 夹具
@pytest.fixture
def fake_power_supply(tmp_path: Path) -> Path:
    return make_power_supply(tmp_path / "power_supply")


@pytest.fixture
def fake_net_root(tmp_path: Path) -> Path:
    return make_sysfs(
        tmp_path / "net", {"wlan0": {"operstate": "up"}, "lo": {"operstate": "unknown"}}
    )
