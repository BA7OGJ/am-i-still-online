"""在线状态采集（`online`）：只看本机是否有一块非回环网卡处于 up。

判定口径（与 `network` 采集器不同，这里**不区分** wifi/有线/移动网络，也不读 SSID）：

- `/sys/class/net` 里除 `lo` 外任意一张网卡的 `operstate == up` → `True`；
- 只有回环、或所有网卡都不是 up → `False`（这是明确结论，不是未知）；
- 目录整体不可读 → `unavailable`（不伪造 False）。

零网络请求：不 ping、不查 DNS、不碰服务端，所以断网时也能正常采集。
接缝：`sysfs_root` 可注入，测试用 tmp 目录伪造网卡。
"""

from __future__ import annotations

from pathlib import Path

from presence_client_core.models import CollectResult

DEFAULT_SYSFS_NET = "/sys/class/net"
_LOOPBACK_NAME = "lo"
_OPERSTATE_UP = "up"


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


class OnlineCollector:
    """`online`：布尔值，表示本机是否存在可用（up）的物理网络接口。"""

    key = "online"
    module = "online"
    interval_seconds = 30

    def __init__(self, *, sysfs_root: str | Path = DEFAULT_SYSFS_NET) -> None:
        self._sysfs_root = Path(sysfs_root)

    def collect(self) -> CollectResult:
        root = self._sysfs_root
        if not root.is_dir():
            return CollectResult.unavailable(f"sysfs 网络目录不可读：{root}")
        try:
            entries = sorted(root.iterdir())
        except OSError as error:
            return CollectResult.unavailable(f"读取 sysfs 网络目录失败：{type(error).__name__}")

        interfaces = [
            entry for entry in entries if entry.name != _LOOPBACK_NAME and entry.is_dir()
        ]
        for interface in interfaces:
            if _read_text(interface / "operstate").strip().lower() == _OPERSTATE_UP:
                return CollectResult.ok(True)
        # 只有回环，或网卡全部 down：明确「不在线」。
        return CollectResult.ok(False)
