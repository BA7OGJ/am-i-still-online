"""运行时：按配置组装采集器 → 构造 PresenceClient → 主循环与本地暂停。

- 「本地暂停」只影响本机（跳过采集与上传），**不调用服务端**；
- 断网时由 core 写本地队列，恢复后按 seq 补传（先本地、后上传）。
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from presence_client_core.client import PresenceClient, build_keyboard_receiver
from presence_client_core.config import ClientConfig
from presence_client_core.models import Collector
from presence_client_core.queue import UploadQueue
from presence_client_core.sanitizer import AppSanitizer
from presence_client_core.uploader import Clock, HttpTransport, Uploader

from .collectors import (
    CpuCollector,
    DiskCollector,
    ForegroundCollector,
    LastInputCollector,
    MemoryPercentCollector,
    MemoryUsedMbCollector,
    NetworkCollector,
    ScreenLockCollector,
    UptimeCollector,
    build_keyboard_collectors,
)
from .win32 import Win32API

# 配置里允许开关、但本轮未实现的模块（打开时只记一条 warning，不静默）。
UNSUPPORTED_MODULES: tuple[str, ...] = ("gpu",)


def build_collectors(
    config: ClientConfig,
    *,
    win32: Win32API | None = None,
    logger: logging.Logger | None = None,
) -> list[Collector]:
    """按 ``config.modules`` 过滤并组装采集器（同一模块可产出多个字段）。"""
    log = logger or logging.getLogger("presence.runtime")
    api = win32 or Win32API()
    sanitizer = AppSanitizer(
        config.app_map,
        config.hidden_apps,
        default_category=config.default_category,
        show_unmapped_name=config.show_unmapped_name,
        show_window_title=config.show_window_title,
    )
    candidates: list[Collector] = [
        CpuCollector(),
        MemoryPercentCollector(),
        MemoryUsedMbCollector(),
        DiskCollector(),
        ForegroundCollector(win32=api, sanitizer=sanitizer),
        ScreenLockCollector(win32=api),
        NetworkCollector(win32=api),
        LastInputCollector(win32=api),
        UptimeCollector(win32=api),
    ]
    for module in UNSUPPORTED_MODULES:
        if config.modules.get(module, False):
            log.warning("模块 %s 本轮未实现（W1 未定），已忽略", module)
    # 键盘活动（docs/11 方式 B）：只有 keyboard.source 含 keystats 时才加这两个采集器，
    # 双开关（modules.keyboard + keyboard.enabled）由工厂内部把关。
    candidates.extend(build_keyboard_collectors(config))
    return [item for item in candidates if config.modules.get(item.module, False)]


def build_client(
    config: ClientConfig,
    token: str,
    *,
    win32: Win32API | None = None,
    queue: UploadQueue | None = None,
    clock: Clock | None = None,
    uploader: Uploader | None = None,
    transport: HttpTransport | None = None,
    with_keyboard: bool = True,
    logger: logging.Logger | None = None,
) -> PresenceClient:
    """组装完整的 :class:`PresenceClient`（采集器、队列、上报器、键盘接收端）。"""
    resolved_clock = clock or Clock()
    resolved_uploader = uploader or Uploader(
        config.server, token, transport=transport, clock=resolved_clock
    )
    resolved_queue = queue or UploadQueue(config.queue.path, config.queue.max_items)
    keyboard_receiver = None
    if with_keyboard:
        keyboard_receiver = build_keyboard_receiver(config, logger=logger)
    collectors = build_collectors(config, win32=win32, logger=logger)
    return PresenceClient(
        config,
        collectors,
        token,
        queue=resolved_queue,
        clock=resolved_clock,
        uploader=resolved_uploader,
        keyboard_receiver=keyboard_receiver,
        logger=logger,
    )


# 托盘「暂停 15 分钟」用同一个数值；改这里就够。
PAUSE_SECONDS = 15 * 60


class Runtime:
    """本地运行时：在 PresenceClient 之上提供本地暂停、状态与可控主循环。"""

    def __init__(
        self,
        client: PresenceClient,
        *,
        logger: logging.Logger | None = None,
        now: Callable[[], int] | None = None,
    ) -> None:
        self._client = client
        self._logger = logger or logging.getLogger("presence.runtime")
        self._now = now or (lambda: int(time.time()))
        self._pause_forever = False
        self._resume_at: int | None = None

    @property
    def client(self) -> PresenceClient:
        return self._client

    # ------------------------------------------------------------ 本地暂停
    def pause(self, seconds: int | None = None) -> None:
        """本地暂停上报：只影响本机，不调用服务端；``seconds=None`` 表示直到手动恢复。"""
        if seconds is None:
            self._pause_forever = True
            self._resume_at = None
            self._logger.info("已本地暂停上报（直到手动恢复）")
            return
        value = max(0, int(seconds))
        self._pause_forever = False
        self._resume_at = self._now() + value
        self._logger.info("已本地暂停上报 %s 秒", value)

    def resume(self) -> None:
        """解除本地暂停。"""
        self._pause_forever = False
        self._resume_at = None
        self._logger.info("已恢复上报")

    def is_paused(self) -> bool:
        if self._pause_forever:
            return True
        return self._resume_at is not None and self._now() < self._resume_at

    # ------------------------------------------------------------ 主循环
    def run_once(self, now: int | None = None) -> bool:
        """跑一轮（采集→入队→上报）；本地暂停期间直接跳过并返回 ``False``。"""
        if self.is_paused():
            return False
        self._client.run_once(now)
        return True

    def handle_commands(
        self, commands: list[str], *, stop_event: threading.Event | None = None
    ) -> bool:
        """执行托盘命令；返回 ``True`` 表示要求主循环退出。"""
        should_stop = False
        for command in commands:
            if command == "pause":
                self.pause(PAUSE_SECONDS)
                self._logger.info("托盘：已暂停上报 %s 秒", PAUSE_SECONDS)
            elif command == "resume":
                self.resume()
                self._logger.info("托盘：已恢复上报")
            elif command == "flush":
                sent = self.flush_now()
                self._logger.info("托盘：立即上报，处理 %s 条", sent)
            elif command == "quit":
                self._logger.info("托盘：收到退出命令")
                should_stop = True
        if should_stop and stop_event is not None:
            stop_event.set()
        return should_stop

    def flush_now(self) -> int:
        """「立即上报」：显式用户动作，绕过本地暂停，只尝试上传已有队列。"""
        return self._client.flush()

    def run(
        self,
        *,
        tick_seconds: float = 1.0,
        max_ticks: int | None = None,
        stop_event: threading.Event | None = None,
        control: Callable[[], list[str]] | None = None,
    ) -> None:
        """主循环：采集→入队→上报。

        ``stop_event`` 由托盘「退出」或信号触发；``control`` 每个 tick 取回托盘发来的
        本地命令（暂停 / 恢复 / 立即上报 / 退出），没有就返回空列表。
        """
        ticks = 0
        try:
            while max_ticks is None or ticks < max_ticks:
                if stop_event is not None and stop_event.is_set():
                    break
                if control is not None and self.handle_commands(
                    control(), stop_event=stop_event
                ):
                    break
                self.run_once()
                ticks += 1
                if max_ticks is not None and ticks >= max_ticks:
                    break
                if stop_event is not None:
                    stop_event.wait(tick_seconds)
                else:
                    time.sleep(tick_seconds)
        except KeyboardInterrupt:
            self._logger.info("收到中断信号，正在退出")
        finally:
            self.shutdown()

    def shutdown(self, *, send_offline: bool = True) -> None:
        """退出：声明离线（可选）并关闭队列。"""
        self._client.shutdown(send_offline=send_offline)

    # ------------------------------------------------------------ 状态
    def status(self) -> dict:
        """本地状态（**绝不含 Token**），附带本地暂停信息。"""
        return {
            **self._client.status(),
            "local_pause": {
                "active": self.is_paused(),
                "forever": self._pause_forever,
                "resume_at": self._resume_at,
            },
        }
