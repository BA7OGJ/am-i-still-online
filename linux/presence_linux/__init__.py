"""Presence Linux 客户端。

职责边界与 `presence_client_core` 一致：只做**采集、脱敏、上报**（docs/06 §1）。

当前采集范围（docs/10 收缩后）：

- `uptime_seconds`：`/proc/uptime`；
- `battery_percent` / `battery_charging`：`/sys/class/power_supply`；
- `power_mode`：`powerprofilesctl`（失败回退 ACPI `platform_profile`）；
- `online`：是否有非回环网卡 up（零网络请求）。

信号：挂起（logind `PrepareForSleep`）与关机（`PrepareForShutdown` / SIGTERM）
都会先尽力 flush 队列，再按需入队 `offline` 事件；与服务端的通信协议未改动。

隐私红线（agent.md §6，最高优先级）：
- 不采集任何窗口标题、进程命令行、文件路径、URL，也不读屏幕内容；
- 不读 SSID/BSSID，不做任何全局键盘监听；
- 拿不到数据就上报 `null`（unavailable），绝不伪造默认值或返回旧值冒充新值。
"""

__version__ = "0.1.0"
