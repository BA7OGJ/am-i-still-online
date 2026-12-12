"""系统运行时长（docs/09 §2）：``GetTickCount64()`` → 整数秒。"""

from __future__ import annotations

from presence_client_core.models import CollectResult

from ..win32 import Win32API
from .guard import collect_guard


class UptimeCollector:
    """开机时长采集器（私有字段，单位秒）。"""

    key = "uptime_seconds"
    module = "uptime"
    interval_seconds = 60

    def __init__(self, *, win32: Win32API | None = None) -> None:
        self._win32 = win32 or Win32API()

    def collect(self) -> CollectResult:
        return collect_guard(self.module, self._collect)

    def _collect(self) -> CollectResult:
        seconds = self._win32.uptime_seconds()
        if seconds is None:
            return CollectResult.unavailable("无法读取系统运行时长")
        value = int(seconds)
        if value < 0:
            return CollectResult.error("系统运行时长为负值")
        return CollectResult.ok(value)
