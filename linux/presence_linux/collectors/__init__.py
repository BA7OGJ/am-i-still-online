"""Linux 采集器集合（每个采集器实现 core 的 `Collector` 协议）。

当前范围（docs/10 收缩后只留四项状态）：

- `uptime`：`/proc/uptime`；
- `battery`：`/sys/class/power_supply`（电量 + 是否充电），不依赖 UPower/DBus；
- `mode`：电源模式（`powerprofilesctl`，失败回退 ACPI `platform_profile`）；
- `online`：本机是否有非回环网卡 up（零网络请求）；
- `last_input`：最近一次用户输入时间（Wayland Mutter IdleMonitor / X11 XScreenSaver），
  服务端用它判定「正在使用 / 最近使用」，没有它设备状态只能判成未知。

所有外部依赖（sysfs / proc / 子进程）都留有可注入接缝，便于单元测试驱动。
"""

from __future__ import annotations

from .activity import ActivityCollector
from .battery import BatteryChargingCollector, BatteryPercentCollector
from .online import OnlineCollector
from .power_mode import PowerModeCollector
from .uptime import UptimeCollector

__all__ = [
    "ActivityCollector",
    "BatteryChargingCollector",
    "BatteryPercentCollector",
    "OnlineCollector",
    "PowerModeCollector",
    "UptimeCollector",
]
