"""防重放：时间戳窗口 + nonce 一次性 + seq 去重。

- `X-Timestamp` 与服务端时间相差不得超过 `clock_skew_seconds`（默认 120 秒）。
- `X-Nonce` 为 16–64 位十六进制，在 `nonce_ttl_seconds`（默认 60 秒）内不得重复。
- `seq` 由 `ingest_log` 的 `(device_id, seq)` 主键保证幂等（重复返回 409）。
"""

from __future__ import annotations

import re
import threading

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import IngestLog
from app.errors import unauthorized

_NONCE_RE = re.compile(r"^[0-9a-fA-F]{16,64}$")
_LOCK = threading.Lock()


class NonceCache:
    """进程内 nonce 缓存（60 秒窗口，容量受限）。"""

    def __init__(self, max_items: int = 50_000) -> None:
        self._items: dict[tuple[str, str], float] = {}
        self._max_items = max_items

    def seen_before(self, device_id: str, nonce: str, now: float, ttl: int) -> bool:
        with _LOCK:
            self._prune(now, ttl)
            return (device_id, nonce) in self._items

    def remember(self, device_id: str, nonce: str, now: float) -> None:
        with _LOCK:
            if len(self._items) >= self._max_items:
                self._items.clear()
            self._items[(device_id, nonce)] = now

    def _prune(self, now: float, ttl: int) -> None:
        expired = [key for key, at in self._items.items() if now - at > ttl]
        for key in expired:
            del self._items[key]

    def reset(self) -> None:
        with _LOCK:
            self._items.clear()


def check_replay(
    session: Session,
    *,
    device_id: str,
    timestamp_header: str | None,
    nonce_header: str | None,
    cache: NonceCache,
    clock_skew_seconds: int,
    nonce_ttl_seconds: int,
    now: int,
) -> str:
    """校验时间戳与 nonce，返回合法的 nonce；失败抛 401。"""
    if timestamp_header is None:
        raise unauthorized("missing_timestamp", "缺少 X-Timestamp")
    try:
        timestamp = int(timestamp_header.strip())
    except ValueError as exc:
        raise unauthorized("invalid_timestamp", "X-Timestamp 非法") from exc
    if abs(now - timestamp) > clock_skew_seconds:
        raise unauthorized("timestamp_out_of_window", "X-Timestamp 超出允许窗口")

    if nonce_header is None:
        raise unauthorized("missing_nonce", "缺少 X-Nonce")
    nonce = nonce_header.strip()
    if not _NONCE_RE.match(nonce):
        raise unauthorized("invalid_nonce", "X-Nonce 非法")

    if cache.seen_before(device_id, nonce, now, nonce_ttl_seconds):
        raise unauthorized("nonce_replayed", "X-Nonce 重复")

    # 进程重启后仍能拦住窗口内的重放：回查 ingest_log。
    window_start = now - nonce_ttl_seconds
    reused = session.scalars(
        select(IngestLog.device_id).where(
            IngestLog.device_id == device_id,
            IngestLog.nonce == nonce,
            IngestLog.received_at >= window_start,
        )
    ).first()
    if reused is not None:
        raise unauthorized("nonce_replayed", "X-Nonce 重复")

    return nonce


def record_ingest(session: Session, *, device_id: str, seq: int, nonce: str, now: int) -> None:
    """写入去重记录；调用方负责捕获 IntegrityError 并返回 409。"""
    session.add(IngestLog(device_id=device_id, seq=seq, nonce=nonce, received_at=now))
