# 09 — Windows 客户端

## 1. 范围

- 支持：Windows 10 22H2、Windows 11（x64）。
- 语言：Python 3.12，依赖 `psutil`、`pywin32`（或 `ctypes`）、`pystray`、`Pillow`（托盘图标）。
- 打包：PyInstaller 单目录；提供 `install.ps1` 与卸载脚本。

## 2. 采集项与实现方式

| 字段键 | 数据来源 | 备注 |
|---|---|---|
| `online` | 客户端心跳 | 由上报本身体现 |
| `cpu_percent` | `psutil.cpu_percent(interval=None)` | 构造时预热；采样窗口由 `collect_interval_seconds` 决定 |
| `memory_percent` / `memory_used_mb` | `psutil.virtual_memory()` | 私有字段 |
| `disk_percent` | `psutil.disk_usage(system_drive)` | ✅ 已实现；可选，默认关闭 |
| `gpu_percent` | —（客户端无采集器） | ❌ 服务端已于 2026-12-12 移除该字段：`backend/app/db/seed.py` 不再内置，且启动时会清理已删除的内置字段；客户端也从未实现采集器（`runtime.py` 把 `gpu` 列入 `UNSUPPORTED_MODULES`），因此该模块**保留但启用不会上报** |
| `uptime_seconds` | `GetTickCount64()` via ctypes | 私有字段 |
| `foreground` | `GetForegroundWindow` → `GetWindowThreadProcessId` → 进程名 | 见第 3 节 |
| `screen_locked` | 见第 4 节 | |
| `network_type` | 适配器与 WLAN API 判断类型，**不读 SSID** | 输出 `wifi` / `wired` / `none` / `unknown`；越界值一律收敛为 `unknown` |
| `last_user_input_at` | `GetLastInputInfo` | `now - idle_ms` |
| `keyboard_active` / `keyboard_rate_kpm` | 只读 KeyStats 当日累计敲击数（`docs/11` §3.5） | 布尔值 public、速率 private；窗口默认 60 秒 / 阈值 50 次 |
| `keyboard_last_1m` 等 | 外部软件 HTTP 推送（`docs/11` 方式 A） | 与上面是两条独立来源，由 `keyboard.source` 选择 |

## 3. 前台应用识别

```text
GetForegroundWindow()
  → GetWindowThreadProcessId(hwnd) → pid
  → OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, pid)
  → QueryFullProcessImageNameW → 取 basename（如 Code.exe）
  → 丢弃完整路径
  → 查 app_map → (display_name, category)

（仅当 show_window_title: true）
  → GetWindowTextW(hwnd) → sanitize_window_title() → title（≤40 字）
```

规则：

- 只取可执行文件名上传，**完整路径永不离开进程**。
- 窗口标题默认**不读**：`show_window_title: false` 时连 `GetWindowTextW` 都不调用；
  打开后也必须经 `sanitize_window_title` 清洗（敏感词/路径/URL/超长一律丢弃），详见 `docs/08 §4`。
- 系统进程（`ShellExperienceHost.exe` 等）走 `hidden_apps`，返回 `foreground=null`。
- 无权限打开进程（如提权窗口）：`quality=permission_denied`，显示"未知应用"，**不伪造**。
- 仅在句柄或进程名变化时产生 `foreground_category_changed` 事件。
- 分类：`work` / `chat` / `entertainment` / `browse` / `other`；标题里的关键词可在**本机**纠偏分类
  （如标题含 YouTube → `entertainment`），关键词本身不上传。

> 全部使用只读 API，**不使用键盘钩子**（`SetWindowsHookEx`）。这是硬性约束。

## 4. 屏幕锁定检测

当前实现采用 `OpenInputDesktop` 轮询：调用成功表示未锁定，失败表示锁定（`screen_locked=true`）。
采集时会将该布尔值作为普通成功结果上报，尚未通过 core 的 `Quality` 表达 `approximate`；该值只能作为近似信号理解。

采集周期由 `collect_interval_seconds` 控制；要满足锁屏后 ≤10 秒上报，配置必须设为 10 秒或更短，并考虑上报网络与队列延迟。当前尚未实现首选的 `WTSRegisterSessionNotification` 事件驱动方案，列为后续增强。

## 5. 键盘活动接入

见 `11-keyboard-stats.md` 与 `11` §3.5。两条来源由 `keyboard.source` 选择，**两条都要求
`modules.keyboard: true` 且 `keyboard.enabled: true`**（同时为真才生效）：

| `keyboard.source` | 实现 | 说明 |
|---|---|---|
| `http`（代码默认） | `presence_client_core.keyboard_ingest.KeyboardReceiver` | 只监听 `127.0.0.1:17891/counts`，由外部软件 POST 聚合计数 |
| `keystats` | `presence_win.collectors.keyboard` | 只读 KeyStats 数据（v1.0.2 的 `key-stats.db` **或** demo 版的 `daily_stats.json`，按路径自动识别），本地算差值 |
| `both` | 上面两者 | 任一路径有数据即可 |

