"""最近用户输入时间（docs/09 §2）。

``GetLastInputInfo`` 给出「距今多少毫秒没有输入」，这里换算成绝对时间戳：

    last_user_input_at = int(now - idle_ms / 1000) 且保证 <= now

core 还会再 clamp 一次（``min(payload, observed_at)``），双重保险。
"""

from __future__ import annotations

import time
from collections.abc import Callable

from presence_client_core.models import CollectResult

from ..win32 import Win32API
from .guard import collect_guard


class LastInputCollector:
    """把「空闲时长」换算成「最后一次输入的时刻」。"""

    key = "last_user_input_at"
    module = "last_input"
    interval_seconds = 15

    def __init__(
        self, *, win32: Win32API | None = None, now_fn: Callable[[], int] | None = None
    ) -> None:
        self._win32 = win32 or Win32API()
        self._now_fn = now_fn or (lambda: int(time.time()))

    def collect(self) -> CollectResult:
        return collect_guard(self.module, self._collect)

    def _collect(self) -> CollectResult:
        idle_ms = self._win32.last_input_idle_ms()
        if idle_ms is None:
            return CollectResult.unavailable("无法读取最近输入时间")
        now = int(self._now_fn())
        value = int(now - max(0, int(idle_ms)) / 1000)
        # 绝不晚于当前时刻，也不为负。
        return CollectResult.ok(min(now, max(0, value)))
