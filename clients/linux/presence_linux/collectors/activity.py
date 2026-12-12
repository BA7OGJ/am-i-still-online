"""最近一次用户输入时间（`last_user_input_at`，docs/10 §3）。

服务端的状态判定需要"活动"依据：没有这个字段，只上报电量/时长的设备永远只能判成
`unknown`（见 `backend/app/analysis/engine.py::device_state` 的 core_keys）。

两条通道，按会话类型选择，**都不引入新依赖**：

- **Wayland**：`gdbus call` 调 `org.gnome.Mutter.IdleMonitor.GetIdletime`（子进程可注入）；
- **X11**：`XScreenSaverQueryInfo`（python-xlib 懒加载，工厂可注入；没装 xlib 就降级）。

红线（agent.md §6.3）：拿不到就 `unavailable`，绝不伪造时间戳；输出恒为
`int(now - idle)` 并 clamp 到 `[0, now]`，保证不会出现"未来时间"。
"""

from __future__ import annotations

import contextlib
import os
import re
import subprocess
from collections.abc import Callable, Mapping, Sequence

from presence_client_core.models import CollectResult
from presence_client_core.uploader import Clock

#: Wayland：GNOME Mutter 的空闲计时器（GNOME 45+ 与 42–44 都用这个服务名）。
GNOME_IDLE_SERVICE = "org.gnome.Mutter.IdleMonitor"
GNOME_IDLE_PATH = "/org/gnome/Mutter/IdleMonitor/Core"
GNOME_IDLE_METHOD = "org.gnome.Mutter.IdleMonitor.GetIdletime"
DEFAULT_GDBUS_COMMAND: tuple[str, ...] = (
    "gdbus",
    "call",
    "--session",
    "--dest",
    GNOME_IDLE_SERVICE,
    "--object-path",
    GNOME_IDLE_PATH,
    "--method",
    GNOME_IDLE_METHOD,
)

#: gdbus 输出形如 `(uint64 2755,)`，也有版本输出 `(uint32 2755,)`。
_IDLE_RE = re.compile(r"\(\s*u?int(?:32|64)\s+(\d+)\s*,?\s*\)")


def parse_gdbus_idle_ms(output: str | None) -> int | None:
    """把 gdbus 的返回解析成毫秒；解析不出来返回 None。"""
    if not output:
        return None
    match = _IDLE_RE.search(output)
    if match is None:
        return None
    return int(match.group(1))


def session_kind(environ: Mapping[str, str] | None = None) -> str | None:
    """判断会话类型：`wayland` / `x11` / None（无图形会话，例如 SSH）。

    `XDG_SESSION_TYPE` 优先；否则 Wayland 变量优先于 DISPLAY（XWayland 也会设 DISPLAY）。
    """
    env = os.environ if environ is None else environ
    declared = (env.get("XDG_SESSION_TYPE") or "").strip().lower()
    if declared in {"wayland", "x11"}:
        return declared
    if (env.get("WAYLAND_DISPLAY") or "").strip():
        return "wayland"
    if (env.get("DISPLAY") or "").strip():
        return "x11"
    return None


def _run_gdbus(command: Sequence[str]) -> str:
    """默认子进程实现（无 shell、超时保护）；测试注入假 runner。"""
    completed = subprocess.run(  # noqa: S603 - 固定参数列表，无 shell、无用户拼接
        list(command),
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"exit {completed.returncode}")
    return completed.stdout


def _default_x11_idle_ms() -> int:
    """X11 idle 毫秒：懒加载 python-xlib + XScreenSaver 扩展。"""
    from Xlib import display as xdisplay
    from Xlib.ext import screensaver

    connection = xdisplay.Display()
    try:
        reply = screensaver.query_info(connection, connection.screen().root)
    finally:
        # 关闭连接失败不影响已取到的 idle 值。
        with contextlib.suppress(Exception):
            connection.close()
    for attribute in ("idle", "ms_since_user_input", "msSinceUserInput"):
        value = getattr(reply, attribute, None)
        if isinstance(value, int) and not isinstance(value, bool):
            return int(value)
    raise RuntimeError("XScreenSaver 未返回 idle 时间")


class ActivityCollector:
    """`last_user_input_at`：最近一次用户输入的 Unix 时间戳（整数秒）。"""

    key = "last_user_input_at"
    module = "last_input"
    interval_seconds = 15

    def __init__(
        self,
        *,
        environ: Mapping[str, str] | None = None,
        runner: Callable[[Sequence[str]], str] | None = None,
        clock: Clock | None = None,
        gdbus_command: Sequence[str] = DEFAULT_GDBUS_COMMAND,
        x11_idle_factory: Callable[[], int] | None = None,
    ) -> None:
        self._environ = environ
        self._runner = runner or _run_gdbus
        self._clock = clock if clock is not None else Clock()
        self._command = tuple(gdbus_command)
        self._x11_factory = x11_idle_factory or _default_x11_idle_ms

    def collect(self) -> CollectResult:
        kind = session_kind(self._environ)
        if kind == "wayland":
            idle_ms, reason = self._idle_wayland()
        elif kind == "x11":
            idle_ms, reason = self._idle_x11()
        else:
            return CollectResult.unavailable("无图形会话，无法获取最近输入时间")

        if idle_ms is None:
            return CollectResult.unavailable(reason or "最近输入时间不可用")
        if idle_ms < 0:
            return CollectResult.error("空闲时间为负数")

        now = int(self._clock.now())
        timestamp = now - idle_ms // 1000
        # clamp：既不超前于 now，也不为负。
        return CollectResult.ok(max(0, min(timestamp, now)))

    # ---------------------------------------------------------------- Wayland
    def _idle_wayland(self) -> tuple[int | None, str | None]:
        try:
            output = self._runner(self._command)
        except FileNotFoundError:
            return None, "gdbus 未安装，无法读取 Mutter 空闲计时"
        except Exception as error:  # noqa: BLE001 - 逐个通道降级
            return None, f"Mutter IdleMonitor 不可用：{type(error).__name__}"
        idle_ms = parse_gdbus_idle_ms(output)
        if idle_ms is None:
            return None, "Mutter IdleMonitor 返回值无法解析"
        return idle_ms, None

    # -------------------------------------------------------------------- X11
    def _idle_x11(self) -> tuple[int | None, str | None]:
        env = os.environ if self._environ is None else self._environ
        if not (env.get("DISPLAY") or "").strip():
            return None, "缺少 DISPLAY 环境变量"
        try:
            value = self._x11_factory()
        except ImportError:
            return None, "python-xlib 未安装"
        except Exception as error:  # noqa: BLE001 - 采集失败不能冒充新值
            return None, f"XScreenSaver 查询失败：{type(error).__name__}"
        if isinstance(value, bool) or not isinstance(value, int):
            return None, "XScreenSaver 未返回整数 idle"
        return int(value), None
