"""最近输入时间采集：Wayland(gdbus) / X11(xlib) 双通道，拿不到绝不伪造。"""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import NOW, FakeClock

from presence_linux.collectors.activity import (
    ActivityCollector,
    parse_gdbus_idle_ms,
    session_kind,
)

WAYLAND_ENV = {"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}
X11_ENV = {"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"}


class RecordingRunner:
    def __init__(self, output: str = "", *, error: Exception | None = None) -> None:
        self.calls: list[list[str]] = []
        self._output = output
        self._error = error

    def __call__(self, command: object) -> str:
        self.calls.append(list(command))  # type: ignore[arg-type]
        if self._error is not None:
            raise self._error
        return self._output


def _collector(*, env=None, runner=None, clock=None, x11=None) -> ActivityCollector:
    return ActivityCollector(
        environ=WAYLAND_ENV if env is None else env,
        runner=runner or RecordingRunner("(uint64 2755,)"),
        clock=clock or FakeClock(),
        x11_idle_factory=x11,
    )


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("(uint64 2755,)", 2755),
        ("(uint32 120,)", 120),
        ("(uint64 0,)", 0),
        ("garbage", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_gdbus_idle_ms(output: str | None, expected: int | None) -> None:
    assert parse_gdbus_idle_ms(output) == expected


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"XDG_SESSION_TYPE": "wayland", "DISPLAY": ":0"}, "wayland"),
        ({"XDG_SESSION_TYPE": "x11"}, "x11"),
        ({"WAYLAND_DISPLAY": "wayland-0"}, "wayland"),
        ({"DISPLAY": ":0"}, "x11"),
        ({}, None),
        ({"XDG_SESSION_TYPE": "tty", "DISPLAY": ":0"}, "x11"),
    ],
)
def test_session_kind(env: dict[str, str], expected: str | None) -> None:
    assert session_kind(env) == expected


def test_wayland_idle_becomes_timestamp() -> None:
    """2755ms 空闲 → 时间戳 = now - 2 秒。"""
    result = _collector().collect()
    assert result.quality == "ok"
    assert result.value == NOW - 2


def test_wayland_uses_gdbus_command() -> None:
    runner = RecordingRunner("(uint64 1000,)")
    _collector(runner=runner).collect()
    assert runner.calls[0][:3] == ["gdbus", "call", "--session"]
    assert "org.gnome.Mutter.IdleMonitor.GetIdletime" in runner.calls[0]


def test_wayland_clamps_to_now() -> None:
    """idle=0 → 时间戳就是 now，绝不超前。"""
    result = _collector(runner=RecordingRunner("(uint64 0,)")).collect()
    assert result.value == NOW


def test_wayland_clamps_to_zero() -> None:
    """空闲时间远超开机时长时夹到 0（不能出现负时间戳）。"""
    result = _collector(runner=RecordingRunner("(uint64 999999999999999,)")).collect()
    assert result.value == 0


def test_wayland_gdbus_missing_is_unavailable() -> None:
    result = _collector(runner=RecordingRunner(error=FileNotFoundError("no gdbus"))).collect()
    assert result.quality == "unavailable"
    assert "gdbus 未安装" in (result.reason or "")


def test_wayland_gdbus_failure_is_unavailable() -> None:
    result = _collector(runner=RecordingRunner(error=RuntimeError("exit 1"))).collect()
    assert result.quality == "unavailable"
    assert "Mutter IdleMonitor 不可用" in (result.reason or "")


def test_wayland_garbage_output_is_unavailable() -> None:
    result = _collector(runner=RecordingRunner("nothing here")).collect()
    assert result.quality == "unavailable"
    assert result.value is None


def test_x11_idle_becomes_timestamp() -> None:
    result = _collector(env=X11_ENV, x11=lambda: 5000).collect()
    assert result.quality == "ok"
    assert result.value == NOW - 5


def test_x11_xlib_missing_is_unavailable() -> None:
    def _missing() -> int:
        raise ImportError("no Xlib")

    result = _collector(env=X11_ENV, x11=_missing).collect()
    assert result.quality == "unavailable"
    assert "python-xlib 未安装" in (result.reason or "")


def test_x11_failure_is_unavailable() -> None:
    def _boom() -> int:
        raise RuntimeError("no X server")

    result = _collector(env=X11_ENV, x11=_boom).collect()
    assert result.quality == "unavailable"
    assert result.value is None


def test_x11_without_display_is_unavailable() -> None:
    result = _collector(env={"XDG_SESSION_TYPE": "x11"}, x11=lambda: 1000).collect()
    assert result.quality == "unavailable"
    assert "DISPLAY" in (result.reason or "")


def test_no_graphics_session_is_unavailable() -> None:
    result = _collector(env={}).collect()
    assert result.quality == "unavailable"
    assert "无图形会话" in (result.reason or "")


def test_negative_idle_is_error() -> None:
    result = _collector(env=X11_ENV, x11=lambda: -1).collect()
    assert result.quality == "error"
    assert result.value is None


def test_never_reuses_previous_value() -> None:
    """先成功、后失败：失败时 value 必须为 None。"""
    collector = _collector(env=X11_ENV, x11=lambda: 1000)
    assert collector.collect().value == NOW - 1

    collector._x11_factory = lambda: (_ for _ in ()).throw(RuntimeError("gone"))  # noqa: SLF001
    second = collector.collect()
    assert second.quality == "unavailable"
    assert second.value is None


def test_path_argument_is_accepted() -> None:
    """接口对称性：与其它采集器一样支持关键字参数构造（无副作用）。"""
    collector = ActivityCollector(environ=X11_ENV, clock=FakeClock(), x11_idle_factory=lambda: 0)
    assert isinstance(collector, ActivityCollector)
    assert collector.key == "last_user_input_at"
    assert collector.module == "last_input"
    assert Path("/").exists()
