"""本地队列测试：seq 持久化、补传顺序、溢出策略。"""

from __future__ import annotations

from pathlib import Path

from presence_client_core.queue import QueueClosedError, UploadQueue


def _queue(tmp_path: Path, max_items: int = 100) -> UploadQueue:
    return UploadQueue(tmp_path / "queue.db", max_items=max_items)


def test_seq_is_monotonic_and_persistent(tmp_path: Path) -> None:
    queue = _queue(tmp_path)
    first = queue.enqueue("heartbeat", {"observed_at": 1}, now=1)
    second = queue.enqueue("fields", {"fields": {"cpu_percent": 1.0}}, now=2)
    assert (first.seq, second.seq) == (1, 2)
    queue.close()

    reopened = _queue(tmp_path)
    third = reopened.enqueue("heartbeat", {"observed_at": 3}, now=3)
    assert third.seq == 3
    reopened.close()


def test_pending_returns_oldest_first(tmp_path: Path) -> None:
    queue = _queue(tmp_path)
    queue.enqueue("heartbeat", {"observed_at": 1}, now=1)
    queue.enqueue("heartbeat", {"observed_at": 2}, now=2)
    items = queue.pending(10)
    assert [item.seq for item in items] == [1, 2]
    assert items[0].payload == {"observed_at": 1}
    queue.close()


def test_ack_removes_item(tmp_path: Path) -> None:
    queue = _queue(tmp_path)
    item = queue.enqueue("heartbeat", {"observed_at": 1}, now=1)
    queue.ack(item.seq)
    assert queue.pending(10) == []
    assert queue.size() == 0
    queue.close()


def test_overflow_drops_oldest_heartbeat_first(tmp_path: Path) -> None:
    queue = _queue(tmp_path, max_items=3)
    old_heartbeat = queue.enqueue("heartbeat", {"observed_at": 1}, now=1)
    queue.enqueue("fields", {"fields": {"cpu_percent": 1.0}}, now=2)
    offline = queue.enqueue("offline", {"reason": "shutdown"}, now=3)
    queue.enqueue("fields", {"fields": {"cpu_percent": 2.0}}, now=4)

    remaining = [item.seq for item in queue.pending(10)]
    assert old_heartbeat.seq not in remaining
    assert offline.seq in remaining
    assert queue.size() <= 3
    queue.close()


def test_offline_item_is_never_dropped_first(tmp_path: Path) -> None:
    queue = _queue(tmp_path, max_items=2)
    offline = queue.enqueue("offline", {"reason": "shutdown"}, now=1)
    queue.enqueue("fields", {"fields": {"cpu_percent": 1.0}}, now=2)
    queue.enqueue("fields", {"fields": {"cpu_percent": 2.0}}, now=3)

    remaining = [item.seq for item in queue.pending(10)]
    assert offline.seq in remaining
    queue.close()


def test_unknown_kind_rejected(tmp_path: Path) -> None:
    queue = _queue(tmp_path)
    try:
        queue.enqueue("telemetry", {}, now=1)  # type: ignore[arg-type]
    except ValueError as error:
        assert "未知队列类型" in str(error)
    else:  # pragma: no cover
        raise AssertionError("应当拒绝未知队列类型")
    finally:
        queue.close()


# ------------------------------------------------------------------ 关闭语义
def test_size_after_close_returns_snapshot(tmp_path: Path) -> None:
    """关闭后仍能读队列大小：status() 可能在 shutdown 之后被调用。"""
    queue = _queue(tmp_path)
    for index in range(3):
        queue.enqueue("heartbeat", {"observed_at": index}, now=index)
    assert queue.size() == 3
    queue.close()
    assert queue.closed is True
    assert queue.size() == 3  # 关闭那一刻的快照，不是抛异常
    queue.close()  # 幂等


def test_writes_after_close_raise_clear_error(tmp_path: Path) -> None:
    queue = _queue(tmp_path)
    queue.close()
    for call in (
        lambda: queue.enqueue("heartbeat", {"observed_at": 1}, now=1),
        lambda: queue.pending(10),
        lambda: queue.ack(1),
        queue.next_seq,
    ):
        try:
            call()
        except QueueClosedError:
            continue
        raise AssertionError("关闭后仍允许操作队列")
