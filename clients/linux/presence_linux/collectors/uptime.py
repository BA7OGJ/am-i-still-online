"""运行时长采集：读 `/proc/uptime` 第一个字段（秒，docs/10 §3）。"""

from __future__ import annotations

from pathlib import Path

from presence_client_core.models import CollectResult

DEFAULT_PROC_UPTIME = "/proc/uptime"


class UptimeCollector:
    """`uptime_seconds`：整数秒。"""

    key = "uptime_seconds"
    module = "uptime"
    interval_seconds = 60

    def __init__(self, *, proc_uptime: str | Path = DEFAULT_PROC_UPTIME) -> None:
        self._path = Path(proc_uptime)

    def collect(self) -> CollectResult:
        try:
            text = self._path.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            return CollectResult.unavailable("/proc/uptime 不存在")
        except PermissionError:
            return CollectResult.permission_denied("读取 /proc/uptime 被拒绝")
        except OSError as error:
            return CollectResult.error(f"读取运行时长失败：{type(error).__name__}")

        first = text.split()[0] if text.split() else ""
        try:
            seconds = float(first)
        except ValueError:
            return CollectResult.error("/proc/uptime 内容非法")
        if seconds < 0:
            return CollectResult.error("/proc/uptime 为负数")
        return CollectResult.ok(int(seconds))
