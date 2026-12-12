# Linux 客户端 · 开发交接（2026-12-12 更新：测试补完，全绿 + 实机验证通过）

> 范围：本仓库的 `linux/` + `core/presence_client_core/config.py`（只加键）。
> 仓库：`git@github.com:BA7OGJ/am-i-still-online.git`（`main`）。工作区根目录即项目根，不再有 `presence/` 层级。
> 本轮做的是**采集范围收缩**：只采 `uptime` / `battery` / `power mode` / `online`，
> 并捕获**挂起**与**关机**信号；与服务端的通信协议一个字节没改。
> **当前状态：源码完成、测试补完，`linux` 156 passed / `core` 68 passed，两边 `ruff` 全绿；
> 真实硬件上四项状态与 SIGTERM 关机路径均实测通过。剩余的是「挂起实机验证」与「服务端联调」。**

---

## 1. 本轮所有者的决定（已确认，别再改口径）

| 问题 | 决定 |
|---|---|
| `change mode` 是什么 | **电源模式** `performance` / `balanced` / `power-saver`（只上报，不做切换命令） |
| `online` 判定口径 | **本地有非回环网卡 `operstate=up`** 即在线；纯 sysfs，零网络请求 |
| 无关采集器怎么处理 | **删干净**；core **只做增量**（新增 `battery`/`mode`/`online` 三个键，已有键一个不动） |
| 挂起/关机信号机制 | **SIGTERM/SIGINT + logind `PrepareForSleep`/`PrepareForShutdown`**（`gdbus monitor` 子进程，不引入 dbus-python） |

---

## 1.1 采集范围（2026-12-12 第七轮更新）

`uptime_seconds` / `battery_percent` / `charging` / `power_mode` / `online` /
`last_user_input_at`（私有）。最后一项是服务端状态判定的唯一活动依据：不采它，
设备状态恒为 `unknown`（公开页显示「无法判断」）。

## 2. 已完成（磁盘上已经是这个状态）

### 2.1 core（增量）

- `core/presence_client_core/config.py`：`MODULE_KEYS` 追加 `"battery"`、`"mode"`、`"online"`。
  其余一行未动 → Windows 客户端行为不变。

### 2.2 linux 包

| 路径 | 状态 |
|---|---|
| `presence_linux/collectors/uptime.py` | 保留未改（`uptime_seconds`） |
| `presence_linux/collectors/battery.py` | **新增**：`BatteryPercentCollector`（`battery_percent`）+ `BatteryChargingCollector`（`charging`，服务端键名），共用一次 sysfs 读取；`capacity` 缺失回退 `energy_now/energy_full`；无电池→unavailable、内容非法→error、权限→permission_denied |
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

### 2.4 测试（已补完）

| 文件 | 用例 | 覆盖 |
|---|---|---|
| `tests/conftest.py` | — | `make_config` / `make_sysfs` / `make_power_supply` / `make_proc_uptime` / `FakeClock`（含 `advance`）/ `RecordingTransport` / `RecordingRunner` |
| `test_config.py` | 9 | 示例配置只开四项、无 `app_map`/`hidden_apps`、Token 写进 YAML 必须被拒绝、新模块键被 core 接受 |
| `test_uptime.py` | 8 | 正常/小数截断/缺文件/空文件/非法/负数/权限/不复用旧值 |
| `test_battery.py` | 17 | `capacity`+`status`、充电态映射、clamp、无电池、缺 `status`、`energy_*` 回退、非法内容、权限、共用 reader |
| `test_power_mode.py` | 21 | `powerprofilesctl` 优先、`platform_profile` 兜底、`low-power`→`power-saver`、未知值不猜、`normalize_mode` 参数化 |
| `test_online.py` | 11 | 任意网卡 up→True、只有 lo/全 down→False、不可读→unavailable、**只打开 `operstate`（隐私断言）** |
| `test_signals.py` | 21 | logind 行解析、`Signals` 事件队列、SIGTERM 映射、非主线程注册不炸、gdbus 缺失静默降级、watcher 不持有 client |
| `test_credentials.py` | 17 | keyring 优先/缺失/报错回退、0600 断言、Token 不进日志、空值/换行拒绝、删除两后端、`PRESENCE_HOME` |
| `test_cli.py` | 22 | 四个 `--help` 冒烟、`--foreground-provider` 已移除、init 参数校验与落盘 0600、`--force`、`register_device` 五种失败、`status`/`run` 不含 Token |
| `test_runtime.py` | 19 | 五项采集器装配与开关、注入接缝取值、**断网入队→恢复补传→队列清空**、`status()` 无 Token、挂起事件入队 offline+flush、关机事件立即退出、Ctrl-C 干净退出 |

实测（2026-12-12，本机 Linux）：

```
linux:  156 passed in 3.01s     ruff: All checks passed!
core:    68 passed in 3.88s     ruff: All checks passed!
```

### 2.5 core 的额外改动（超出"只加三个键"）

