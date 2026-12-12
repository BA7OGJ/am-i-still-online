"""在线状态采集测试：只读 operstate，零网络请求，不读 SSID。"""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import make_sysfs

from presence_linux.collectors.online import OnlineCollector


def _collect(root: Path):
    return OnlineCollector(sysfs_root=root).collect()


def test_any_non_loopback_up_is_online(tmp_path: Path) -> None:
    root = make_sysfs(
        tmp_path / "net",
        {"lo": {"operstate": "unknown"}, "wlan0": {"operstate": "up"}},
    )
    result = _collect(root)
    assert result.quality == "ok"
    assert result.value is True


def test_loopback_only_is_offline(tmp_path: Path) -> None:
    root = make_sysfs(tmp_path / "net", {"lo": {"operstate": "up"}})
    result = _collect(root)
    assert result.quality == "ok"
    assert result.value is False


def test_all_interfaces_down_is_offline(tmp_path: Path) -> None:
    root = make_sysfs(
        tmp_path / "net",
        {"eth0": {"operstate": "down"}, "wlan0": {"operstate": "dormant"}},
    )
    result = _collect(root)
    assert result.quality == "ok"
    assert result.value is False


def test_missing_operstate_is_offline(tmp_path: Path) -> None:
    root = make_sysfs(tmp_path / "net", {"eth0": {"mtu": "1500"}})
    result = _collect(root)
    assert (result.quality, result.value) == ("ok", False)


def test_uppercase_operstate_is_accepted(tmp_path: Path) -> None:
    root = make_sysfs(tmp_path / "net", {"eth0": {"operstate": "UP\n"}})
    assert _collect(root).value is True


def test_empty_directory_is_offline(tmp_path: Path) -> None:
    (tmp_path / "net").mkdir()
    assert _collect(tmp_path / "net").value is False


def test_non_directory_entries_are_ignored(tmp_path: Path) -> None:
    root = make_sysfs(tmp_path / "net", {"lo": {"operstate": "unknown"}})
    (root / "bonding_masters").write_text("bond0\n", encoding="utf-8")
    assert _collect(root).value is False


def test_missing_root_is_unavailable(tmp_path: Path) -> None:
    result = _collect(tmp_path / "nope")
    assert result.quality == "unavailable"
    assert result.value is None


def test_unreadable_root_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = make_sysfs(tmp_path / "net", {"eth0": {"operstate": "up"}})

    def _boom(*args: object, **kwargs: object) -> list[Path]:
        raise OSError("io error")

    monkeypatch.setattr(Path, "iterdir", _boom)
    result = _collect(root)
    assert result.quality == "unavailable"
    assert result.value is None


def test_only_reads_operstate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """隐私断言：只打开 `operstate`，绝不碰 SSID/BSSID 之类的旁路文件。"""
    root = make_sysfs(
        tmp_path / "net",
        {
            "lo": {"operstate": "unknown"},
            "wlan0": {
                "operstate": "up",
                "wireless": "<DIR>",
                "ssid": "我的家庭WiFi",
                "bssid": "aa:bb:cc:dd:ee:ff",
            },
        },
    )
    opened: list[str] = []
    original = Path.read_text

    def _record(self: Path, *args: object, **kwargs: object) -> str:
        opened.append(self.name)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", _record)
    assert _collect(root).value is True
    assert set(opened) == {"operstate"}


def test_never_reuses_previous_value(tmp_path: Path) -> None:
    root = make_sysfs(tmp_path / "net", {"eth0": {"operstate": "up"}})
    collector = OnlineCollector(sysfs_root=root)
    assert collector.collect().value is True

    (root / "eth0" / "operstate").write_text("down", encoding="utf-8")
    assert collector.collect().value is False
