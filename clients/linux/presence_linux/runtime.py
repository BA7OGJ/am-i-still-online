"""运行时组装：按 `config.modules` 装配采集器 → `PresenceClient` → 主循环。

- 只装配四项状态：`uptime` / `battery` / `mode` / `online`；
- 挂起与关机信号由 `signals.Signals` 汇总，主循环每 tick 取一次
  （所有 sqlite 操作都在主线程，避免跨线程访问 `UploadQueue`）；
- 所有外部依赖（sysfs / proc / 子进程 / gdbus / 传输层 / 时钟）都可注入，
  便于在没有真实硬件的环境里跑单元测试与"断网入队 → 恢复补传"验证。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from presence_client_core.client import PresenceClient, build_keyboard_receiver
from presence_client_core.config import ClientConfig
from presence_client_core.models import Collector
from presence_client_core.uploader import Clock, HttpTransport, Uploader

from .collectors import (
    ActivityCollector,
    BatteryChargingCollector,
    BatteryPercentCollector,
    OnlineCollector,
    PowerModeCollector,
    UptimeCollector,
)
from .signals import SUSPEND, LogindWatcher, Signals, install_shutdown_handlers

logger = logging.getLogger("presence.runtime")

DEFAULT_PROC_ROOT = "/proc"
DEFAULT_SYSFS_NET = "/sys/class/net"
DEFAULT_POWER_SUPPLY = "/sys/class/power_supply"
DEFAULT_PLATFORM_PROFILE = "/sys/firmware/acpi/platform_profile"


def build_collectors(
    config: ClientConfig,
    *,
    proc_root: str | Path = DEFAULT_PROC_ROOT,
    sysfs_net: str | Path = DEFAULT_SYSFS_NET,
    power_supply: str | Path = DEFAULT_POWER_SUPPLY,
    platform_profile: str | Path = DEFAULT_PLATFORM_PROFILE,
    power_mode_runner: Any | None = None,
    battery_reader: Any | None = None,
    activity_runner: Any | None = None,
    activity_x11_factory: Any | None = None,
    environ: Mapping[str, str] | None = None,
    clock: Clock | None = None,
) -> list[Collector]:
    """按配置装配采集器；路径与子进程实现全部可注入。"""
    collectors: list[Collector] = []
    modules = config.modules

    if modules.get("uptime"):
        collectors.append(UptimeCollector(proc_uptime=Path(proc_root) / "uptime"))
    if modules.get("battery"):
        collectors.append(
            BatteryPercentCollector(sysfs_root=power_supply, reader=battery_reader)
        )
        collectors.append(
            BatteryChargingCollector(sysfs_root=power_supply, reader=battery_reader)
        )
    if modules.get("mode"):
        collectors.append(
            PowerModeCollector(
                runner=power_mode_runner,
                platform_profile_path=platform_profile,
            )
        )
    if modules.get("online"):
        collectors.append(OnlineCollector(sysfs_root=sysfs_net))
    if modules.get("last_input"):
        collectors.append(
            ActivityCollector(
                environ=environ,
                runner=activity_runner,
                clock=clock,
                x11_idle_factory=activity_x11_factory,
            )
        )
    return collectors


def build_client(
    config: ClientConfig,
    token: str,
    *,
    collectors: Sequence[Collector] | None = None,
    logger: logging.Logger | None = None,
    transport: HttpTransport | None = None,
    queue: Any | None = None,
    clock: Clock | None = None,
    uploader: Uploader | None = None,
    keyboard_receiver: Any | None = None,
    with_keyboard: bool = True,
    **collector_options: Any,
) -> PresenceClient:
    """组装 `PresenceClient`；`transport` 注入后可模拟断网/恢复。"""
    resolved_clock = clock if clock is not None else Clock()
    if collectors is not None:
        resolved_collectors = list(collectors)
    else:
        # 采集器与客户端共用同一个时钟：否则活动时间戳会被 collect_fields 的
        # `min(payload, observed_at)` 夹到节拍时间上，出现"最近输入=现在"的假象。
        collector_options.setdefault("clock", resolved_clock)
        resolved_collectors = build_collectors(config, **collector_options)
    resolved_uploader = uploader
    if resolved_uploader is None:
        resolved_uploader = Uploader(
            config.server, token, transport=transport, clock=resolved_clock
        )

    resolved_keyboard: Any = keyboard_receiver
    if with_keyboard and resolved_keyboard is None:
        resolved_keyboard = build_keyboard_receiver(config, logger=logger)

    return PresenceClient(
        config,
        resolved_collectors,
        token,
        queue=queue,
        clock=resolved_clock,
        uploader=resolved_uploader,
        keyboard_receiver=resolved_keyboard,
        logger=logger,
    )


def _handle_events(client: PresenceClient, events: list[str]) -> None:
    """处理本 tick 取到的事件；关机事件由调用方判断 `shutdown_requested`。"""
    if SUSPEND in events:
        now = int(time.time())
        try:
            client.enqueue_offline(now, reason="suspend")
            client.flush(now)
        except Exception as error:  # noqa: BLE001 - 挂起前尽最大努力，失败不阻塞休眠
            logger.warning("挂起前上报失败（%s），已忽略", type(error).__name__)


def run(
    client: PresenceClient,
    *,
    once: bool = False,
    tick_seconds: float = 1.0,
    max_ticks: int | None = None,
    signals: Signals | None = None,
    watcher: Any | None = None,
    watch_logind: bool = True,
    install_handlers: bool = True,
) -> None:
    """执行一次或进入主循环（主循环内部处理挂起/关机与 Ctrl-C）。"""
    if once:
        client.run_once()
        return

    bus = signals if signals is not None else Signals()
    if install_handlers:
        install_shutdown_handlers(bus)

    active_watcher = watcher
    if active_watcher is None and watch_logind:
        active_watcher = LogindWatcher(bus)
        if not active_watcher.start():
            active_watcher = None

    ticks = 0
    shutdown_reason = "signal"
    try:
        while max_ticks is None or ticks < max_ticks:
            _handle_events(client, bus.drain())
            if bus.shutdown_requested:
                shutdown_reason = bus.shutdown_reason or "signal"
                break
            client.run_once()
            ticks += 1
            if max_ticks is not None and ticks >= max_ticks:
                break
            if bus.shutdown_requested:
                shutdown_reason = bus.shutdown_reason or "signal"
                break
            if tick_seconds > 0:
                time.sleep(tick_seconds)
    except KeyboardInterrupt:
        shutdown_reason = "keyboard"
        logger.info("收到中断，正在退出")
    finally:
        if active_watcher is not None:
            active_watcher.stop()
        logger.info("退出原因：%s", shutdown_reason)
        client.shutdown(send_offline=True)
