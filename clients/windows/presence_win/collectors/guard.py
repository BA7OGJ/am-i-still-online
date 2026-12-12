"""采集结果的异常归一化：把 Win32 / psutil 异常映射成 CollectResult 的质量等级。

- ``Win32PermissionError`` → ``permission_denied``（提权窗口等，显示未知、不伪造）；
- ``Win32UnavailableError`` → ``unavailable``（非 Windows / API 不可用）；
- 其它异常 → ``error``（瞬时错误，服务端跳过该字段、不覆盖旧值）。
"""

from __future__ import annotations

from collections.abc import Callable

from presence_client_core.models import CollectResult

from ..win32 import Win32PermissionError, Win32UnavailableError


def collect_guard(label: str, fn: Callable[[], CollectResult]) -> CollectResult:
    """执行 ``fn`` 并把异常统一转成 :class:`CollectResult`（永不向调用方抛出）。"""
    try:
        return fn()
    except Win32PermissionError as error:
        return CollectResult.permission_denied(f"{label}: {error}")
    except Win32UnavailableError as error:
        return CollectResult.unavailable(f"{label}: {error}")
    except Exception as error:  # noqa: BLE001 - 单个采集器失败不能拖垮上报循环
        # 说明：reason 只留在本地（error 级别不上报也不入日志），不含任何上报载荷。
        return CollectResult.error(f"{label}: {type(error).__name__}: {error}")
