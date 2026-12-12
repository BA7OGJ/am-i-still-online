"""内存采集：``psutil.virtual_memory()``。

服务端需要两个字段（``memory_percent`` / ``memory_used_mb``），
而 core 的 Collector 协议一次只返回一个值，因此拆成两个采集器（共用 ``memory`` 开关）。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import psutil
from presence_client_core.models import CollectResult

from .guard import collect_guard

_MB = 1024 * 1024


class MemoryPercentCollector:
    """内存占用百分比（0–100）。"""

    key = "memory_percent"
    module = "memory"
    interval_seconds = 15

    def __init__(self, *, mem_fn: Callable[[], Any] | None = None) -> None:
        self._mem_fn = mem_fn or psutil.virtual_memory

    def collect(self) -> CollectResult:
        return collect_guard(self.module, self._collect)

    def _collect(self) -> CollectResult:
        value = float(self._mem_fn().percent)
        return CollectResult.ok(round(min(100.0, max(0.0, value)), 1))


class MemoryUsedMbCollector:
    """已用内存（整数 MB）。"""

    key = "memory_used_mb"
    module = "memory"
    interval_seconds = 30

    def __init__(self, *, mem_fn: Callable[[], Any] | None = None) -> None:
        self._mem_fn = mem_fn or psutil.virtual_memory

    def collect(self) -> CollectResult:
        return collect_guard(self.module, self._collect)

    def _collect(self) -> CollectResult:
        used = int(self._mem_fn().used) // _MB
        return CollectResult.ok(max(0, used))
