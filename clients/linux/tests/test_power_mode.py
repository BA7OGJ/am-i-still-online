"""电源模式采集测试：powerprofilesctl 优先、platform_profile 兜底，别猜默认值。"""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import RecordingRunner

from presence_linux.collectors.power_mode import PowerModeCollector, normalize_mode


def _collector(tmp_path: Path, *, output: str = "", error: Exception | None = None):
    profile = tmp_path / "platform_profile"
    runner = RecordingRunner(output, error=error)
    return PowerModeCollector(runner=runner, platform_profile_path=profile), runner, profile


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("performance\n", "performance"),
        ("balanced\n", "balanced"),
        ("power-saver\n", "power-saver"),
        ("POWER-SAVER", "power-saver"),
    ],
)
def test_reads_power_profiles(tmp_path: Path, output: str, expected: str) -> None:
    collector, runner, _ = _collector(tmp_path, output=output)
    result = collector.collect()
    assert result.quality == "ok"
    assert result.value == expected
    assert runner.calls == [["powerprofilesctl", "get"]]


@pytest.mark.parametrize(
    ("content", "expected"),
    [("performance\n", "performance"), ("balanced\n", "balanced"), ("low-power\n", "power-saver")],
)
def test_falls_back_to_platform_profile(
    tmp_path: Path, content: str, expected: str
) -> None:
    collector, _, profile = _collector(tmp_path, error=FileNotFoundError("no pprof"))
    profile.write_text(content, encoding="utf-8")
    result = collector.collect()
    assert result.quality == "ok"
    assert result.value == expected


def test_non_zero_exit_falls_back(tmp_path: Path) -> None:
    collector, _, profile = _collector(tmp_path, error=RuntimeError("exit 1"))
    profile.write_text("balanced\n", encoding="utf-8")
    assert collector.collect().value == "balanced"


def test_unknown_value_is_unavailable_not_guessed(tmp_path: Path) -> None:
    collector, _, _ = _collector(tmp_path, output="turbo\n")
    result = collector.collect()
    assert result.quality == "unavailable"
    assert result.value is None
    assert "未知的电源模式" in (result.reason or "")


def test_empty_output_is_unavailable(tmp_path: Path) -> None:
    collector, _, _ = _collector(tmp_path, output="   \n")
    result = collector.collect()
    assert result.quality == "unavailable"
    assert result.value is None


def test_both_sources_missing_is_unavailable(tmp_path: Path) -> None:
    collector, _, _ = _collector(tmp_path, error=FileNotFoundError("no pprof"))
    result = collector.collect()
    assert result.quality == "unavailable"
    assert result.value is None
    assert "powerprofilesctl 未安装" in (result.reason or "")


def test_garbage_platform_profile_is_unavailable(tmp_path: Path) -> None:
    collector, _, profile = _collector(tmp_path, error=RuntimeError("exit 1"))
    profile.write_text("hyper\n", encoding="utf-8")
    result = collector.collect()
    assert result.quality == "unavailable"
    assert "未知的电源模式" in (result.reason or "")


def test_empty_platform_profile_is_unavailable(tmp_path: Path) -> None:
    collector, _, profile = _collector(tmp_path, error=RuntimeError("exit 1"))
    profile.write_text("\n", encoding="utf-8")
    assert collector.collect().quality == "unavailable"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("Balanced", "balanced"),
        ("power_saver", "power-saver"),
        ("lowpower", "power-saver"),
        ("saver", "power-saver"),
        ("turbo", None),
        ("", None),
    ],
)
def test_normalize_mode(raw: str | None, expected: str | None) -> None:
    assert normalize_mode(raw) == expected


def test_power_profiles_wins_over_platform_profile(tmp_path: Path) -> None:
    collector, _, profile = _collector(tmp_path, output="performance\n")
    profile.write_text("power-saver\n", encoding="utf-8")
    assert collector.collect().value == "performance"
