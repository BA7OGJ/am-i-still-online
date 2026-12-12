"""客户端运行时测试：采集映射、入队、失败处理、断网补传。"""

from __future__ import annotations

import logging
from pathlib import Path

from presence_client_core.client import PresenceClient
from presence_client_core.config import ClientConfig
from presence_client_core.keyboard_ingest import KeyboardCounts
from presence_client_core.models import CollectResult
from presence_client_core.queue import UploadQueue
from presence_client_core.uploader import Clock, HttpResult, Uploader

NOW = 1_700_000_000


class FakeCollector:
    def __init__(self, key: str, result: CollectResult, module: str | None = None) -> None:
        self.key = key
        self.module = module or key
        self.interval_seconds = 15
        self._result = result

    def collect(self) -> CollectResult:
        return self._result


class ExplodingCollector:
    key = "cpu_percent"
    module = "cpu"
    interval_seconds = 15

    def collect(self) -> CollectResult:
        raise RuntimeError("boom")


class FakeAverageCollector:
    """按采样周期结算的采集器：``settled_at`` 暴露结算时刻（与真实实现同约定）。"""

    key = "keyboard_avg_kpm"
    module = "keyboard"
    interval_seconds = 60

    def __init__(self, result: CollectResult, *, settled_at: int | None = None) -> None:
        self.result = result
        self.settled_at = settled_at

    def collect(self) -> CollectResult:
        return self.result


class FakeTransport:
    def __init__(self, statuses: list[int] | None = None) -> None:
        self.statuses = statuses or [201]
        self.sent: list[dict[str, object]] = []

    def post(self, url, body, headers, timeout, verify_tls) -> HttpResult:
        import json
        import time

        self.sent.append(json.loads(body))
        status = self.statuses[min(len(self.sent) - 1, len(self.statuses) - 1)]
        if status == 429:
            return HttpResult(status=429, body=b'{"retry_after": 30}')
        # server_time 取真实的本地时间，避免触发时钟偏移暂停分支。
        body_out = json.dumps({"ok": True, "server_time": int(time.time())}).encode()
        return HttpResult(status=status, body=body_out)


def _config(tmp_path: Path, *, keyboard: bool = False) -> ClientConfig:
    return ClientConfig.from_mapping(
        {
            "server": {
                "base_url": "https://example.com/api/v1",
                "device_id": "dev_test",
            },
            "heartbeat_seconds": 30,
            "collect_interval_seconds": 15,
            "log_level": "warning",
            "modules": {"cpu": True, "foreground": True, "keyboard": keyboard},
            "queue": {"path": str(tmp_path / "queue.db"), "max_items": 100, "max_backfill": 50},
            "app_map": {"Code.exe": {"display": "VS Code", "category": "work"}},
            "hidden_apps": ["ShellExperienceHost.exe"],
            "keyboard": {"enabled": keyboard},
        }
    )


class _FakeKeyboard:
    def __init__(self, counts: KeyboardCounts | None) -> None:
        self._counts = counts
        self.started = False
        self.stopped = False

    def start(self) -> None:
        self.started = True

    def latest(self, *, max_age_seconds: int | None = None):
        return self._counts

    def stop(self) -> None:
        self.stopped = True

    def stats(self) -> dict[str, int]:
        return {"accepted": 1, "rejected": 0}


def _keyboard_counts() -> KeyboardCounts:
    return KeyboardCounts(
        total_in_window=100,
        window_seconds=900,
        last_1m=5,
        last_5m=20,
        last_15m=60,
        last_activity_at=NOW - 5,
        received_at=NOW,
    )


def _client(
    tmp_path: Path,
    transport: FakeTransport,
    results: list[CollectResult],
    *,
    keyboard: bool = False,
    keyboard_receiver: _FakeKeyboard | None = None,
) -> PresenceClient:
    config = _config(tmp_path, keyboard=keyboard)
    collectors = [
        FakeCollector("cpu_percent", results[0], module="cpu"),
        FakeCollector("foreground", results[1], module="foreground"),
    ]
    return PresenceClient(
        config,
        collectors,
        "pst_test",
        queue=UploadQueue(config.queue.path, config.queue.max_items),
        clock=Clock(),
        uploader=Uploader(config.server, "pst_test", transport=transport, clock=Clock()),
        keyboard_receiver=keyboard_receiver,  # type: ignore[arg-type]
        logger=logging.getLogger("presence.test"),
    )


