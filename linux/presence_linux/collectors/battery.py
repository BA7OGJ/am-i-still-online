"""电池状态采集：直接读 `/sys/class/power_supply`，不依赖 UPower / DBus。

两个字段共用一次读取（与 memory 的两个采集器同一模式）：

- `battery_percent`：0–100 的整数；
- `charging`：是否正在充电（`Charging` / `Full` 视为 True）。这是**服务端已定义的键名**，
  早先的 `battery_charging` 会被服务端按未知字段丢掉。

红线（agent.md §6.3）：没有电池（台式机、虚拟机）或 sysfs 不可读时返回
`unavailable`，**绝不伪造 0 或 False**。

接缝：`sysfs_root` 与 `reader` 均可注入，测试用 tmp 目录伪造 `BAT0` / `AC`。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from presence_client_core.models import CollectResult

DEFAULT_POWER_SUPPLY = "/sys/class/power_supply"

#: sysfs `status` 取值 → 是否在充电（`Unknown` 明确不算充电，但仍可用）。
_CHARGING_STATES = frozenset({"charging", "full"})


class BatteryUnavailable(RuntimeError):
    """没有电池或关键文件缺失（→ unavailable，不是错误）。"""


@dataclass(frozen=True, slots=True)
class BatterySample:
    """一次读取的结果；两个字段各自可能缺失。"""

    percent: int | None
    charging: bool | None
    reason: str | None = None


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").strip()


def _is_battery(entry: Path) -> bool:
    """判定电源设备是否为电池：优先 `type`，退化到命名前缀（BAT0/BAT1…）。"""
    try:
        if _read_text(entry / "type").lower() == "battery":
            return True
    except OSError:
        pass
    return entry.name.upper().startswith("BAT")


def _percent(entry: Path) -> int | None:
    """`capacity` 优先；缺失时用 `energy_now / energy_full` 折算。"""
    try:
        capacity = _read_text(entry / "capacity")
    except OSError:
        capacity = ""
    if capacity:
        try:
            value = int(float(capacity))
        except ValueError as error:
            raise ValueError(f"capacity 不是数值：{capacity!r}") from error
        return max(0, min(100, value))

    try:
        now = float(_read_text(entry / "energy_now"))
        full = float(_read_text(entry / "energy_full"))
    except (OSError, ValueError):
        return None
    if full <= 0:
        return None
    return max(0, min(100, int(now / full * 100)))


def _charging(entry: Path) -> bool | None:
    try:
        status = _read_text(entry / "status").lower()
    except OSError:
        return None
    if not status:
        return None
    return status in _CHARGING_STATES


def read_battery_sample(root: str | Path = DEFAULT_POWER_SUPPLY) -> BatterySample:
    """默认实现：扫描 `sysfs_root`，取第一块电池。

    抛出：`BatteryUnavailable`（无电池）、`PermissionError`、`ValueError`（内容非法）。
    """
    base = Path(root)
    try:
        entries = sorted(base.iterdir())
    except PermissionError:
        # 明确区分「没权限」和「没有电池」，前者报 permission_denied。
        raise
    except FileNotFoundError as error:
        raise BatteryUnavailable(f"电源目录不存在：{base}") from error
    except OSError as error:
        raise BatteryUnavailable(f"电源目录不可读：{type(error).__name__}") from error

    batteries = [entry for entry in entries if entry.is_dir() and _is_battery(entry)]
    if not batteries:
        raise BatteryUnavailable("未检测到电池")

    entry = batteries[0]
    percent = _percent(entry)
    charging = _charging(entry)
    if percent is None and charging is None:
        raise BatteryUnavailable(f"电池 {entry.name} 的 capacity/status 均不可读")
    return BatterySample(percent=percent, charging=charging)


class _BatteryCollector:
    """两个字段共用：读取 → 分类为 CollectResult。"""

    module = "battery"
    interval_seconds = 30

    def __init__(
        self,
        *,
        sysfs_root: str | Path = DEFAULT_POWER_SUPPLY,
        reader: Callable[[], BatterySample] | None = None,
    ) -> None:
        if reader is not None:
            self._reader = reader
        else:
            self._reader = lambda: read_battery_sample(sysfs_root)

    def _sample(self) -> tuple[BatterySample | None, CollectResult | None]:
        try:
            return self._reader(), None
        except BatteryUnavailable as error:
            return None, CollectResult.unavailable(str(error))
        except PermissionError:
            return None, CollectResult.permission_denied("读取电池状态被拒绝")
        except ValueError as error:
            return None, CollectResult.error(f"电池状态内容非法：{error}")
        except OSError as error:
            return None, CollectResult.error(f"读取电池状态失败：{type(error).__name__}")


class BatteryPercentCollector(_BatteryCollector):
    """`battery_percent`：0–100 整数。"""

    key = "battery_percent"

    def collect(self) -> CollectResult:
        sample, failure = self._sample()
        if failure is not None:
            return failure
        assert sample is not None
        if sample.percent is None:
            return CollectResult.unavailable(sample.reason or "电池电量不可用")
        return CollectResult.ok(sample.percent)


class BatteryChargingCollector(_BatteryCollector):
    """`charging`：是否在充电（键名以服务端字段表为准）。"""

    key = "charging"

    def collect(self) -> CollectResult:
        sample, failure = self._sample()
        if failure is not None:
            return failure
        assert sample is not None
        if sample.charging is None:
            return CollectResult.unavailable(sample.reason or "电池充电状态不可用")
        return CollectResult.ok(sample.charging)