方式 B 的输出**只有两个值**：`keyboard_active`（布尔，默认 60 秒内 ≥ 50 次）与
`keyboard_rate_kpm`（浮点，次/分钟）。读取在 `json` 解析阶段就丢弃 `keyPressCounts`（逐键次数）
与 `appStats`（分应用统计），客户端**不安装任何键盘钩子**、不接触字符或按键序列。

图形配置（无需手改 YAML）：

```powershell
presence-client config-gui            # tkinter 窗口，改 keyboard 段 + modules.keyboard
presence-client config-gui --config <path>
```

界面校验：`source` 三选一、阈值 1–100000、窗口 60–3600、选 KeyStats 时路径不能为空、
路径里出现 `pst_` 直接拒绝；保存为原子写入（`*.tmp` + `os.replace`），坏 YAML 不覆盖。
保存会重新序列化整份 YAML：**文件头注释保留（含 Token 提醒），段内注释不保留**；无改动不重写。

## 6. 托盘与交互

| 菜单 | 行为 |
|---|---|
| 状态：已连接 / 离线（队列 N 条） | 只读 |
| 暂停上报 15 分钟 / 1 小时 / 直到恢复 | 本地暂停，不调用服务端 |
| 立即上报 | 触发一次上传 |
| 打开本地状态页 | `127.0.0.1:17890` |
| 打开配置文件 / 日志目录 | 系统默认程序 |
| 退出 | 有队列时提示 |

> "本地暂停"与服务端"一键停止"（`enabled=false`）互补。

## 7. 开机自启

- 默认：当前用户"启动"文件夹快捷方式（无需管理员）。
- 可选：任务计划程序，"用户登录时"触发，延迟 30 秒，无需管理员。
- **不做 Windows 服务**：服务运行在会话 0，无法读取前台窗口与用户输入时间。

## 8. 配置与 Token

- 配置：`%APPDATA%\presence\config.yaml`。
- Token：Windows Credential Manager，目标名 `presence:<device_id>`；配置文件只放 `device_id`。
- 首次配置：当前 CLI 使用参数式 `presence-client init`，不提示交互输入。

## 9. 目录结构（当前实现）

```
clients/windows/
├── presence_win/
│   ├── __main__.py / __init__.py
│   ├── win32.py
│   ├── collectors/ (cpu, memory, disk, foreground, screen_lock, network, last_input, uptime,
│   │                keyboard ← KeyStats 累计计数 + 平均敲击速度（每分钟结算）, guard)
│   ├── runtime.py / cli.py
│   ├── keyboard_settings.py  # 键盘配置的纯逻辑（读写/校验，无 tkinter）
│   ├── client_settings.py    # 服务器地址/设备 ID/Token/连通性探测（纯逻辑，无 tkinter）
│   ├── desktop.py            # 无控制台启动 / .NET 托盘 / 原生通知（纯逻辑 + 注入点）
│   ├── control.py            # 托盘 → 采集主循环的本地命令通道（JSON 行文件）
│   ├── gui.py                # 客户端配置窗口（tkinter；导入时不建窗）
│   ├── credentials.py / tray.py / autostart.py
├── launcher.py            # PyInstaller 预留入口（本轮未打包；源码入口是包内相对导入，不能直接当脚本）
├── tests/ (conftest.py + collectors/config/credentials/runtime_cli/foreground_privacy
│           + keyboard_collector/keyboard_settings)
├── pyproject.toml
└── config.example.yaml
```

当前尚无 `installer/`，PyInstaller 打包、安装与卸载脚本未实现。

## 10. 验收标准

自动化测试已覆盖采集映射、异常质量、前台隐私、配置开关、离线入队与按 seq 补传；Windows 客户端 pytest / Ruff 结果以 `presence/PROGRESS.md` 的最新记录为准。

- [ ] ⏸ 实机：切换到 VS Code，上报 `display_name=VS Code`，无标题、无路径。
- [ ] ⏸ 实机：锁屏后 ≤ 10 秒上报 `screen_locked=true`（配置采集间隔 ≤10 秒）。
- [x] ✅ 自动化：断网入队、恢复后按 seq 补传且无重复 seq。
- [ ] ⏸ 实机：常驻内存 < 60 MB，空闲 CPU < 1%。
- [x] ✅ 自动化：关闭"前台应用"模块后，不会采集/上报 `foreground` 字段。
- [ ] ⏸ 实机：无管理员权限可运行。

## 11. 待确认决策

- W1：是否需要 GPU 采集？（建议可选，仅 NVIDIA；当前未实现）
- W2：打包单目录还是单文件？（建议单目录，便于排错；当前尚未打包）
- W3：Rust 迁移是否作为 v2 目标？（见 02 第 3 节）

