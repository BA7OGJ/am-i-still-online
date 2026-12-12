"""磁盘占用采集（可选，默认关闭）：``psutil.disk_usage(系统盘)``。"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

import psutil
from presence_client_core.models import CollectResult

from .guard import collect_guard


def system_drive() -> str:
    """系统盘根目录：Windows 用 ``%SystemDrive%``，其它平台退化为根目录。"""
    if os.name == "nt":
        # Windows 环境变量大小写不敏感，这里用大写形式满足 lint 要求。
        return os.environ.get("SYSTEMDRIVE", "C:") + os.sep
    return os.path.abspath(os.sep)


class DiskCollector:
    """系统盘使用率（0–100），默认关闭，需要时在配置里打开 ``modules.disk``。"""

    key = "disk_percent"
    module = "disk"
    interval_seconds = 60

    def __init__(
        self, *, path: str | None = None, usage_fn: Callable[[str], Any] | None = None
    ) -> None:
        self._path = path or system_drive()
        self._usage_fn = usage_fn or psutil.disk_usage

    def collect(self) -> CollectResult:
        return collect_guard(self.module, self._collect)

    def _collect(self) -> CollectResult:
        usage = self._usage_fn(self._path)
        value = float(usage.percent)
        return CollectResult.ok(round(min(100.0, max(0.0, value)), 1))
