# 10 — Linux 客户端

> ⚠️ **本文档的范围已收缩（2026-12-12）**：Linux 客户端现只采 `uptime` / `battery` /
> `power mode` / `online` / `last_user_input_at` 五项，前台识别、锁屏、网络类型等
> 采集器已移除。当前实现与验收状态以 [`linux/HANDOFF.md`](../linux/HANDOFF.md) 为准；
> 本文保留作设计背景（第 4 节的前台适配器方案未实现）。


> **状态：⏸ 暂缓（预留）**
>
> 所有者于 2026-12-11 决定**暂停 Linux 客户端开发**，本轮先交付 Windows 客户端。
> 本文档**保留为恢复开发时的规格**，不作废、不删改设计决策（D3 = GNOME + Wayland 仍然有效）。
>
> - 恢复开发时，先读 `presence/PROGRESS.md` 的「暂停记录」与 `presence/clients/linux/` 下的交接摘要，
>   再从本文档第 2 节（适配器架构）继续。
> - 已实现 / 未实现的清单以交接摘要为准；在那之前，本文档描述的是**目标态**，不代表当前代码状态。
> - 恢复前不要按本文档第 10 节验收标准判定「未通过」——那是因为还没做。

### 暂停时的实现状态（2026-12-11）

详细交接见 **`presence/clients/linux/HANDOFF.md`**（文件清单、剩余步骤、偏差、实跑结果）。

| 项 | 状态 |
|---|---|
| 包骨架 / `pyproject` / `config.example.yaml` / `install.sh` / systemd unit | ✅ 完成（`install.sh` 未在 Linux 上执行过） |
| 运行时 `cli`（init/run/status）/ `runtime` / `detect` / `credentials` / `dbus_client` | ✅ 完成 |
| 采集器 cpu / memory / disk / uptime / network / screen_lock / idle | ✅ 完成（`gpu_percent` 本轮不实现） |
| 前台适配器：`x11` 完整、`gnome_wayland`/`kde_wayland` 硬编码 unavailable、`unavailable` 兜底 | ✅ 完成（**未实机验证**） |
| 测试 12 个文件中的 4 个（`config` / `detect` / `x11_foreground` / `wayland_unavailable`） | ✅ **49 passed**，`ruff` 全绿 |
| 其余 8 个测试文件（screen_lock / idle / network / uptime / collectors / credentials / cli / runtime） | ⏳ 未开始（conftest 假件已就绪） |
| X11 / Wayland / SSH / systemd / 与服务端联调的实机验证 | ⏳ 全部未做（需 Linux 实机） |

**恢复开发的第 1 步**：按 `HANDOFF.md` §3 补齐 8 个测试文件，然后跑

```powershell
cd presence\clients\linux
& '..\.venv\Scripts\python.exe' -m pytest        # 基线 49 passed
& '..\..\backend\.venv\Scripts\python.exe' -m ruff check .
```

**两处环境绕行（恢复时要复核）**：`tests/conftest.py` 覆盖了 `tmp_path`、`pyproject.toml` 的
`addopts` 加了 `-p no:cacheprovider` —— 都是本机 Windows 沙箱的 `mkdir(0o700)` 陷阱所致，
不是测试作弊；**上 Linux 后删掉这两处各验一次**。

## 1. 支持范围

| 发行版 | 版本 | 状态 |
|---|---|---|
| Debian | 12 / 13 | MVP 支持 |
| Ubuntu | 22.04 LTS / 24.04 LTS | MVP 支持 |
| Arch Linux | 滚动版 | MVP 支持（依赖版本随时间变化，需 CI 测试） |

桌面环境：GNOME（优先）、KDE Plasma（第二优先）、其他（XFCE/Sway 等）采用通用适配器或标记不可用。

显示协议：X11（完整支持）、Wayland（按合成器能力分级）。

## 2. 架构：采集核心 + 适配器

