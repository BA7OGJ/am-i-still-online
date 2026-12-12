"""网络类型采集（docs/09 §2）。

只输出枚举 ``wifi / wired / none / unknown``，**绝不读取 SSID/BSSID**。
数据来源见 :meth:`presence_win.win32.Win32API.network_connectivity`。
"""

from __future__ import annotations

from presence_client_core.models import CollectResult

from ..win32 import NETWORK_TYPES, Win32API
from .guard import collect_guard


class NetworkCollector:
    """把 Win32 的网卡类型结果收敛成服务端 enum 白名单。"""

    key = "network_type"
    module = "network"
    interval_seconds = 60

    def __init__(self, *, win32: Win32API | None = None) -> None:
        self._win32 = win32 or Win32API()

    def collect(self) -> CollectResult:
        return collect_guard(self.module, self._collect)

    def _collect(self) -> CollectResult:
        value = self._win32.network_connectivity()
        if value not in NETWORK_TYPES:
            # 任何越界值都收敛为 unknown，绝不自造枚举。
            return CollectResult.ok("unknown")
        return CollectResult.ok(value)
