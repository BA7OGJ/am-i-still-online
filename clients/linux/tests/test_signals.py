"""信号测试：logind 行解析、事件汇总、SIGTERM 映射、gdbus 缺失时的降级。"""

from __future__ import annotations

import signal
import threading
from typing import Any

import pytest

from presence_linux.signals import (
    GDBUS_COMMAND,
    RESUME,
    SHUTDOWN,
    SUSPEND,
    LogindWatcher,
    Signals,
    install_shutdown_handlers,
    make_shutdown_handler,
    parse_logind_line,
)

SLEEP_TRUE = "/org/freedesktop/login1: org.freedesktop.login1.Manager.PrepareForSleep (true,)"
SLEEP_FALSE = (
    "/org/freedesktop/login1: org.freedesktop.login1.Manager.PrepareForSleep (false,)"
)
SHUTDOWN_TRUE = (
    "/org/freedesktop/login1: org.freedesktop.login1.Manager.PrepareForShutdown (true,)"
)
SHUTDOWN_FALSE = (
    "/org/freedesktop/login1: org.freedesktop.login1.Manager.PrepareForShutdown (false,)"
)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (SLEEP_TRUE, SUSPEND),
        (SLEEP_FALSE, RESUME),
        (SHUTDOWN_TRUE, SHUTDOWN),
        (SHUTDOWN_FALSE, None),
        ("Monitoring signals on object /org/freedesktop/login1", None),
        ("", None),
        (
            "/org/freedesktop/login1: org.freedesktop.login1.Manager.SessionNew (2,)",
            None,
        ),
    ],
)
def test_parse_logind_line(line: str, expected: str | None) -> None:
    assert parse_logind_line(line) == expected


def test_parse_tolerates_spacing_variants() -> None:
    assert parse_logind_line("Manager.PrepareForSleep ( true )") == SUSPEND
    assert parse_logind_line("Manager.PrepareForSleep(true,)") == SUSPEND


def test_signals_drain_is_fifo_and_non_blocking() -> None:
    signals = Signals()
    assert signals.drain() == []
    signals.push(SUSPEND)
    signals.push(RESUME)
    assert signals.drain() == [SUSPEND, RESUME]
    assert signals.drain() == []


def test_push_rejects_unknown_event() -> None:
    with pytest.raises(ValueError, match="未知事件"):
        Signals().push("hibernate")


def test_shutdown_event_requests_shutdown() -> None:
    signals = Signals()
    assert not signals.shutdown_requested
    signals.push(SHUTDOWN)
    assert signals.shutdown_requested
    assert signals.shutdown_reason == "logind"


def test_request_shutdown_keeps_first_reason() -> None:
    signals = Signals()
    signals.request_shutdown("signal")
    signals.request_shutdown("logind")
    assert signals.shutdown_reason == "signal"


def test_shutdown_handler_only_sets_flag() -> None:
    signals = Signals()
    handler = make_shutdown_handler(signals)
    handler(int(signal.SIGTERM), None)
    assert signals.shutdown_requested
    assert signals.shutdown_reason == "signal"


def test_install_registers_sigterm_and_sigint() -> None:
    signals = Signals()
    registered: list[int] = []

    def _register(number: int, handler: Any) -> Any:
        registered.append(number)
        return handler

    install_shutdown_handlers(signals, register=_register)
    assert registered == [signal.SIGTERM, signal.SIGINT]


def test_install_survives_non_main_thread() -> None:
    """非主线程注册会抛 ValueError，必须被吞掉而不是让启动失败。"""
    signals = Signals()
    errors: list[BaseException] = []

    def _run() -> None:
        try:
            install_shutdown_handlers(signals)
        except BaseException as error:  # noqa: BLE001 - 就是要在测试里确认没抛
            errors.append(error)

    thread = threading.Thread(target=_run)
    thread.start()
    thread.join()
    assert errors == []


class FakeProcess:
    """假的 Popen：stdout 逐行产出，terminate/wait 可记录。"""

    def __init__(self, lines: list[str]) -> None:
        self.stdout = iter(lines)
        self.terminated = False
        self.waited = False

    def terminate(self) -> None:
        self.terminated = True

    def wait(self, timeout: float | None = None) -> int:
        self.waited = True
        return 0


def _watcher(lines: list[str]) -> tuple[LogindWatcher, Signals, FakeProcess]:
    signals = Signals()
    process = FakeProcess(lines)
    watcher = LogindWatcher(signals, popen_factory=lambda *a, **k: process)
    return watcher, signals, process


def test_watcher_start_pumps_lines_into_signals() -> None:
    watcher, signals, process = _watcher([SLEEP_TRUE, SHUTDOWN_TRUE])
    assert watcher.start() is True
    watcher._thread.join(timeout=2)  # noqa: SLF001 - 等读线程跑完
    assert signals.drain() == [SUSPEND, SHUTDOWN]
    assert signals.shutdown_requested
    watcher.stop()
    assert process.terminated is True


def test_watcher_popen_failure_degrades_silently() -> None:
    signals = Signals()

    def _boom(*args: object, **kwargs: object) -> Any:
        raise FileNotFoundError("no gdbus")

    watcher = LogindWatcher(signals, popen_factory=_boom)
    assert watcher.start() is False
    watcher.stop()  # 未启动时也必须安全


def test_watcher_feed_is_directly_testable() -> None:
    watcher, signals, _ = _watcher([])
    assert watcher.feed(SLEEP_FALSE) == RESUME
    assert watcher.feed("noise") is None
    assert signals.drain() == [RESUME]


def test_watcher_start_is_idempotent() -> None:
    watcher, _, _ = _watcher([])
    assert watcher.start() is True
    assert watcher.start() is True
    watcher.stop()


def test_gdbus_command_targets_logind() -> None:
    assert GDBUS_COMMAND[:2] == (
        "gdbus",
        "monitor",
    )
    assert "org.freedesktop.login1" in GDBUS_COMMAND
    assert "/org/freedesktop/login1" in GDBUS_COMMAND


def test_watcher_only_uses_signals_not_client() -> None:
    """监视线程的唯一出口是 Signals；它拿不到 client / 队列（sqlite 只在主线程）。"""
    watcher, signals, _ = _watcher([])
    watcher.feed(SLEEP_TRUE)
    assert not hasattr(watcher, "_client")
    assert signals.drain() == [SUSPEND]
