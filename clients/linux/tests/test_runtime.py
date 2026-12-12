"""运行时测试：装配、断网入队→恢复补传、status 不含 Token、挂起/关机事件。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from conftest import (
    NOW,
    FakeClock,
    RecordingRunner,
    RecordingTransport,
    make_config,
    make_power_supply,
    make_proc_uptime,
    make_sysfs,
)

from presence_linux import runtime
from presence_linux.collectors import (
    ActivityCollector,
    BatteryChargingCollector,
    BatteryPercentCollector,
    OnlineCollector,
    PowerModeCollector,
    UptimeCollector,
)
from presence_linux.signals import SHUTDOWN, SUSPEND, Signals

TOKEN = "pst_runtime_secret_0123456789"


def _fake_collectors(tmp_path: Path) -> dict[str, Path | Any]:
    """四项状态的假数据源（全部落在 tmp 里，不碰真实 /proc /sysfs）。"""
    proc = make_proc_uptime(tmp_path / "proc", content="3600.50 7200.00")
    power = make_power_supply(tmp_path / "ps", percent="64", status="Charging")
    net = make_sysfs(
        tmp_path / "net",
        {"lo": {"operstate": "unknown"}, "wlan0": {"operstate": "up"}},
    )
    profile = tmp_path / "platform_profile"
    return {
        "proc_root": proc,
        "power_supply": power,
        "sysfs_net": net,
        "platform_profile": profile,
        # 活动采集器也要注入，否则测试会真的去调本机 gdbus / X server。
        "activity_runner": RecordingRunner("(uint64 2000,)"),
        "environ": {"XDG_SESSION_TYPE": "wayland"},
    }


# --------------------------------------------------------------------- 装配
def test_build_collectors_assembles_six_collectors(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    collectors = runtime.build_collectors(
        config, clock=FakeClock(), **_fake_collectors(tmp_path)
    )

    assert [type(item) for item in collectors] == [
        UptimeCollector,
        BatteryPercentCollector,
        BatteryChargingCollector,
        PowerModeCollector,
        OnlineCollector,
        ActivityCollector,
    ]
    assert {item.key for item in collectors} == {
        "uptime_seconds",
        "battery_percent",
        "charging",
        "power_mode",
        "online",
        "last_user_input_at",
    }


@pytest.mark.parametrize(
    ("modules", "expected"),
    [
        (
            {"battery": False, "mode": False, "online": False, "last_input": False},
            ["uptime_seconds"],
        ),
        (
            {"uptime": False, "mode": False, "online": False, "last_input": False},
            ["battery_percent", "charging"],
        ),
        (
            {"uptime": False, "battery": False, "online": False, "last_input": False},
            ["power_mode"],
        ),
        (
            {"uptime": False, "battery": False, "mode": False, "last_input": False},
            ["online"],
        ),
        (
            {"uptime": False, "battery": False, "mode": False, "online": False},
            ["last_user_input_at"],
        ),
        (
            {
                "uptime": False,
                "battery": False,
                "mode": False,
                "online": False,
                "last_input": False,
            },
            [],
        ),
    ],
)
def test_build_collectors_respects_switches(
    tmp_path: Path, modules: dict[str, bool], expected: list[str]
) -> None:
    config = make_config(tmp_path, modules=modules)
    collectors = runtime.build_collectors(config, **_fake_collectors(tmp_path))
    assert [item.key for item in collectors] == expected


def test_build_collectors_injects_all_seams(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    options = _fake_collectors(tmp_path)
    options["power_mode_runner"] = RecordingRunner("performance\n")
    collectors = runtime.build_collectors(config, clock=FakeClock(), **options)
    values = {item.key: item.collect().value for item in collectors}

    assert values == {
        "uptime_seconds": 3600,
        "battery_percent": 64,
        "charging": True,
        "power_mode": "performance",
        "online": True,
        # idle 2000ms → now - 2 秒
        "last_user_input_at": NOW - 2,
    }


# ----------------------------------------------------------------- 端到端采集
def test_run_once_reports_four_states_and_never_leaks_token(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    transport = RecordingTransport([201])
    clock = FakeClock()
    options = _fake_collectors(tmp_path)
    options["power_mode_runner"] = RecordingRunner("balanced\n")

    client = runtime.build_client(
        config,
        TOKEN,
        transport=transport,
        clock=clock,
        with_keyboard=False,
        **options,
    )
    client.run_once()

    fields = [item for item in transport.sent if "fields" in item]
    assert fields, transport.sent
    payload = fields[-1]["fields"]
    assert payload["uptime_seconds"] == 3600
    assert payload["battery_percent"] == 64
    assert payload["charging"] is True
    assert payload["power_mode"] == "balanced"
    assert payload["online"] is True
    assert payload["last_user_input_at"] == NOW - 2
    assert TOKEN not in json.dumps(transport.sent, ensure_ascii=False)


def test_status_has_no_token(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    client = runtime.build_client(
        config,
        TOKEN,
        transport=RecordingTransport(),
        clock=FakeClock(),
        with_keyboard=False,
        **_fake_collectors(tmp_path),
    )
    status = client.status()
    assert status["device_id"] == "dev_test"
    assert TOKEN not in json.dumps(status, ensure_ascii=False)
    client.shutdown(send_offline=False)


def test_build_client_with_keyboard_disabled(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    client = runtime.build_client(
        config,
        TOKEN,
        transport=RecordingTransport(),
        clock=FakeClock(),
        with_keyboard=False,
        **_fake_collectors(tmp_path),
    )
    assert client.status()["keyboard"] is None
    client.shutdown(send_offline=False)


# ------------------------------------------------------- 断网入队 → 恢复补传
def test_offline_then_backfill(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    # 前 3 次请求全部网络错误，之后恢复成功。
    transport = RecordingTransport([None, None, None, 201])
    clock = FakeClock()

    client = runtime.build_client(
        config,
        TOKEN,
        transport=transport,
        clock=clock,
        with_keyboard=False,
        **_fake_collectors(tmp_path),
    )

    client.run_once()
    queued_offline = client.status()["queue_size"]
    assert queued_offline > 0

    # 退避窗口过去后重试：队列被逐条补传并清空。
    for _ in range(6):
        clock.advance(31)
        client.run_once()

    assert transport.sent, "恢复后必须真的发出去"
    assert client.status()["queue_size"] == 0
    client.shutdown(send_offline=False)


def test_shutdown_sends_offline_event(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    transport = RecordingTransport([201])
    client = runtime.build_client(
        config,
        TOKEN,
        transport=transport,
        clock=FakeClock(),
        with_keyboard=False,
        **_fake_collectors(tmp_path),
    )
    client.shutdown(send_offline=True)
    assert any("reason" in item for item in transport.sent), transport.sent


# --------------------------------------------------------------------- 主循环
class FakeRunClient:
    """只实现主循环会用到的四个方法。"""

    def __init__(self) -> None:
        self.run_once_calls = 0
        self.offline_events: list[str] = []
        self.flushes = 0
        self.shutdowns: list[bool] = []

    def run_once(self) -> None:
        self.run_once_calls += 1

    def enqueue_offline(self, now: int, reason: str = "shutdown") -> Any:
        self.offline_events.append(reason)
        return None

    def flush(self, now: Any = None) -> int:
        self.flushes += 1
        return 0

    def shutdown(self, *, send_offline: bool = True) -> None:
        self.shutdowns.append(send_offline)


class FakeWatcher:
    def __init__(self) -> None:
        self.started = 0
        self.stopped = 0

    def start(self) -> bool:
        self.started += 1
        return True

    def stop(self) -> None:
        self.stopped += 1


def test_run_once_mode_skips_loop(tmp_path: Path) -> None:
    client = FakeRunClient()
    runtime.run(client, once=True)  # type: ignore[arg-type]
    assert client.run_once_calls == 1
    assert client.shutdowns == []


def test_run_loop_honours_max_ticks() -> None:
    client = FakeRunClient()
    runtime.run(
        client,  # type: ignore[arg-type]
        tick_seconds=0,
        max_ticks=3,
        watch_logind=False,
        install_handlers=False,
    )
    assert client.run_once_calls == 3
    assert client.shutdowns == [True]


def test_suspend_event_enqueues_offline_and_flushes() -> None:
    client = FakeRunClient()
    signals = Signals()
    signals.push(SUSPEND)

    runtime.run(
        client,  # type: ignore[arg-type]
        tick_seconds=0,
        max_ticks=1,
        signals=signals,
        watch_logind=False,
        install_handlers=False,
    )
    assert client.offline_events == ["suspend"]
    assert client.flushes >= 1


def test_shutdown_event_stops_loop_immediately() -> None:
    client = FakeRunClient()
    signals = Signals()
    signals.push(SHUTDOWN)

    runtime.run(
        client,  # type: ignore[arg-type]
        tick_seconds=0,
        max_ticks=10,
        signals=signals,
        watch_logind=False,
        install_handlers=False,
    )
    assert client.run_once_calls == 0
    assert client.shutdowns == [True]


def test_keyboard_interrupt_exits_cleanly() -> None:
    class Interrupting(FakeRunClient):
        def run_once(self) -> None:
            super().run_once()
            raise KeyboardInterrupt

    client = Interrupting()
    runtime.run(
        client,  # type: ignore[arg-type]
        tick_seconds=0,
        max_ticks=5,
        watch_logind=False,
        install_handlers=False,
    )
    assert client.run_once_calls == 1
    assert client.shutdowns == [True]


def test_watcher_is_started_and_stopped_when_injected() -> None:
    client = FakeRunClient()
    watcher = FakeWatcher()
    runtime.run(
        client,  # type: ignore[arg-type]
        tick_seconds=0,
        max_ticks=1,
        watcher=watcher,
        install_handlers=False,
    )
    assert watcher.stopped == 1


def test_logind_watcher_is_skipped_when_disabled() -> None:
    client = FakeRunClient()
    runtime.run(
        client,  # type: ignore[arg-type]
        tick_seconds=0,
        max_ticks=1,
        watch_logind=False,
        install_handlers=False,
    )
    assert client.shutdowns == [True]


def test_suspend_failure_does_not_break_loop() -> None:
    class BrokenFlush(FakeRunClient):
        def flush(self, now: Any = None) -> int:
            raise RuntimeError("disk full")

    client = BrokenFlush()
    signals = Signals()
    signals.push(SUSPEND)
    runtime.run(
        client,  # type: ignore[arg-type]
        tick_seconds=0,
        max_ticks=2,
        signals=signals,
        watch_logind=False,
        install_handlers=False,
    )
    assert client.offline_events == ["suspend"]
    assert client.shutdowns == [True]


def test_constants_point_at_real_linux_paths() -> None:
    assert runtime.DEFAULT_PROC_ROOT == "/proc"
    assert runtime.DEFAULT_SYSFS_NET == "/sys/class/net"
    assert runtime.DEFAULT_POWER_SUPPLY == "/sys/class/power_supply"
