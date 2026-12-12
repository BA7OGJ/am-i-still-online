# status_linux — Presence Linux 客户端

个人状态上报系统的 Linux 端：采集本机少数几项状态 → 队列 → 上报服务端。
共享核心 `presence_client_core` 放在 `core/`，Linux 实现放在 `linux/`，两者是兄弟目录
（`linux/pyproject.toml` 里 `pythonpath = ["../core"]` 依赖这个布局，别拆散）。

## 采集范围（已收缩，只有四项）

| 字段 | 来源 | 缺失时 |
|---|---|---|
| `uptime_seconds` | `/proc/uptime` | `null`（unavailable） |
| `battery_percent` / `battery_charging` | `/sys/class/power_supply` | `null` |
| `power_mode` | `powerprofilesctl`，回退 ACPI `platform_profile` | `null` |
| `online` | `/sys/class/net` 是否有非回环网卡 `operstate=up` | `null` |

另有两条**信号**处理（不改动服务端协议）：

- **挂起**：logind `PrepareForSleep` → 入队 `offline`（`reason="suspend"`）并 flush；
- **关机**：logind `PrepareForShutdown` 或 `SIGTERM`/`SIGINT` → flush 后退出。

## 目录

```
core/                         共享核心：配置、队列、上报、脱敏、键盘接收
  presence_client_core/
  tests/
linux/                        Linux 客户端
  presence_linux/
    collectors/               battery.py  power_mode.py  online.py  uptime.py
    signals.py                logind 监视 + SIGTERM/SIGINT
    runtime.py                装配与主循环（信号事件统一在主线程处理）
    cli.py                     init / run / status
    credentials.py            Secret Service 优先，0600 文件回退
  tests/
  config.example.yaml
  install.sh                  Debian/Ubuntu/Arch
  systemd/presence-client.service
  HANDOFF.md                  ← 当前进度与下一步，先看这个
```

## 隐私红线

不采集窗口标题、进程命令行、文件路径、URL、屏幕内容、SSID/BSSID、键盘内容；
拿不到数据一律上报 `null`，**绝不伪造默认值或复用旧值**。

## 开发

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e core -e linux            # 或 .venv/bin/python -m pip install -e core
cd linux && pytest && ruff check .
```

当前进度、剩余待办与已知风险见 [linux/HANDOFF.md](linux/HANDOFF.md)。
