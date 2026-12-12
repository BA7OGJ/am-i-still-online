"""Windows 采集器集合：全部实现 core 的 ``Collector`` 协议（key/module/collect）。"""

from __future__ import annotations

from .cpu import CpuCollector
from .disk import DiskCollector
from .foreground import ForegroundCollector
from .guard import collect_guard
from .keyboard import (
    KeyboardActiveCollector,
    KeyboardAvgKpmCollector,
    KeyboardRateCollector,
    KeyStatsTotalSource,
    build_keyboard_collectors,
    parse_daily_total,
    read_sqlite_total,
)
from .last_input import LastInputCollector
from .memory import MemoryPercentCollector, MemoryUsedMbCollector
from .network import NetworkCollector
from .screen_lock import ScreenLockCollector
from .uptime import UptimeCollector

__all__ = [
    "CpuCollector",
    "DiskCollector",
    "ForegroundCollector",
    "KeyStatsTotalSource",
    "KeyboardActiveCollector",
    "KeyboardAvgKpmCollector",
    "KeyboardRateCollector",
    "LastInputCollector",
    "MemoryPercentCollector",
    "MemoryUsedMbCollector",
    "NetworkCollector",
    "ScreenLockCollector",
    "UptimeCollector",
    "build_keyboard_collectors",
    "collect_guard",
    "parse_daily_total",
    "read_sqlite_total",
]
