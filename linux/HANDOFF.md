# Linux 客户端 · 开发交接（2026-12-11 第二轮，按所有者指令暂停：笔记本快没电）

> 范围：本仓库的 `linux/` + `core/presence_client_core/config.py`（只加键）。
> 仓库：`git@github.com:BA7OGJ/am-i-still-online.git`（`main`）。工作区根目录即项目根，不再有 `presence/` 层级。
> 本轮做的是**采集范围收缩**：只采 `uptime` / `battery` / `power mode` / `online`，
> 并捕获**挂起**与**关机**信号；与服务端的通信协议一个字节没改。
> **当前状态：源码已全部改完，测试写了 5 个新文件、3 个待补，pytest/ruff 本轮还没跑过。**

---

## 1. 本轮所有者的决定（已确认，别再改口径）

| 问题 | 决定 |
|---|---|
| `change mode` 是什么 | **电源模式** `performance` / `balanced` / `power-saver`（只上报，不做切换命令） |
| `online` 判定口径 | **本地有非回环网卡 `operstate=up`** 即在线；纯 sysfs，零网络请求 |
| 无关采集器怎么处理 | **删干净**；core **只做增量**（新增 `battery`/`mode`/`online` 三个键，已有键一个不动） |
| 挂起/关机信号机制 | **SIGTERM/SIGINT + logind `PrepareForSleep`/`PrepareForShutdown`**（`gdbus monitor` 子进程，不引入 dbus-python） |

---

## 2. 已完成（磁盘上已经是这个状态）

### 2.1 core（增量）

- `core/presence_client_core/config.py`：`MODULE_KEYS` 追加 `"battery"`、`"mode"`、`"online"`。
  其余一行未动 → Windows 客户端行为不变。

### 2.2 linux 包

| 路径 | 状态 |
|---|---|
| `presence_linux/collectors/uptime.py` | 保留未改（`uptime_seconds`） |
| `presence_linux/collectors/battery.py` | **新增**：`BatteryPercentCollector`（`battery_percent`）+ `BatteryChargingCollector`（`battery_charging`），共用一次 sysfs 读取；`capacity` 缺失回退 `energy_now/energy_full`；无电池→unavailable、内容非法→error、权限→permission_denied |
| `presence_linux/collectors/power_mode.py` | **新增**：`powerprofilesctl get` 优先 → ACPI `platform_profile` 兜底；`normalize_mode()` 归一 `low-power`→`power-saver`；识别不了一律 unavailable（不猜默认值） |
| `presence_linux/collectors/online.py` | **新增**：`/sys/class/net` 里除 `lo` 外任意网卡 `operstate=up` → True；只有 lo/全 down → **False（明确结论）**；目录不可读 → unavailable |
| `presence_linux/signals.py` | **新增**：`parse_logind_line()` 解析 gdbus 行；`Signals` 事件汇总（`SimpleQueue` + `threading.Event`）；`LogindWatcher`（gdbus 子进程 + 读线程，缺失自动降级）；`install_shutdown_handlers()` 把 SIGTERM/SIGINT 映射成退出请求 |
| `presence_linux/runtime.py` | **重写**：`build_collectors()` 只装配 4 项（路径/子进程全可注入）；自建主循环（不再用 core 的 `run_forever`），每 tick 取一次事件 → 挂起时 `enqueue_offline(reason="suspend")` + flush；退出走 `client.shutdown(send_offline=True)`；**所有 sqlite 操作留在主线程** |
| `presence_linux/cli.py` | 去掉 `--foreground-provider` 与 `detect` 依赖；`init` 生成的配置只开 4 个模块，不再写 `app_map`/`hidden_apps`/`default_category` |
| `presence_linux/__init__.py` | 文档字符串按新范围重写（隐私红线改成"不采标题/命令行/路径/SSID"） |
| `config.example.yaml` | 按新范围重写（4 开 9 关，删 `app_map`/`hidden_apps`） |
| `install.sh` | 系统包裁到 `python3-venv python3-pip python3-yaml libglib2.0-bin`（Arch：`python python-pip python-yaml glib2`）；venv 探测改成 `import yaml` |
| `systemd/presence-client.service` | 挂到 `default.target`（不再需要图形会话）；加 `KillSignal=SIGTERM`、`TimeoutStopSec=20`；删 `PassEnvironment`（不再需要 DISPLAY/DBUS） |
| `pyproject.toml` | 去掉 `psutil` 依赖；去掉 `-p no:cacheprovider`（Windows 绕行，已按旧文档 §7.4 还原）；ruff per-file-ignores 改成 `power_mode.py` / `signals.py` 的 S603/S607 |

### 2.3 已删除（彻底删干净，不是注释掉）

`presence_linux/detect.py`、`presence_linux/dbus_client.py`、
`presence_linux/collectors/{cpu,memory,disk,network,screen_lock,idle}.py`、
`presence_linux/collectors/foreground/`（整目录）、
`tests/{test_detect,test_x11_foreground,test_wayland_unavailable}.py`。

