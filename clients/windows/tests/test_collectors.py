"""② 锁屏 / 网络 / 最近输入 / uptime / cpu / memory 的解析与异常分支。"""

from __future__ import annotations

import math

from conftest import FakeWin32  # noqa: F401 - 复用共享夹具

from presence_win.collectors.cpu import CpuCollector
from presence_win.collectors.last_input import LastInputCollector
from presence_win.collectors.memory import MemoryPercentCollector, MemoryUsedMbCollector
from presence_win.collectors.network import NetworkCollector
from presence_win.collectors.screen_lock import ScreenLockCollector
from presence_win.collectors.uptime import UptimeCollector
from presence_win.win32 import Win32UnavailableError


# ------------------------------------------------------------------ 锁屏
def test_screen_lock_not_locked() -> None:
    result = ScreenLockCollector(win32=FakeWin32(input_desktop_ok=True)).collect()
    assert result.is_ok
    assert result.value is False


def test_screen_lock_locked_when_input_desktop_denied() -> None:
    """OpenInputDesktop 打不开（锁屏）→ screen_locked=true。"""
    result = ScreenLockCollector(win32=FakeWin32(input_desktop_ok=False)).collect()
    assert result.is_ok
    assert result.value is True


def test_screen_lock_api_unavailable() -> None:
    """非 Windows / API 不可用 → unavailable（上报 null，不猜值）。"""
    fake = FakeWin32(errors={"open_input_desktop_ok": Win32UnavailableError("非 Windows")})
    result = ScreenLockCollector(win32=fake).collect()
    assert result.quality == "unavailable"
    assert result.value is None


# ------------------------------------------------------------------ 网络
def test_network_type_passthrough() -> None:
    for value in ("wifi", "wired", "none"):
        result = NetworkCollector(win32=FakeWin32(network=value)).collect()
        assert result.is_ok
        assert result.value == value


def test_network_type_unknown_when_out_of_enum() -> None:
    """越界值收敛成 unknown，绝不自造枚举（也不读 SSID）。"""
    result = NetworkCollector(win32=FakeWin32(network="bluetooth")).collect()
    assert result.is_ok
    assert result.value == "unknown"


def test_network_api_unavailable() -> None:
    fake = FakeWin32(errors={"network_connectivity": Win32UnavailableError("no dll")})
    result = NetworkCollector(win32=fake).collect()
    assert result.quality == "unavailable"
    assert result.value is None


# -------------------------------------------------------------- 最近输入
def test_last_input_converts_idle_to_timestamp() -> None:
    collector = LastInputCollector(win32=FakeWin32(idle_ms=5000), now_fn=lambda: 1_700_000_000)
    result = collector.collect()
    assert result.is_ok
    assert result.value == 1_700_000_000 - 5


def test_last_input_never_exceeds_now() -> None:
    """空闲时长换算结果必须 <= now（core 还会再 clamp 一次）。"""
    collector = LastInputCollector(win32=FakeWin32(idle_ms=99_999_999_999), now_fn=lambda: 1000)
    result = collector.collect()
    assert result.is_ok
    assert 0 <= result.value <= 1000


def test_last_input_unavailable_when_api_fails() -> None:
    fake = FakeWin32(errors={"last_input_idle_ms": Win32UnavailableError("no")})
    collector = LastInputCollector(win32=fake, now_fn=lambda: 1_700_000_000)
    result = collector.collect()
    assert result.quality == "unavailable"
    assert result.value is None


# ---------------------------------------------------------------- uptime
def test_uptime_seconds() -> None:
    result = UptimeCollector(win32=FakeWin32(uptime=86400)).collect()
    assert result.is_ok
    assert result.value == 86400


def test_uptime_unavailable() -> None:
    fake = FakeWin32(errors={"uptime_seconds": Win32UnavailableError("no")})
    result = UptimeCollector(win32=fake).collect()
    assert result.quality == "unavailable"


def test_uptime_negative_is_error() -> None:
    """负值属于瞬时错误 → error（跳过该字段，不覆盖旧值）。"""
    result = UptimeCollector(win32=FakeWin32(uptime=-1)).collect()
    assert result.quality == "error"
    assert result.value is None


# ------------------------------------------------------------------- cpu
def test_cpu_percent_is_clamped() -> None:
    collector = CpuCollector(percent_fn=lambda interval=None: 150.0)
    result = collector.collect()
    assert result.is_ok
    assert result.value == 100.0


def test_cpu_percent_nan_is_error() -> None:
    collector = CpuCollector(percent_fn=lambda interval=None: math.nan)
    result = collector.collect()
    assert result.quality == "error"


def test_cpu_exception_is_error_not_stale_value() -> None:
    def _boom(interval=None):
        raise RuntimeError("psutil 失败")

    collector = CpuCollector(percent_fn=_boom)
    result = collector.collect()
    assert result.quality == "error"
    assert result.value is None  # 绝不返回上一次的值冒充新值


# ---------------------------------------------------------------- memory
def test_memory_percent_and_used_mb() -> None:
    class _Mem:
        percent = 42.5
        used = 4 * 1024**3  # 4096 MB

    percent_collector = MemoryPercentCollector(mem_fn=lambda: _Mem())
    used_collector = MemoryUsedMbCollector(mem_fn=lambda: _Mem())
    percent = percent_collector.collect()
    used = used_collector.collect()
    assert percent.value == 42.5
    assert used.value == 4096
    assert used_collector.key == "memory_used_mb"
    assert used_collector.module == "memory"
    assert percent_collector.key == "memory_percent"


def test_memory_exception_maps_to_error() -> None:
    def _boom():
        raise MemoryError("no memory info")

    result = MemoryPercentCollector(mem_fn=_boom).collect()
    assert result.quality == "error"