def test_run_once_enqueues_and_uploads(tmp_path: Path) -> None:
    from presence_client_core.models import CollectResult
    from presence_client_core.sanitizer import Foreground

    transport = FakeTransport([201])
    client = _client(
        tmp_path,
        transport,
        [CollectResult.ok(12.5), CollectResult.ok(Foreground("work", "VS Code"))],
    )
    client.run_once(NOW)

    assert [item["seq"] for item in transport.sent] == [1, 2]
    assert transport.sent[0] == {"observed_at": NOW, "client_version": "0.1.0", "seq": 1}
    assert transport.sent[1]["fields"] == {
        "cpu_percent": 12.5,
        "foreground": {"category": "work", "display_name": "VS Code"},
    }
    assert client.status()["queue_size"] == 0


def test_heartbeat_interval_respected(tmp_path: Path) -> None:
    from presence_client_core.models import CollectResult

    transport = FakeTransport([201])
    client = _client(tmp_path, transport, [CollectResult.ok(1.0), CollectResult.ok(None)])
    client.run_once(NOW)
    first_batch = len(transport.sent)
    client.run_once(NOW + 5)
    assert len(transport.sent) == first_batch  # 心跳与采集间隔都没到


def test_unavailable_field_is_reported_as_unknown(tmp_path: Path) -> None:
    from presence_client_core.models import CollectResult

    transport = FakeTransport([201])
    client = _client(
        tmp_path,
        transport,
        [CollectResult.ok(1.0), CollectResult.unavailable("Wayland 无权限")],
    )
    client.run_once(NOW)
    fields = transport.sent[1]["fields"]
    assert fields["foreground"] is None


def test_error_quality_does_not_overwrite(tmp_path: Path) -> None:
    from presence_client_core.models import CollectResult

    transport = FakeTransport([201])
    client = _client(
        tmp_path,
        transport,
        [CollectResult.ok(1.0), CollectResult.error("temporary")],
    )
    client.run_once(NOW)
    assert "foreground" not in transport.sent[1]["fields"]


def test_collector_exception_does_not_crash(tmp_path: Path) -> None:
    config = _config(tmp_path)
    client = PresenceClient(
        config,
        [ExplodingCollector()],
        "pst_test",
        queue=UploadQueue(config.queue.path, config.queue.max_items),
        uploader=Uploader(config.server, "pst_test", transport=FakeTransport([201])),
        logger=logging.getLogger("presence.test"),
    )
    client.run_once(NOW)
    assert client.status()["collectors"]["cpu"] == "error"


def test_unauthorized_stops_uploading_but_keeps_queue(tmp_path: Path) -> None:
    from presence_client_core.models import CollectResult

    transport = FakeTransport([401])
    client = _client(tmp_path, transport, [CollectResult.ok(1.0), CollectResult.ok(None)])
    client.run_once(NOW)

    assert client.status()["auth_failed"] is True
    assert client.status()["queue_size"] > 0
    sent_before = len(transport.sent)
    client.run_once(NOW + 60)
    assert len(transport.sent) == sent_before


def test_forbidden_pauses_upload(tmp_path: Path) -> None:
    from presence_client_core.models import CollectResult

    transport = FakeTransport([403, 201])
    client = _client(tmp_path, transport, [CollectResult.ok(1.0), CollectResult.ok(None)])
    client.run_once(NOW)
    paused_until = client.status()["paused_until"]
    assert isinstance(paused_until, int)
    assert paused_until > NOW

    sent_before = len(transport.sent)
    client.run_once(NOW + 5)
    assert len(transport.sent) == sent_before


def test_rate_limited_waits_retry_after(tmp_path: Path) -> None:
    from presence_client_core.models import CollectResult

    transport = FakeTransport([429, 201])
    client = _client(tmp_path, transport, [CollectResult.ok(1.0), CollectResult.ok(None)])
    client.run_once(NOW)
    assert client.status()["queue_size"] > 0
    client.run_once(NOW + 10)  # 仍在 retry_after 窗口内
    assert client.status()["queue_size"] > 1


def test_queue_survives_restart_and_backfills(tmp_path: Path) -> None:
    from presence_client_core.models import CollectResult

    failing = FakeTransport([500])
    client = _client(tmp_path, failing, [CollectResult.ok(1.0), CollectResult.ok(None)])
    client.run_once(NOW)
    queued = client.status()["queue_size"]
    assert queued > 0

    # 模拟进程重启：新的队列实例读同一个文件。
    transport = FakeTransport([201])
    restarted = _client(tmp_path, transport, [CollectResult.ok(2.0), CollectResult.ok(None)])
    restarted.run_once(NOW + 60)
    assert restarted.status()["queue_size"] <= 1  # 旧条目已补传
    assert any("fields" in item for item in transport.sent)


