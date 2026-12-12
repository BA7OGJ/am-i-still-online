"""前台应用识别（docs/09 §3）。

调用链（全部只读 API）::

    GetForegroundWindow → GetWindowThreadProcessId → OpenProcess
        → QueryFullProcessImageNameW → basename → AppSanitizer.map_process

窗口标题只在 ``show_window_title: true`` 时读取（``GetWindowTextW``），且必定经
``sanitize_window_title`` 清洗后才进 payload；默认关，关掉时**完全不调用**该 API。

质量等级约定：

- 拿不到窗口 / 进程名 → ``unavailable``（上报 null）；
- ``OpenProcess`` 失败（提权窗口等）→ ``permission_denied``（显示未知，不伪造）；
- 命中 ``hidden_apps`` → sanitizer 返回 None → ``unavailable``（无可展示前台，上报 null）。
"""

from __future__ import annotations

from presence_client_core.models import CollectResult
from presence_client_core.sanitizer import AppSanitizer

from ..win32 import Win32API
from .guard import collect_guard


class ForegroundCollector:
    """把前台进程名脱敏成 ``{category, display_name}``。"""

    key = "foreground"
    module = "foreground"
    interval_seconds = 15

    def __init__(
        self, *, win32: Win32API | None = None, sanitizer: AppSanitizer | None = None
    ) -> None:
        self._win32 = win32 or Win32API()
        self._sanitizer = sanitizer

    def collect(self) -> CollectResult:
        return collect_guard(self.module, self._collect)

    def _collect(self) -> CollectResult:
        pid = self._win32.foreground_pid()
        if pid is None:
            return CollectResult.unavailable("没有前台窗口")
        # OpenProcess 失败会抛 Win32PermissionError，由 collect_guard 转成 permission_denied。
        process = self._win32.process_basename(pid)
        if not process:
            return CollectResult.unavailable("无法获取前台进程名")
        if self._sanitizer is None:
            return CollectResult.error("AppSanitizer 未注入")
        raw_title = (
            self._win32.foreground_title() if self._sanitizer.reads_window_title else None
        )
        foreground = self._sanitizer.map_process(process, raw_title=raw_title)
        if foreground is None:
            # 系统外壳类进程（hidden_apps）：无可展示前台，如实上报 null。
            return CollectResult.unavailable("前台进程在 hidden_apps 中，无可展示前台")
        return CollectResult.ok(foreground)
