"""屏幕锁定检测（docs/09 §4 的兜底方案）。

轮询 ``OpenInputDesktop``：锁屏时该调用失败（输入桌面切换到 Winlogon），
因此「打不开」即视为已锁定。

已知偏差（PROGRESS B8 已预告）：首选的 ``WTSRegisterSessionNotification``
事件驱动方案本轮不实现，因此上报延迟取决于 ``collect_interval_seconds``（示例配置为 10 秒）。
"""

from __future__ import annotations

from presence_client_core.models import CollectResult

from ..win32 import Win32API
from .guard import collect_guard


class ScreenLockCollector:
    """轮询式锁屏检测：能打开输入桌面 → 未锁；打不开 → 已锁。"""

    key = "screen_locked"
    module = "screen_lock"
    interval_seconds = 10

    def __init__(self, *, win32: Win32API | None = None) -> None:
        self._win32 = win32 or Win32API()

    def collect(self) -> CollectResult:
        return collect_guard(self.module, self._collect)

    def _collect(self) -> CollectResult:
        return CollectResult.ok(not self._win32.open_input_desktop_ok())