def test_keyboard_enqueued_when_enabled(tmp_path: Path) -> None:
    from presence_client_core.models import CollectResult

    transport = FakeTransport([201])
    client = _client(
        tmp_path,
        transport,
        [CollectResult.ok(1.0), CollectResult.ok(None)],
        keyboard=True,
        keyboard_receiver=_FakeKeyboard(_keyboard_counts()),
    )
    client.run_once(NOW)
    kinds = [next(iter(item.keys())) for item in transport.sent]
    assert "window_seconds" in transport.sent[-1]
    assert len(transport.sent) >= 3
    assert kinds
    receiver = client._keyboard
    assert isinstance(receiver, _FakeKeyboard)
    assert receiver.started is True
    client.shutdown(send_offline=False)
    assert receiver.stopped is True


def test_keyboard_module_disabled_does_not_start_receiver(tmp_path: Path) -> None:
    config = ClientConfig.from_mapping(
        {
            "server": {"base_url": "https://example.com/api/v1", "device_id": "dev_test"},
            "modules": {"cpu": True, "keyboard": False},
            "queue": {"path": str(tmp_path / "queue.db")},
            "keyboard": {"enabled": True},
        }
    )
    receiver = _FakeKeyboard(_keyboard_counts())
    client = PresenceClient(
        config,
        [],
        "pst_test",
        queue=UploadQueue(config.queue.path, config.queue.max_items),
        uploader=Uploader(config.server, "pst_test", transport=FakeTransport([201])),
        keyboard_receiver=receiver,  # type: ignore[arg-type]
    )
    client.run_once(NOW)
    assert receiver.started is False
    assert client.status()["queue_size"] == 0
    client.shutdown(send_offline=False)
    assert receiver.stopped is False


def test_keyboard_receiver_start_failure_does_not_stop_client(tmp_path: Path) -> None:
    class _BrokenKeyboard(_FakeKeyboard):
        def start(self) -> None:
            raise OSError("port unavailable")

    client = _client(
        tmp_path,
        FakeTransport([201]),
        [CollectResult.ok(1.0), CollectResult.ok(None)],
        keyboard=True,
        keyboard_receiver=_BrokenKeyboard(_keyboard_counts()),
    )
    client.run_once(NOW)
    assert client.status()["queue_size"] == 0
    assert client.status()["keyboard"]["accepted"] == 1
    assert not client._keyboard_started
    client.shutdown(send_offline=False)


def test_shutdown_sends_offline(tmp_path: Path) -> None:
    from presence_client_core.models import CollectResult

    transport = FakeTransport([201])
    client = _client(tmp_path, transport, [CollectResult.ok(1.0), CollectResult.ok(None)])
    client.run_once(NOW)
    client.shutdown()
    assert any("reason" in item for item in transport.sent)


def test_status_never_contains_token(tmp_path: Path) -> None:
    from presence_client_core.models import CollectResult

    client = _client(
        tmp_path, FakeTransport([201]), [CollectResult.ok(1.0), CollectResult.ok(None)]
    )
    status = client.status()
    assert "pst_test" not in str(status)
    assert "token" not in str(status).lower()


def test_status_reports_keyboard_average_and_settle_time(tmp_path: Path) -> None:
    """平均敲击速度进入 status()：值 + 结算时刻；不可用时成对归零。"""
    config = _config(tmp_path, keyboard=True)
    average = FakeAverageCollector(CollectResult.ok(52.0), settled_at=NOW)
    client = PresenceClient(
        config,
        [average],
        "pst_test",
        queue=UploadQueue(config.queue.path, config.queue.max_items),
        clock=Clock(),
        uploader=Uploader(
            config.server, "pst_test", transport=FakeTransport([201]), clock=Clock()
        ),
        logger=logging.getLogger("presence.test"),
    )

    fields = client.collect_fields(NOW)
    assert fields["keyboard_avg_kpm"] == 52.0
    status = client.status()["keyboard"]
    assert status["avg_kpm"] == 52.0
    assert status["avg_settled_at"] == NOW

    # 采样周期未跑满/来源不可用：不能拿上一次的数字冒充当前速度。
    average.result = CollectResult.unavailable("采样周期未满")
    fields = client.collect_fields(NOW + 15)
    assert fields["keyboard_avg_kpm"] is None
    status = client.status()["keyboard"]
    assert status["avg_kpm"] is None
    assert status["avg_settled_at"] is None


def test_status_keyboard_is_null_without_any_keyboard_source(tmp_path: Path) -> None:
    from presence_client_core.models import CollectResult

    client = _client(
        tmp_path, FakeTransport([201]), [CollectResult.ok(1.0), CollectResult.ok(None)]
    )
    assert client.status()["keyboard"] is None

