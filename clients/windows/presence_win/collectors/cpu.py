"""CPU 占用采集：``psutil.cpu_percent(interval=None)``（非阻塞，两次调用之间的差值）。

说明（与 docs/09 §2 的偏差）：文档写「2 秒平滑」，但阻塞式采样会卡住上报循环，
这里改为非阻塞采样，并在构造时预热一次（psutil 首次调用没有历史数据会返回 0.0）。
实际平滑窗口等于 ``collect_interval_seconds``（示例配置 10 秒）。
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Callable
from typing import Any

import psutil
from presence_client_core.models import CollectResult

from .guard import collect_guard


class CpuCollector:
    """CPU 百分比（0–100）。"""

    key = "cpu_percent"
    module = "cpu"
    interval_seconds = 15

    def __init__(self, *, percent_fn: Callable[..., Any] | None = None) -> None:
        self._percent_fn = percent_fn or psutil.cpu_percent
        # 预热：丢掉第一次没有历史基准的调用结果。
        with contextlib.suppress(Exception):
            self._percent_fn(interval=None)

    def collect(self) -> CollectResult:
        return collect_guard(self.module, self._collect)

    def _collect(self) -> CollectResult:
        value = float(self._percent_fn(interval=None))
        if math.isnan(value) or math.isinf(value):
            return CollectResult.error("cpu_percent 返回非法值")
        # 百分比字段必须落在 0–100。
        return CollectResult.ok(round(min(100.0, max(0.0, value)), 1))
