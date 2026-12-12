"""进程内滑动窗口限流（单进程足够；阶段 5 再由 OpenResty 做第二道）。"""

from __future__ import annotations

import threading
import time
from collections import deque

from app.config import RateLimit


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, limit: RateLimit, now: float | None = None) -> tuple[bool, int]:
        """记一次请求，返回 (是否允许, 建议的 Retry-After 秒数)。"""
        now = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            cutoff = now - limit.seconds
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit.times:
                retry_after = max(1, int(limit.seconds - (now - bucket[0])) + 1)
                return False, retry_after
            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