```
Collector("foreground")
   └─ ForegroundProvider（接口）
        ├─ X11Provider          # python-xlib：_NET_ACTIVE_WINDOW → _NET_WM_PID
        ├─ GnomeWaylandProvider # DBus：org.gnome.Shell.Introspect（需授权）
        ├─ KdeWaylandProvider   # DBus：KWin 脚本 / 官方接口（能力受限）
        └─ UnavailableProvider  # 兜底：返回 quality=unavailable
```

启动时自动探测：`XDG_SESSION_TYPE`、`XDG_CURRENT_DESKTOP`、DBus 服务可用性，选择第一个可用的 provider。配置中可强制指定。

**原则**：适配器只提供"能力"，不做绕过。某 provider 失败时明确返回 `unavailable`，不尝试 `xdotool`/`/proc` 扫描等不安全手段去猜测前台窗口。

## 3. 各采集项实现

| 字段键 | 实现 | 备注 |
|---|---|---|
| `cpu_percent` | `psutil.cpu_percent` | |
| `memory_percent` / `memory_used_mb` | `psutil.virtual_memory()` | |
| `disk_percent` | `psutil.disk_usage('/')` | 可选 |
| `gpu_percent` | NVIDIA：`nvidia-smi`；AMD：`/sys/class/drm/*/device/gpu_busy_percent` | 可选，缺失则 unavailable |
| `uptime_seconds` | `/proc/uptime` | |
| `foreground` | 见第 4 节 | |
| `screen_locked` | GNOME：DBus `org.gnome.ScreenSaver.GetActive`；KDE：`org.freedesktop.ScreenSaver.GetActive`；X11：`xscreensaver-command -time` 或 `loginctl` | 可选 |
| `network_type` | `NetworkManager` DBus 的 `PrimaryConnectionType`（不读 SSID） | 退化：读 `/sys/class/net` 判断 wlan/eth |
| `last_user_input_at` | X11：`XScreenSaverQueryInfo` idle 时间；Wayland：依赖 GNOME Idle Monitor DBus（`org.gnome.Mutter.IdleMonitor`） | Wayland 不可用时 unavailable |
| `keyboard` | 外部统计软件，见 11 | 默认关闭 |

## 4. 前台应用识别细节

### 4.1 X11

```text
root = display.screen().root
active = root.get_full_property(_NET_ACTIVE_WINDOW)
pid = win.get_full_property(_NET_WM_PID)
name = read /proc/<pid>/comm   # 仅进程名，不读 cmdline
→ app_map 映射
```

- 不读取 `WM_NAME` / `_NET_WM_NAME`（窗口标题）。
- 不读取 `/proc/<pid>/cmdline` 与 `exe` 完整路径。
- 无 `_NET_WM_PID` 时标记 `unavailable`。

### 4.2 Wayland（GNOME）

- GNOME 默认不向普通应用开放窗口列表。`org.gnome.Shell.Introspect` 需要授权，且可能返回标题（客户端必须丢弃标题）。
- **策略**：默认 `unavailable`。若用户明确授权（安装一个 GNOME 扩展，只暴露 app_id），则使用该扩展的 DBus 接口。
- 扩展方案作为独立子项目（`clients/linux/gnome-extension/`），在 MVP 之后实施。

### 4.3 Wayland（KDE）

- KWin 提供脚本接口，可由用户安装一个仅输出进程名的 KWin 脚本。
- 同样作为可选适配器，默认不启用。

### 4.4 禁止事项

- 禁止使用 `xdotool getwindowname`、`wmctrl -l` 读取标题。
- 禁止使用全局键盘监听（`/dev/input`、`pynput`、`evdev` 读取按键内容）。
- 禁止在 Wayland 下用 `ptrace`、注入、屏幕截图等方式推断前台窗口。

## 5. 运行方式

- `systemd --user` 服务：`~/.config/systemd/user/presence-client.service`。
- 需要图形会话的采集（前台、锁屏、idle）依赖 `DISPLAY` / `WAYLAND_DISPLAY` / DBus 会话总线；服务单元需 `PassEnvironment=`，或使用 `graphical-session.target` 绑定。
- 非图形会话（SSH 登录）时，前台类字段自动标记 unavailable，其他字段正常上报。