- `_expand()` 现在同时支持 `%VAR%`（Windows 写法）与 `$VAR` / `${VAR}`（POSIX 写法）。
  原实现只在 Windows 上展开 `%VAR%`，Linux 上会留下字面量 → 配置跨平台不可移植。
  对应新增 `test_env_var_expansion_supports_dollar_syntax`。

---

## 3. 剩余待办（代码部分已无欠账）

### 3.1 已实机验证（2026-12-12，本机 GNOME + Wayland / 有电池的笔记本）

| 项 | 结果 |
|---|---|
| 真实硬件采集 | `uptime_seconds=4168`、`battery_percent=53`、`charging=False`、`power_mode='balanced'`、`online=True`，全部 `quality=ok` |
| 端到端 `run`（指向不可达服务端） | 心跳/字段正常入队，退避 5/10/30/60s 符合设计，日志无 Token |
| SIGTERM 关机路径 | 日志出现「收到信号 15，准备退出」→「退出原因：signal」，队列末尾为 `seq=25 kind=offline {"reason":"shutdown"}` |
| logind 订阅可用性 | `gdbus monitor --dest org.freedesktop.login1` 能正常连上并输出信号；watcher 随进程退出干净停止 |

### 3.2 本轮新增已验证（2026-12-12，接入真实后端）

| 项 | 结果 |
|---|---|
| 字段契约对齐 | 服务端字段名是 **`charging`**（不是 `battery_charging`）→ 已改名；`power_mode` 服务端原先不存在 → 已在 `backend/app/db/seed.py` 增 enum 字段 |
| `init --admin-token` 注册 | 走 `POST /api/v1/admin/devices` 成功拿到 `dev_9e7df65e`，Token 落 0600 文件 |
| `run --once` 上报 | `POST /fields` 被接受，`drop_invalid=0`、`queue_size=0` |
| 公开页可见 | `/api/v1/public/presence` 返回 `battery_percent=83.0` / `charging=true` / `online=true` / `power_mode="balanced"` / `uptime_seconds=7915` |
| SIGTERM 关机路径 | 日志「收到信号 15」→「退出原因：signal」；随后公开页 `online=false`、`state=离线`，证明 `offline` 事件被服务端接受并生效 |

### 3.3 仍未做（按优先级）

1. **挂起实机验证**：`systemctl suspend` 前观察是否发出 `offline(reason="suspend")`。
   已知局限（不要美化）：`PrepareForSleep(true)` 到冻结可能不足一个 tick，事件有概率在恢复后才被主循环处理。
2. **systemd unit 实机冒烟**：`install.sh` 或手动装 unit → `systemctl --user enable --now presence-client`，
   验证 `stop` 走 SIGTERM、崩溃后 `Restart=on-failure` 生效、不以 root 运行。
3. **前端两入口联调**：`npm run dev` 下确认公开页卡片对 Linux 设备展示电量/充电/网络/电源模式（组件测试已覆盖，未做浏览器人工确认）。

## 4. 环境（已就绪，别重建）

- 虚拟环境：`/home/ba7ogj/status_linux/.venv`（Python 3.13.5），已装
  `pytest 9.2.0`、`ruff 0.17.7`、`presence-client-core`（editable）、`PyYAML 6.0.4`。
  - 本包 `presence_linux` **没有** editable 安装，靠 `pyproject.toml` 的 `pythonpath = [".", "../core"]`；
  - 想要 `presence-client` 命令就先 `pip install -e linux`。
- 本机下行约 24–30 kB/s，装 `ruff`（10.7 MB）花了 8 分钟；**别轻易重建 venv**。
- 系统 Python 有 `dbus-python`，但客户端已完全不使用它。

---

## 5. 必须知道的两个风险

1. **字段名必须与服务端一致**（本轮实测修正了认识）：服务端 `POST /fields` 对**未知字段**是
   **逐个 rejected、不报错**（响应里 `rejected_fields` 列出），但**已知字段类型/范围错误会让整个请求 422**，
   core 会把 422 判成 `invalid` 并丢弃整条（含同批的 `uptime_seconds`）。
   所以：新增字段名要先对齐 `backend/app/db/seed.py` 的 `BUILTIN_FIELDS`；
   `battery_charging` → `charging` 就是踩过的坑。
2. **挂起事件的时序**：`PrepareForSleep(true)` 到系统冻结之间可能只有不到一个 tick，
   offline 事件有概率在**恢复之后**才被主循环处理（仍会记录这次挂起，只是时间戳偏后）。
   文档里已按此描述，不要再声称"保证挂起前送达"。

---

## 6. 与旧文档的差异（`docs/10`、`agent.md` 属于旧项目，未随仓库迁移，只作历史参考）

- 不再有 `foreground` / `screen_lock` / `last_input` / `network` / `cpu` / `memory` / `disk` 采集；
- 不再需要 `python3-xlib`、`python3-dbus`、`gir1.2-glib-2.0`、`python3-psutil`；
- `PRESENCE_HOME` 覆盖仍保留（凭据/配置目录）；
- 旧的 `tests` Windows 绕行（覆盖 `tmp_path`、`-p no:cacheprovider`）**已按旧文档 §7.4 还原并删除**。