> 注意：`detect.py` 的删除意味着**前台识别整条线（X11/Wayland provider）已经不在这个客户端里**，
> 若以后要恢复需要回到本轮之前的提交/备份。

### 2.4 测试（写了 5 个，还差 3 个）

已写：`tests/conftest.py`（重写）、`test_uptime.py`（8）、`test_battery.py`（17）、
`test_online.py`（11）、`test_power_mode.py`（21）、`test_signals.py`（21）。

`pytest --collect-only` 实测：**83 个用例可被收集，无 import 错误**（含尚未改的 `test_config.py` 5 例）。

---

## 3. 未完成（下一轮按这个顺序接着做）

1. **改 `tests/test_config.py`**：旧的 5 例还在断言 `modules.cpu/memory/foreground...` 都是 True，
   现在示例配置里这些是 False、`battery/mode/online` 是 True → 必须重写这 5 个断言。
2. **补 3 个测试文件**：
   - `test_credentials.py`：假 keyring get/set/delete、keyring 抛错→文件回退 + `caplog` warning + `stat` 断言 0600、空 Token/含换行→`CredentialError`、`PRESENCE_HOME` 覆盖、**日志里不出现 Token 本体**；
   - `test_cli.py`：三个子命令 `--help` 冒烟、`status` JSON 不含 Token、`init` 缺参→退出码 2、配置已存在无 `--force`→2、`register_device` 假 opener 覆盖 HTTPError/URLError/非 JSON/缺字段、`build_config_mapping` 只含 4 个模块且无 token 键；
   - `test_runtime.py`：`RecordingTransport(statuses=[None, ...])` → 断网入队、恢复补传、队列清空；`build_collectors()` 按开关装配（4 项→5 个采集器）、注入路径生效；`status()` 无 Token；`run(once=True)` 只跑一轮；**挂起事件 → offline 事件真的被发出**（用 `Signals.push("suspend")` + `queue` 预置后跑 `run(max_ticks=1)` 断言上传内容）。
3. **跑全量回归**：
   ```bash
   cd /home/ba7ogj/status_linux/linux
   ../.venv/bin/python -m pytest
   ../.venv/bin/python -m ruff check .
   ```
4. **实机验证**（这台机器就是 GNOME + Wayland，`BAT0` 30%/Discharging、`powerprofilesctl get`=power-saver、`gdbus` 可用）：
   - `presence-client run --once` 看四个字段；
   - 手动 `systemctl suspend` 前盯着日志/队列看是否发 offline；
   - `systemctl --user stop presence-client` 看是否走 SIGTERM 干净退出。
5. **与服务端联调**：`presence/backend` 不在本工作区，需要时先搬过来。

---

## 4. 环境（已就绪，别重建）

- 虚拟环境：`/home/ba7ogj/status_linux/.venv`（Python 3.13.5），已装
  `pytest 9.2.0`、`ruff 0.17.7`、`presence-client-core`（editable）、`PyYAML 6.0.4`。
  - 本包 `presence_linux` **没有** editable 安装，靠 `pyproject.toml` 的 `pythonpath = [".", "../core"]`；
  - 想要 `presence-client` 命令就先 `pip install -e linux`。
- 本机下行约 24–30 kB/s，装 `ruff`（10.7 MB）花了 8 分钟；**别轻易重建 venv**。
- 系统 Python 有 `dbus-python`，但客户端已完全不使用它。

---

## 5. 必须知道的两个风险

1. **服务端字段白名单**：`/fields` 被视为一个整体，服务端返回 400/404/413/422 时 core 会判
   `invalid` 并**整条丢弃**（含同一批里的 `uptime_seconds`）。新增的
   `battery_percent` / `battery_charging` / `power_mode` / `online` 必须先在后端字段表里存在，
   否则这些上报会静默消失。**本轮没有改 core 的这个分类逻辑**（属主明确"通信保持原样"）。
2. **挂起事件的时序**：`PrepareForSleep(true)` 到系统冻结之间可能只有不到一个 tick，
   offline 事件有概率在**恢复之后**才被主循环处理（仍会记录这次挂起，只是时间戳偏后）。
   文档里已按此描述，不要再声称"保证挂起前送达"。

---

## 6. 与旧文档的差异（`docs/10`、`agent.md` 属于旧项目，未随仓库迁移，只作历史参考）

- 不再有 `foreground` / `screen_lock` / `last_input` / `network` / `cpu` / `memory` / `disk` 采集；
- 不再需要 `python3-xlib`、`python3-dbus`、`gir1.2-glib-2.0`、`python3-psutil`；
- `PRESENCE_HOME` 覆盖仍保留（凭据/配置目录）；
- 旧的 `tests` Windows 绕行（覆盖 `tmp_path`、`-p no:cacheprovider`）**已按旧文档 §7.4 还原并删除**。
