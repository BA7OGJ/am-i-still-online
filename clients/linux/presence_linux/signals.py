"""挂起与关机信号：logind（`gdbus monitor` 子进程）+ SIGTERM/SIGINT。

设计要点：

- **不引入新依赖**：订阅 logind 用 `gdbus monitor` 子进程逐行解析，不需要
  dbus-python；gdbus 不存在时静默降级成「只处理 SIGTERM」，客户端照常运行；
- **所有 sqlite 操作都留在主线程**：监视线程只往 `Signals` 里塞事件，
  主循环每 tick 取一次，避免跨线程碰 `UploadQueue`；
- **挂起**（`PrepareForSleep (true)`）→ offline 事件（`reason="suspend"`）+ 立即 flush；
  **恢复**（`PrepareForSleep (false)`）→ 正常下一轮采集，心跳自动补上；
- **关机**（`PrepareForShutdown (true)` 或 SIGTERM/SIGINT）→ 主循环退出并走
  `PresenceClient.shutdown(send_offline=True)`（复用现有 `/offline` 端点）。

与服务端的通信协议**完全没变**：仍然只用 heartbeat / fields / offline 三种事件。
"""

from __future__ import annotations

import contextlib
import logging
import re
import signal
import subprocess
import threading
from collections.abc import Callable, Sequence
from queue import Empty, SimpleQueue
from typing import Any

logger = logging.getLogger("presence.signals")

SUSPEND = "suspend"
RESUME = "resume"
SHUTDOWN = "shutdown"

LOGIND_DEST = "org.freedesktop.login1"
LOGIND_PATH = "/org/freedesktop/login1"
GDBUS_COMMAND: tuple[str, ...] = (
    "gdbus",
    "monitor",
    "--system",
    "--dest",
    LOGIND_DEST,
    "--object-path",
    LOGIND_PATH,
)

#: `gdbus monitor` 输出形如
#: `/org/freedesktop/login1: org.freedesktop.login1.Manager.PrepareForSleep (true,)`
_LINE_RE = re.compile(
    r"\.(?P<member>PrepareForSleep|PrepareForShutdown)\s*\(\s*(?P<flag>true|false)\s*,?\s*\)"
)


def parse_logind_line(line: str) -> str | None:
    """把一行 gdbus 输出翻译成事件名；无关行返回 None。"""
    match = _LINE_RE.search(line or "")
    if match is None:
        return None
    is_set = match.group("flag") == "true"
    if match.group("member") == "PrepareForShutdown":
        # PrepareForShutdown(false) 表示关机被取消，不需要处理。
        return SHUTDOWN if is_set else None
    return SUSPEND if is_set else RESUME


class Signals:
    """主循环与外部信号之间的唯一接口（线程安全）。"""

    def __init__(self) -> None:
        self._events: SimpleQueue[str] = SimpleQueue()
        self._shutdown = threading.Event()
        self._shutdown_reason: str | None = None

    # ------------------------------------------------------------- 生产者
    def push(self, event: str) -> None:
        if event not in (SUSPEND, RESUME, SHUTDOWN):
            raise ValueError(f"未知事件：{event}")
        if event == SHUTDOWN:
            self.request_shutdown("logind")
        self._events.put(event)

    def request_shutdown(self, reason: str = "signal") -> None:
        if not self._shutdown.is_set():
            self._shutdown_reason = reason
        self._shutdown.set()

    # ------------------------------------------------------------- 消费者
    def drain(self) -> list[str]:
        """取走当前积压的事件（非阻塞）。"""
        events: list[str] = []
        while True:
            try:
                events.append(self._events.get_nowait())
            except Empty:
                return events

    @property
    def shutdown_requested(self) -> bool:
        return self._shutdown.is_set()

    @property
    def shutdown_reason(self) -> str | None:
        return self._shutdown_reason


def make_shutdown_handler(
    signals: Signals, *, reason: str = "signal"
) -> Callable[[int, Any], None]:
    """生成信号处理器：只置标志，不在信号上下文里做 IO。"""

    def _handler(signum: int, frame: Any) -> None:  # noqa: ARG001 - 标准签名
        logger.info("收到信号 %s，准备退出", signum)
        signals.request_shutdown(reason)

    return _handler


def install_shutdown_handlers(
    signals: Signals,
    *,
    register: Callable[[int, Any], Any] = signal.signal,
    numbers: Sequence[int] = (signal.SIGTERM, signal.SIGINT),
) -> None:
    """注册 SIGTERM/SIGINT → 请求退出（systemd stop 与 Ctrl-C 统一处理）。"""
    handler = make_shutdown_handler(signals)
    for number in numbers:
        with contextlib.suppress(ValueError, OSError):
            # 非主线程注册会抛 ValueError；测试可用 register 注入记录器。
            register(number, handler)


class LogindWatcher:
    """订阅 logind 的挂起/关机信号（gdbus 子进程 + 读线程）。"""

    def __init__(
        self,
        signals: Signals,
        *,
        command: Sequence[str] = GDBUS_COMMAND,
        popen_factory: Callable[..., Any] | None = None,
        thread_factory: Callable[..., threading.Thread] = threading.Thread,
    ) -> None:
        self._signals = signals
        self._command = tuple(command)
        self._popen = popen_factory or subprocess.Popen
        self._thread_factory = thread_factory
        self._process: Any | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        """启动监视器；gdbus 不可用时返回 False（降级，不抛异常）。"""
        if self._process is not None:
            return True
        try:
            self._process = self._popen(
                list(self._command),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
        except (FileNotFoundError, OSError) as error:
            logger.warning("gdbus 不可用（%s），挂起信号将无法捕获", type(error).__name__)
            self._process = None
            return False
        self._thread = self._thread_factory(
            target=self._pump, name="presence-logind", daemon=True
        )
        self._thread.start()
        return True

    def feed(self, line: str) -> str | None:
        """解析并派发一行输出（测试直接调用，无需真实子进程）。"""
        event = parse_logind_line(line)
        if event is not None:
            self._signals.push(event)
        return event

    def _pump(self) -> None:
        process = self._process
        if process is None:  # pragma: no cover - 由 start 保证
            return
        stream = process.stdout
        if stream is None:  # pragma: no cover - 由 start 保证
            return
        with contextlib.suppress(Exception):
            for line in stream:
                self.feed(line)
        logger.warning("logind 监视器已退出，此后仅能依赖 SIGTERM")

    def stop(self) -> None:
        process, self._process = self._process, None
        if process is not None:
            with contextlib.suppress(Exception):
                process.terminate()
            with contextlib.suppress(Exception):
                process.wait(timeout=2)
        thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive():
            thread.join(timeout=1)
