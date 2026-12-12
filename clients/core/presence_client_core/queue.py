"""本地 SQLite 上报队列（先本地、后上传）。

- `seq` 持久化单调递增，重启后从已分配的最大值继续。
- 溢出时优先丢弃最旧的心跳与最旧的字段快照，**不丢离线事件**（docs/06 §6）。
"""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

ItemKind = Literal["heartbeat", "fields", "keyboard", "offline"]
KINDS: tuple[ItemKind, ...] = ("heartbeat", "fields", "keyboard", "offline")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
    seq INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_items_kind_seq ON items (kind, seq);
"""


@dataclass(frozen=True, slots=True)
class QueuedItem:
    seq: int
    kind: ItemKind
    payload: dict[str, Any]
    created_at: int


class QueueClosedError(RuntimeError):
    """队列已关闭：再写入或读取会明确报错，而不是抛 sqlite3 的底层异常。"""


class UploadQueue:
    def __init__(self, path: str | Path, max_items: int = 2880) -> None:
        self._path = Path(path)
        self._max_items = max(1, max_items)
        self._closed = False
        self._size_at_close: int | None = None
        if self._path.parent != Path(""):
            self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._path), isolation_level=None)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(_SCHEMA)

    def _require_open(self) -> None:
        if self._closed:
            raise QueueClosedError("队列已关闭")

    # ------------------------------------------------------------------ 基础
    def next_seq(self) -> int:
        self._require_open()
        with self._conn:
            row = self._conn.execute(
                "SELECT value FROM meta WHERE key = 'next_seq'"
            ).fetchone()
            current = int(row[0]) if row is not None else 1
            self._conn.execute(
                "INSERT INTO meta (key, value) VALUES ('next_seq', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (current + 1,),
            )
        return current

    def enqueue(
        self, kind: ItemKind, payload: dict[str, Any], *, now: int | None = None
    ) -> QueuedItem:
        self._require_open()
        if kind not in KINDS:
            raise ValueError(f"未知队列类型：{kind}")
        seq = self.next_seq()
        created_at = int(time.time()) if now is None else now
        with self._conn:
            self._conn.execute(
                "INSERT INTO items (seq, kind, payload, created_at) VALUES (?, ?, ?, ?)",
                (seq, kind, json.dumps(payload, ensure_ascii=False), created_at),
            )
        self._enforce_limit()
        return QueuedItem(seq=seq, kind=kind, payload=payload, created_at=created_at)

    def pending(self, limit: int) -> list[QueuedItem]:
        self._require_open()
        rows = self._conn.execute(
            "SELECT seq, kind, payload, created_at FROM items ORDER BY seq LIMIT ?", (limit,)
        ).fetchall()
        items: list[QueuedItem] = []
        for seq, kind, payload, created_at in rows:
            items.append(
                QueuedItem(
                    seq=int(seq),
                    kind=str(kind),  # type: ignore[arg-type]
                    payload=json.loads(payload),
                    created_at=int(created_at),
                )
            )
        return items

    def ack(self, seq: int) -> None:
        self._require_open()
        with self._conn:
            self._conn.execute("DELETE FROM items WHERE seq = ?", (seq,))

    def size(self) -> int:
        """队列剩余条数。关闭后返回关闭那一刻的快照，**不抛异常**。

        `PresenceClient.shutdown()` 会关队列，而 `status()` 可能在之后被调用
        （托盘菜单、退出前打印状态等）；那里不应该因为队列已关就崩。
        """
        if self._closed:
            return self._size_at_close or 0
        row = self._conn.execute("SELECT COUNT(*) FROM items").fetchone()
        return int(row[0]) if row is not None else 0

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        if self._closed:
            return
        self._size_at_close = self.size()
        self._conn.close()
        self._closed = True

    # ------------------------------------------------------------------ 溢出策略
    def _enforce_limit(self) -> None:
        excess = self.size() - self._max_items
        if excess <= 0:
            return
        # 1) 先丢最旧的心跳
        removed = self._delete_oldest("heartbeat", excess)
        excess -= removed
        if excess <= 0:
            return
        # 2) 再丢最旧的字段/键盘快照（保留离线声明）
        removed = self._delete_oldest(("fields", "keyboard"), excess)
        excess -= removed
        if excess <= 0:
            return
        # 3) 仍然超限：丢最旧的非离线项
        self._delete_oldest("fields", excess)

    def _delete_oldest(self, kinds: ItemKind | tuple[ItemKind, ...], count: int) -> int:
        if count <= 0:
            return 0
        kind_list = (kinds,) if isinstance(kinds, str) else kinds
        # 占位符只由固定的 kind 列表生成，不含外部输入。
        placeholders = ",".join("?" for _ in kind_list)
        query = (
            f"SELECT seq FROM items WHERE kind IN ({placeholders}) "  # noqa: S608
            "ORDER BY seq LIMIT ?"
        )
        rows = self._conn.execute(query, (*kind_list, count)).fetchall()
        if not rows:
            return 0
        seqs = [int(row[0]) for row in rows]
        with self._conn:
            self._conn.executemany("DELETE FROM items WHERE seq = ?", [(seq,) for seq in seqs])
        return len(seqs)