## 12. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v0.2 | 2026-12-11 | 按当前 Windows 客户端代码同步采集项、锁屏轮询语义、键盘接收端启停条件、目录结构与验收状态；明确 GPU、安装器与实机验收尚未完成。 |
| v0.3 | 2026-12-11 | `network_type` 补全第四值 `unknown`；§9 目录补 `launcher.py`（打包预留入口）。实测基线：pytest **61 passed**、ruff 全绿；同轮修掉 `init --help` 因 help 串裸 `%APPDATA%` 触发的 argparse 崩溃。 |
| v0.4 | 2026-12-11 | §3 补窗口标题分支：`show_window_title: true` 时才调 `GetWindowTextW`，经 `sanitize_window_title` 清洗后作为 `foreground.title` 上报；标题关键词仅在本机纠偏分类 |
| v0.5 | 2026-12-12 | §2 `gpu_percent` 行改为「服务端已于 2026-12-12 移除该字段」：`backend/app/db/seed.py` 不再内置，启动时会清理已删除的内置字段；客户端无采集器，`modules.gpu` 为保留项，启用也不上报。 |
| v0.6 | 2026-12-12 | §2/§5 新增键盘活动接入（`docs/11` 方式 B）：只读 KeyStats `daily_stats.json` 的当日累计 `keyPresses`，本地换算成 `keyboard_active`（bool, public）与 `keyboard_rate_kpm`（float, private）；`keyboard.source` 三选一，`config-gui` 提供图形配置；§9 目录补 `collectors/keyboard.py`、`keyboard_settings.py`、`gui.py` 与两个测试文件。 |

| v0.7 | 2026-12-12 | §2/§5 增补平均敲击速度：新增采集器 `keyboard_avg_kpm`（`interval_seconds=60`），
由 core 的 `MinuteAverage` 每满 `keyboard.sample_seconds`（默认 60）结算一次；说明该配置键**目前只能手改 YAML**，
`config-gui` 仍未暴露（Python 3.12 无 tkinter 时 GUI 本就不可用）。 |

| v0.8 | 2026-12-12 | `config-gui` 从「只管键盘」扩成**客户端配置窗口**：
① 服务器地址 + 设备 ID；② Token 输入（只写系统凭据库，支持查看/移除）；
③ 打开窗口即自动探测连接状态（无鉴权 `/healthz` + 带 Token 的 `server-time`，
失败按 401/404/429 给出中文原因）；④ 补上「平均速度采样周期（30–600）」。
逻辑抽到 `client_settings.py`（不依赖 tkinter，可单测），`gui.py` 只负责画窗户。
**踩坑记录**：单元测试曾把假 Token 写进本机真实凭据库，覆盖了正在用的设备 Token；
现在测试统一注入假凭据库（`monkeypatch`），并在用例注释里写明原因。 |

| v0.9 | 2026-12-12 | 桌面集成（所有者要求「GUI 无命令行启动；关窗后弹原生通知 + 托盘图标；可直接调 .NET」）：
① `config-gui --detach` 用 **pythonw** 起窗口，命令行不留黑框；
② 关窗后由 `desktop.on_window_closed()` 探测采集是否有在跑，再拉起
   **PowerShell + System.Windows.Forms.NotifyIcon** 托盘（不新增 Python 依赖）并弹一次原生气泡：
   在采集 →「正在后台采集…」；没在跑 →「采集没有运行」，菜单里多出「启动采集」；
③ 托盘菜单：打开配置（pythonw）/ 查看状态（气泡显示设备、队列、鉴权）/ 启动采集（仅未运行时）/ 退出托盘，
   双击图标等同「打开配置」；
④ 新增 `presence_win tray` 子命令，可手动把托盘找回来。
**实现约定**：托盘脚本文本由 `build_tray_script()` 纯函数生成（可断言、可人工排查），
落盘位置按 `%LOCALAPPDATA%` → `%APPDATA%` → **配置文件所在目录** → 临时目录逐级做**写入探测**，
因为受限会话里 `%LOCALAPPDATA%` 可能不可写（本机实测：AppData 整个不可写，回退到配置目录后才生效）。
`run` 内嵌的 pystray 托盘（暂停/立即上报）保持不变，两者职责不同：能改运行时状态的是 pystray，
负责「关窗后常驻 + 打开配置」的是 .NET 托盘。 |

| v0.10 | 2026-12-12 | **`run` 也带托盘了**，不再依赖会失败的 pystray：
① `run` 启动时先 `desktop.ensure_tray()`，失败才退回 pystray；退出时 `stop_tray()` 收掉图标
（避免留下一个写着「后台采集中」的僵尸图标）；
② 单实例：托盘脚本内 `Local\presence-tray-icon` 互斥锁 + `tray.pid` 文件双重保证，
GUI 关窗与 `run` 启动不会叠出两个图标；
③ 新增本地控制通道 `control.py`（JSON 行文件）：托盘菜单的「暂停 15 分钟 / 立即上报 /
停止采集」通过 `pythonw -m presence_win control <cmd>` 写命令，采集主循环每 tick
`drain()` 执行；命令带时间戳（>5 分钟丢弃）、白名单（pause/resume/flush/quit）、
读后立刻截断（不重复执行）；
④ 新增 `presence_win control` 子命令，命令行也能做同样的操作；
⑤ 真机实测：`run` → 托盘出现（`tray.pid`=18340）；`control pause` → 文件被采集进程取走；
`control quit` → 采集进程 10 秒内干净退出、托盘同步消失、`tray.pid` 清理。 |