```ini
[Unit]
Description=Presence client
PartOf=graphical-session.target
After=graphical-session.target

[Service]
ExecStart=%h/.local/bin/presence-client run
Restart=on-failure
RestartSec=10

[Install]
WantedBy=graphical-session.target
```

## 6. 配置与 Token

- 配置：`~/.config/presence/config.yaml`（权限 0600）。
- Token：优先 Secret Service（libsecret，via `keyring` 库）；无 Secret Service 时写入 `~/.config/presence/token`（权限 0600），并在日志中提示。
- 安装脚本：`install.sh` 检测发行版与依赖，安装 `python3-venv` 与 `python3-xlib` 等。

## 7. 依赖与安装

| 发行版 | 系统包 |
|---|---|
| Debian/Ubuntu | `python3-venv python3-psutil python3-xlib python3-dbus python3-yaml python3-pip gir1.2-glib-2.0` |
| Arch | `python python-pip python-psutil python-xlib python-dbus python-gobject python-yaml` |

> `python3-yaml` / `python-yaml` 是补上的：client-core 依赖 PyYAML（读配置必需），原表漏列。
> 客户端本身使用独立 venv 安装（`install.sh` 用 venv 而非 pipx），避免污染系统 Python。

## 8. 目录结构

```
clients/linux/
├── presence_linux/
│   ├── __main__.py
│   ├── collectors/
│   │   ├── cpu.py memory.py uptime.py network.py
│   │   ├── foreground/
│   │   │   ├── base.py          # ForegroundProvider 接口
│   │   │   ├── x11.py
│   │   │   ├── gnome_wayland.py
│   │   │   ├── kde_wayland.py
│   │   │   └── unavailable.py
│   │   ├── screen_lock.py
│   │   └── idle.py
│   ├── detect.py                # 会话与桌面探测
│   └── ...                      # 与 client-core 共享
├── gnome-extension/             # 后续子项目
├── systemd/presence-client.service
├── install.sh
└── tests/
```

## 9. 测试策略

| 测试 | 方式 |
|---|---|
| 单元 | 各适配器用模拟 DBus/Xlib 返回值测试解析与脱敏 |
| 集成 | Debian 12 VM + Xvfb（X11 路径）|
| 手动 | GNOME Wayland 实机：验证 `unavailable` 标记正确 |
| 发行版 | GitHub Actions 矩阵：debian:12、ubuntu:24.04、archlinux 容器跑单元测试 |

## 10. 验收标准

- [ ] X11 下切换前台，`display_name` 正确，无标题、无路径。
- [ ] GNOME Wayland 下 `foreground` 为 `unavailable`，页面显示"当前无法获取"，且不影响其他字段。
- [ ] SSH 会话下客户端正常运行，前台类字段为 unavailable。
- [ ] `systemctl --user` 可启停，崩溃后自动重启。
- [ ] 无 root 权限运行。

## 11. 待确认决策

- L1：你日常使用的是 GNOME 还是 KDE？X11 还是 Wayland？（决定 MVP 优先适配器）
- L2：是否接受 Wayland 下前台识别需要安装一个仅输出进程名的 GNOME 扩展（第二阶段）？
- L3：是否需要支持 Arch 之外的 rolling 发行版（如 Fedora）？（建议暂不支持）

## 12. 变更记录

| 日期 | 变更 | 原因 |
|---|---|---|
| 2026-12-11 | 顶部加「⏸ 暂缓（预留）」状态头 + 「暂停时的实现状态」小节 | 所有者决定暂停 Linux 开发，本轮先交付 Windows；文档保留为恢复时的规格 |
| 2026-12-11 | §7 依赖表补 `python3-yaml`/`python-yaml` 与 `python3-pip`/`python-pip` | client-core 依赖 PyYAML，原表漏列；与 `install.sh` 实际安装项对齐 |
| 2026-12-11 | 本节新增 | 供恢复开发时追溯 |
