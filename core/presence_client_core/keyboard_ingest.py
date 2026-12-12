"""键盘聚合计数接入（本地回环 HTTP 接收端）。

硬性边界（docs/11）：
- 只接受「窗口内次数 + 时间戳」，schema 里**没有任何可承载字符的字段**；
- 只监听 127.0.0.1，体积 ≤ 1 KB，每秒 ≤ N 次；
- 校验失败整包丢弃，只记录「拒绝」与计数，**不记录 body**；
- 本项目不安装任何键盘钩子，计数由所有者自己的外部软件提供。
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .config import KeyboardConfig

SCHEMA_NAME = "kbd-count/v1"
MAX_BODY_BYTES = 1024
ALLOWED_KEYS = frozenset(
    {
        "schema",
        "ts",
        "total_in_window",
        "window_seconds",
        "last_1m",
        "last_5m",
        "last_15m",
        "last_activity_at",
    }
)


class KeyboardPayloadError(ValueError):
    """输入格式非法（不含任何内容回显）。"""


@dataclass(frozen=True, slots=True)
class KeyboardCounts:
    total_in_window: int
    window_seconds: int
    last_1m: int
    last_5m: int
    last_15m: int
    last_activity_at: int | None
    received_at: int

    def as_payload(self) -> dict[str, int | None]:
        return {
            "window_seconds": self.window_seconds,
            "total_in_window": self.total_in_window,
            "last_1m": self.last_1m,
            "last_5m": self.last_5m,
            "last_15m": self.last_15m,
            "last_activity_at": self.last_activity_at,
        }


def _require_int(value: object, *, minimum: int, maximum: int, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise KeyboardPayloadError(f"{label} 必须是整数")
    if value < minimum or value > maximum:
        raise KeyboardPayloadError(f"{label} 超出范围")
    return value


def parse_counts(raw: bytes, *, now: int | None = None) -> KeyboardCounts:
    """严格解析外部软件的输出；任何字符串值（除 schema）都被拒绝。"""
    if len(raw) > MAX_BODY_BYTES:
        raise KeyboardPayloadError("体积超限")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise KeyboardPayloadError("不是合法 JSON") from error
    if not isinstance(payload, dict):
        raise KeyboardPayloadError("必须是 JSON 对象")
    unknown = set(payload) - ALLOWED_KEYS
    if unknown:
        raise KeyboardPayloadError("含未允许的字段")
    if payload.get("schema") != SCHEMA_NAME:
        raise KeyboardPayloadError("schema 不匹配")

    total = _require_int(
        payload.get("total_in_window"), minimum=0, maximum=10_000_000, label="total"
    )
    window = _require_int(
        payload.get("window_seconds"), minimum=60, maximum=3600, label="window"
    )
    last_1m = _require_int(
        payload.get("last_1m", 0), minimum=0, maximum=100_000, label="last_1m"
    )
    last_5m = _require_int(
        payload.get("last_5m", 0), minimum=0, maximum=500_000, label="last_5m"
    )
    last_15m = _require_int(
        payload.get("last_15m", 0), minimum=0, maximum=1_500_000, label="last_15m"
    )

    if not (last_1m <= last_5m <= last_15m):
        raise KeyboardPayloadError("计数不自洽")
    if last_15m > total:
        raise KeyboardPayloadError("计数不自洽")

    activity = payload.get("last_activity_at")
    if activity is not None:
        activity = _require_int(activity, minimum=0, maximum=2**31, label="last_activity_at")

    ts = now if now is not None else int(time.time())
    return KeyboardCounts(
        total_in_window=total,
        window_seconds=window,
        last_1m=last_1m,
        last_5m=last_5m,
        last_15m=last_15m,
        last_activity_at=activity,
        received_at=ts,
    )


class KeyboardReceiver:
    """只在本机回环地址上运行的极简接收端。"""

    def __init__(
        self,
        config: KeyboardConfig,
        *,
        logger: logging.Logger | None = None,
        now: callable = time.time,
    ) -> None:
        self._config = config
        self._logger = logger or logging.getLogger("presence.keyboard")
        self._now = now
        self._lock = threading.Lock()
        self._latest: KeyboardCounts | None = None
        self._accepted = 0
        self._rejected = 0
        self._hits: deque[float] = deque()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ 生命周期
    def start(self) -> None:
        if self._server is not None:
            return
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "presence-keyboard/0.1"

            def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
                receiver._handle(self)

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                # 不打印请求行里的任何内容，避免把 body 片段带进日志。
                return

        self._server = ThreadingHTTPServer(
            (self._config.listen_host, self._config.listen_port), Handler
        )
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever, name="keyboard-ingest", daemon=True
        )
        self._thread.start()
        self._logger.info(
            "键盘接收端已启动 %s:%s", self._config.listen_host, self._config.listen_port
        )

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        self._logger.info("键盘接收端已停止")

    @property
    def address(self) -> tuple[str, int] | None:
        """实际监听地址（端口 0 时由系统分配，便于测试）。"""
        if self._server is None:
            return None
        host, port = self._server.server_address[:2]
        return (str(host), int(port))

    def latest(self, *, max_age_seconds: int | None = None) -> KeyboardCounts | None:
        with self._lock:
            latest = self._latest
        if latest is None:
            return None
        max_age = self._config.max_age_seconds if max_age_seconds is None else max_age_seconds
        if int(self._now()) - latest.received_at > max_age:
            return None
        return latest

    # ------------------------------------------------------------------ 请求处理
    def _handle(self, handler: BaseHTTPRequestHandler) -> None:
        if handler.path != "/counts":
            self._respond(handler, 404, {"ok": False})
            return
        if not self._allow_rate():
            self._rejected += 1
            self._respond(handler, 429, {"ok": False})
            return
        if self._config.local_key is not None:
            provided = handler.headers.get("X-Local-Key")
            if provided != self._config.local_key:
                self._rejected += 1
                self._respond(handler, 403, {"ok": False})
                return

        content_type = handler.headers.get("Content-Type", "")
        if "application/json" not in content_type.lower():
            self._rejected += 1
            self._respond(handler, 400, {"ok": False})
            return

        try:
            length = int(handler.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if length <= 0 or length > MAX_BODY_BYTES:
            self._rejected += 1
            self._respond(handler, 400, {"ok": False})
            return

        raw = handler.rfile.read(length)
        try:
            counts = parse_counts(raw, now=int(self._now()))
        except KeyboardPayloadError:
            # 只记录被拒绝的事实与计数，不记录任何内容。
            self._rejected += 1
            self._logger.warning("键盘计数被拒绝（rejected=%s）", self._rejected)
            self._respond(handler, 400, {"ok": False})
            return

        with self._lock:
            self._latest = counts
            self._accepted += 1
        self._respond(handler, 200, {"ok": True})

    def _allow_rate(self) -> bool:
        now = time.monotonic()
        window_start = now - 1.0
        while self._hits and self._hits[0] < window_start:
            self._hits.popleft()
        if len(self._hits) >= self._config.max_per_second:
            return False
        self._hits.append(now)
        return True

    @staticmethod
    def _respond(handler: BaseHTTPRequestHandler, status: int, payload: dict[str, bool]) -> None:
        body = json.dumps(payload).encode("utf-8")
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    # ------------------------------------------------------------------ 状态
    def stats(self) -> dict[str, int]:
        with self._lock:
            return {"accepted": self._accepted, "rejected": self._rejected}
