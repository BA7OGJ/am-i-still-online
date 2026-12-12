"""客户端运行时：采集 → 脱敏聚合 → 入队 → 上报。

原则（docs/06）：
- 客户端不做状态判定、不做公开过滤；
- 断网时只写本地队列，恢复后按 seq 顺序补传；
- 401 停止上报，403 暂停 10 分钟并探测，429 按 Retry-After 等待，5xx/网络错误指数退避。
"""

from __future__ import annotations

import contextlib
import logging
import time
from collections.abc import Iterable, Sequence
from typing import Any

from .config import ClientConfig
from .keyboard_ingest import KeyboardCounts, KeyboardReceiver
from .models import Collector
from .queue import QueuedItem, UploadQueue
from .uploader import Clock, SendOutcome, Uploader

BACKOFF_STEPS = (5, 10, 30, 60, 300)
FORBIDDEN_PAUSE_SECONDS = 600
MAX_BACKFILL_DEFAULT = 200
# 「每分钟平均敲击速度」字段：采集器自己按采样周期结算，并在 ``settled_at`` 属性上
# 暴露「本次结算时刻」。这里只做记录（本地状态展示用），不改动上报值。
KEYBOARD_AVG_KEY = "keyboard_avg_kpm"


class PresenceClient:
    def __init__(
        self,
        config: ClientConfig,
        collectors: Sequence[Collector],
        token: str,
        *,
        queue: UploadQueue | None = None,
        clock: Clock | None = None,
        uploader: Uploader | None = None,
        keyboard_receiver: KeyboardReceiver | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._config = config
        self._collectors = list(collectors)
        self._clock = clock or Clock()
        self._uploader = uploader or Uploader(
            config.server, token, clock=self._clock
        )
        self._queue = queue or UploadQueue(config.queue.path, config.queue.max_items)
        self._keyboard = (
            keyboard_receiver
            if config.keyboard.enabled
            and config.modules.get("keyboard", False)
            and config.keyboard.uses_local_receiver
            else None
        )
        self._logger = logger or logging.getLogger("presence.client")

        self._last_heartbeat: int | None = None
        self._last_collect: int | None = None
        self._last_keyboard: int | None = None
        self._last_upload_at: int | None = None
        self._last_error: str | None = None
        self._collect_status: dict[str, str] = {}

        self._failure_count = 0
        self._next_attempt_at = 0
        self._paused_until = 0
        self._auth_failed = False
        self._queue_dropped_invalid = 0
        self._last_keyboard_counts: KeyboardCounts | None = None
        self._keyboard_started = False
        self._keyboard_start_failed = False
        # 平均敲击速度的最近一次结算结果与结算时刻（Unix 秒；无来源时为 None）。
        self._keyboard_avg_kpm: float | None = None
        self._keyboard_avg_settled_at: int | None = None

    # ------------------------------------------------------------------ 采集
    def collect_fields(self, now: int | None = None) -> dict[str, Any]:
        """按已启用模块采集，返回上报用的字段字典。

        - quality=unavailable / permission_denied → 上报 null（明确表示未知）；
        - quality=error → 跳过本字段（瞬时错误不覆盖服务端已有值）。
        """
        fields: dict[str, Any] = {}
        timestamp = self._clock.now() if now is None else now
        for collector in self._collectors:
            if not self._config.modules.get(collector.module, False):
                continue
            try:
                result = collector.collect()
            except Exception as error:  # noqa: BLE001 - 单个采集器失败不能拖垮循环
                self._collect_status[collector.module] = "error"
                self._logger.warning("采集器 %s 抛错：%s", collector.module, type(error).__name__)
                continue
            self._collect_status[collector.module] = result.quality
            if result.quality in ("unavailable", "permission_denied"):
                fields[collector.key] = None
                if collector.key == KEYBOARD_AVG_KEY:
                    # 不可用就成对清空（值 + 结算时刻）：不拿上一次的数字冒充当前速度。
                    self._keyboard_avg_kpm = None
                    self._keyboard_avg_settled_at = None
                if result.reason:
                    self._logger.info("采集器 %s 不可用：%s", collector.module, result.reason)
                continue
            if not result.is_ok:
                continue
            value = result.value
            payload = value.as_payload() if hasattr(value, "as_payload") else value
            if collector.key == "last_user_input_at" and isinstance(payload, int):
                payload = min(payload, timestamp)
            fields[collector.key] = payload
            if collector.key == KEYBOARD_AVG_KEY:
                self._record_keyboard_average(collector, payload)
        return fields

    def _record_keyboard_average(self, collector: Collector, payload: Any) -> None:
        """记录平均敲击速度与其结算时刻（只影响本地 ``status()``，不改上报值）。

        约定：按采样周期结算的采集器在 ``settled_at`` 属性上暴露结算时刻（Unix 秒）。
        """
        numeric = isinstance(payload, (int, float)) and not isinstance(payload, bool)
        self._keyboard_avg_kpm = float(payload) if numeric else None
        settled = getattr(collector, "settled_at", None)
        self._keyboard_avg_settled_at = int(settled) if isinstance(settled, int) else None

    # ------------------------------------------------------------------ 入队
    def enqueue_heartbeat(self, now: int) -> QueuedItem:
        return self._queue.enqueue(
            "heartbeat",
            {"observed_at": now, "client_version": "0.1.0"},
            now=now,
        )

    def enqueue_fields(self, now: int, fields: dict[str, Any]) -> QueuedItem:
        return self._queue.enqueue("fields", {"observed_at": now, "fields": fields}, now=now)

    def enqueue_keyboard(self, now: int, counts: KeyboardCounts) -> QueuedItem:
        return self._queue.enqueue("keyboard", counts.as_payload(), now=now)

    def enqueue_offline(self, now: int, reason: str = "shutdown") -> QueuedItem:
        return self._queue.enqueue("offline", {"reason": reason}, now=now)

    # ------------------------------------------------------------------ 上报
    def flush(self, now: int | None = None) -> int:
        current = self._clock.now() if now is None else now
        if self._auth_failed:
            return 0
        if current < self._paused_until or current < self._next_attempt_at:
            return 0

        items = self._queue.pending(self._config.queue.max_backfill or MAX_BACKFILL_DEFAULT)
        uploaded = 0
        for item in items:
            outcome = self._uploader.send(item)
            if outcome.kind in ("ok", "duplicate"):
                self._queue.ack(item.seq)
                uploaded += 1
                self._failure_count = 0
                self._last_upload_at = current
                continue
            if outcome.kind == "invalid":
                # 客户端 bug 导致的数据非法：丢弃该条，避免无限重试。
                self._queue.ack(item.seq)
                self._queue_dropped_invalid += 1
                self._logger.warning("上报被拒绝（seq=%s），已丢弃该条", item.seq)
                continue
            self._last_error = outcome.detail or outcome.kind
            if outcome.kind == "unauthorized":
                self._auth_failed = True
                self._logger.error("Token 无效或已撤销，已停止上报；请更新客户端凭据")
                break
            if outcome.kind == "forbidden":
                self._paused_until = current + FORBIDDEN_PAUSE_SECONDS
                self._logger.warning("设备已被服务端停止上报，暂停 %s 秒", FORBIDDEN_PAUSE_SECONDS)
                break
            if outcome.kind == "rate_limited":
                wait = outcome.retry_after or 30
                self._next_attempt_at = current + wait
                self._logger.warning("被限流，%s 秒后重试", wait)
                break
            if outcome.kind == "clock_skew":
                self._next_attempt_at = current + 60
                self._logger.error("本地时钟与服务端相差过大，暂停上报并等待时钟同步")
                break
            # transient：指数退避，保留队列。
            wait = BACKOFF_STEPS[min(self._failure_count, len(BACKOFF_STEPS) - 1)]
            self._failure_count += 1
            self._next_attempt_at = current + wait
            self._logger.warning("上报失败（%s），%s 秒后重试", outcome.detail or "network", wait)
            break
        return uploaded

    # ------------------------------------------------------------------ 主循环
    def run_once(self, now: int | None = None) -> None:
        current = self._clock.now() if now is None else now
        if self._config.keyboard.enabled and self._config.modules.get("keyboard", False):
            self._start_keyboard_receiver()

        heartbeat_due = (
            self._last_heartbeat is None
            or current - self._last_heartbeat >= self._config.heartbeat_seconds
        )
        if heartbeat_due:
            self.enqueue_heartbeat(current)
            self._last_heartbeat = current

        collect_due = (
            self._last_collect is None
            or current - self._last_collect >= self._config.collect_interval_seconds
        )
        if collect_due:
            fields = self.collect_fields(current)
            if fields:
                self.enqueue_fields(current, fields)
            self._last_collect = current

        if self._config.keyboard.enabled and self._config.modules.get("keyboard", False):
            self._maybe_enqueue_keyboard(current)

        self.flush(current)

    def _start_keyboard_receiver(self) -> None:
        if self._keyboard is None or self._keyboard_started or self._keyboard_start_failed:
            return
        try:
            self._keyboard.start()
        except Exception as error:  # noqa: BLE001 - optional receiver failure must not stop sampling
            self._keyboard_start_failed = True
            self._logger.warning("键盘接收端启动失败（%s）", type(error).__name__)
            return
        self._keyboard_started = True

    def _maybe_enqueue_keyboard(self, now: int) -> None:
        if self._keyboard is None or not self._keyboard_started:
            return
        counts = self._keyboard.latest()
        if counts is None:
            return
        if counts == self._last_keyboard_counts:
            return
        # 键盘通道与心跳节拍对齐，避免额外请求。
        keyboard_due = (
            self._last_keyboard is None
            or now - self._last_keyboard >= self._config.heartbeat_seconds
        )
        if not keyboard_due:
            return
        self.enqueue_keyboard(now, counts)
        self._last_keyboard = now
        self._last_keyboard_counts = counts

    def run_forever(self, *, tick_seconds: float = 1.0, max_ticks: int | None = None) -> None:
        ticks = 0
        try:
            while max_ticks is None or ticks < max_ticks:
                self.run_once()
                ticks += 1
                if max_ticks is not None and ticks >= max_ticks:
                    break
                time.sleep(tick_seconds)
        except KeyboardInterrupt:
            self._logger.info("收到中断信号，正在退出")
        finally:
            self.shutdown()

    def shutdown(self, *, send_offline: bool = True) -> None:
        now = self._clock.now()
        if send_offline:
            with contextlib.suppress(Exception):
                self.enqueue_offline(now)
        if not self._auth_failed:
            with contextlib.suppress(Exception):
                self.flush(now)
        if self._keyboard is not None and self._keyboard_started:
            with contextlib.suppress(Exception):
                self._keyboard.stop()
            self._keyboard_started = False
        self._queue.close()

    # ------------------------------------------------------------------ 本地状态
    def status(self) -> dict[str, Any]:
        return {
            "device_id": self._config.server.device_id,
            "base_url": self._config.server.base_url,
            "modules": {key: value for key, value in self._config.modules.items() if value},
            "collectors": dict(self._collect_status),
            "queue_size": self._queue.size(),
            "last_upload_at": self._last_upload_at,
            "last_error": self._last_error,
            "auth_failed": self._auth_failed,
            "paused_until": self._paused_until or None,
            "drop_invalid": self._queue_dropped_invalid,
            "keyboard": self._keyboard_status(),
            "clock_offset_seconds": self._clock.offset_seconds,
        }

    def _keyboard_status(self) -> dict[str, Any] | None:
        """键盘子状态：接收端计数 + 平均敲击速度；两个来源都没有时为 None。"""
        stats: dict[str, Any] | None = (
            dict(self._keyboard.stats()) if self._keyboard is not None else None
        )
        has_average = any(
            collector.key == KEYBOARD_AVG_KEY for collector in self._collectors
        )
        if stats is None and not has_average:
            return None
        payload: dict[str, Any] = dict(stats) if stats is not None else {}
        payload["avg_kpm"] = self._keyboard_avg_kpm
        payload["avg_settled_at"] = self._keyboard_avg_settled_at
        return payload

    # ------------------------------------------------------------------ 辅助
    def iter_collectors(self) -> Iterable[Collector]:
        return tuple(self._collectors)


def build_keyboard_receiver(
    config: ClientConfig, *, logger: logging.Logger | None = None
) -> KeyboardReceiver | None:
    """只有 ``keyboard.source`` 含 http 时才建本地接收端（keystats 走文件轮询）。"""
    if not config.keyboard.enabled or not config.modules.get("keyboard", False):
        return None
    if not config.keyboard.uses_local_receiver:
        return None
    return KeyboardReceiver(config.keyboard, logger=logger)


def outcome_is_fatal(outcome: SendOutcome) -> bool:
    return outcome.kind in ("unauthorized", "invalid")
