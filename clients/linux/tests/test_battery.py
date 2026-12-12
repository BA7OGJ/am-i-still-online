"""电池采集测试：假 sysfs，两条字段路径，绝不伪造电量/充电状态。"""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import make_power_supply, make_sysfs

from presence_linux.collectors.battery import (
    BatteryChargingCollector,
    BatteryPercentCollector,
    BatterySample,
    read_battery_sample,
)


def _percent(root: Path) -> object:
    return BatteryPercentCollector(sysfs_root=root).collect()


def _charging(root: Path) -> object:
    return BatteryChargingCollector(sysfs_root=root).collect()


def test_reads_capacity_and_status(tmp_path: Path) -> None:
    root = make_power_supply(tmp_path / "ps", percent="30", status="Discharging")
    percent = _percent(root)
    charging = _charging(root)
    assert percent.quality == "ok" and percent.value == 30
    assert charging.quality == "ok" and charging.value is False


@pytest.mark.parametrize("status", ["Charging", "Full"])
def test_charging_states_map_to_true(tmp_path: Path, status: str) -> None:
    root = make_power_supply(tmp_path / "ps", status=status)
    result = _charging(root)
    assert result.quality == "ok"
    assert result.value is True


@pytest.mark.parametrize("status", ["Discharging", "Not charging", "Unknown"])
def test_non_charging_states_map_to_false(tmp_path: Path, status: str) -> None:
    root = make_power_supply(tmp_path / "ps", status=status)
    result = _charging(root)
    assert result.quality == "ok"
    assert result.value is False


def test_capacity_is_clamped(tmp_path: Path) -> None:
    over = make_power_supply(tmp_path / "ps", percent="150")
    assert _percent(over).value == 100

    under = make_power_supply(tmp_path / "ps2", percent="-7")
    assert _percent(under).value == 0


def test_no_battery_is_unavailable(tmp_path: Path) -> None:
    root = make_sysfs(tmp_path / "ps", {"AC": {"type": "Mains"}})
    for result in (_percent(root), _charging(root)):
        assert result.quality == "unavailable"
        assert result.value is None
        assert "未检测到电池" in (result.reason or "")


def test_missing_directory_is_unavailable(tmp_path: Path) -> None:
    result = _percent(tmp_path / "nope")
    assert result.quality == "unavailable"
    assert result.value is None


def test_missing_status_only_disables_charging_field(tmp_path: Path) -> None:
    root = make_power_supply(tmp_path / "ps", percent="55", status=None)
    assert _percent(root).value == 55
    charging = _charging(root)
    assert charging.quality == "unavailable"
    assert charging.value is None


def test_missing_capacity_falls_back_to_energy(tmp_path: Path) -> None:
    root = make_power_supply(
        tmp_path / "ps",
        percent=None,
        extra={"energy_now": "25000000", "energy_full": "50000000"},
    )
    assert _percent(root).value == 50


def test_missing_capacity_and_energy_is_unavailable(tmp_path: Path) -> None:
    root = make_power_supply(tmp_path / "ps", percent=None)
    result = _percent(root)
    assert result.quality == "unavailable"
    assert result.value is None


def test_garbage_capacity_is_error(tmp_path: Path) -> None:
    root = make_power_supply(tmp_path / "ps", percent="abc")
    result = _percent(root)
    assert result.quality == "error"
    assert result.value is None


def test_permission_denied(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_power_supply(tmp_path / "ps")

    def _deny(*args: object, **kwargs: object) -> list[Path]:
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "iterdir", _deny)
    result = _percent(root)
    assert result.quality == "permission_denied"
    assert result.value is None


def test_reader_is_injectable(tmp_path: Path) -> None:
    """两个采集器共用同一个注入的 reader（与 memory 的模式一致）。"""

    class Reader:
        def __init__(self) -> None:
            self.calls = 0

        def __call__(self) -> BatterySample:
            self.calls += 1
            return BatterySample(percent=88, charging=True)

    reader = Reader()
    percent = BatteryPercentCollector(reader=reader).collect()
    charging = BatteryChargingCollector(reader=reader).collect()
    assert (percent.value, charging.value) == (88, True)
    assert reader.calls == 2


def test_partial_sample_reports_per_field(tmp_path: Path) -> None:
    def reader() -> BatterySample:
        return BatterySample(percent=None, charging=False, reason="电量不可读")

    percent = BatteryPercentCollector(reader=reader).collect()
    charging = BatteryChargingCollector(reader=reader).collect()
    assert percent.quality == "unavailable"
    assert "电量不可读" in (percent.reason or "")
    assert (charging.quality, charging.value) == ("ok", False)


def test_read_sample_prefers_battery_type_over_name(tmp_path: Path) -> None:
    """`type=Battery` 优先，命名前缀只是退化判断。"""
    root = make_sysfs(
        tmp_path / "ps",
        {
            "AC": {"type": "Mains", "capacity": "99"},
            "BATX": {"type": "Battery", "capacity": "42", "status": "Charging"},
        },
    )
    sample = read_battery_sample(root)
    assert sample.percent == 42
    assert sample.charging is True
