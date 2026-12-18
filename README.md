# am-i-still-online · 个人状态上报系统

一个**由设备所有者自主控制、能优雅的显示状态**的自部署个人状态页：
朋友打开公开页面，能在几秒内大致判断你现在是否在用手机或电脑、是否适合联系你。


>基于https://github.com/sleepy-project/sleepy#preview    的灵感做的，个人感觉有点重复造轮子了。 
>这个项目使用了大量的agent辅助制作完成，以下是协作开发的模型：gpt 5.6luma（写服务端的core），claude opus5.5提供部分提示词和ui设计（其实是作者的账号被ban了），deepseek 4.1flash 1017（最大的苦力），qwen 4max（打包服务端和调试）  

>参演的agent工具有：deepseek harness，codex，opencode，claude code
这个README是大肥鱼写的喵

> 目标与硬约束见 [`agent.md`](agent.md)；实施文档见 [`docs/`](docs/00-README.md)；
> 跨轮进度与决策见 [`PROGRESS.md`](PROGRESS.md)；界面定制见 [`docs/19-ui-guide.md`](docs/19-ui-guide.md)。

---

## 仓库结构

```
am-i-still-online/
├── agent.md                  # 项目目标与约束（优先级最高）
├── PROGRESS.md               # 跨轮进度、决策与偏差
├── docs/20-acceptance-stage3.md      # 阶段 3 验收报告
├── docs/19-ui-guide.md                     # 公开页 / 管理台的 UI 定制说明
├── README.md                 # 本文件
├── .env.example              # 服务端环境变量模板（入库，无真实值）
├── backend/                  # FastAPI 服务端（SQLAlchemy + Alembic + SQLite）
├── frontend/                 # 两个独立前端入口：公开页 index.html / 管理台 admin.html
├── clients/                  # 四端客户端：core / windows / linux / android
├── clients/windows/          # Windows 客户端
└── docs/                     # 实施文档 00–20（含 api/ 与 clients/ 两个子目录）
```

> `clients/core/` 与 `clients/linux/` 是**兄弟目录**：`clients/linux/pyproject.toml` 里 `pythonpath = ["../core"]`
> 依赖这个布局，别拆散。Windows 端在 `clients/windows/`，它的 `pythonpath`
> 同时写了 `../core` 与 `../../core`，本地与仓库两种布局都能跑。

---

## 前置条件

| 组件 | 版本 | 用途 |
|---|---|---|
| Python | ≥ 3.12 | 服务端与客户端 |
| Node.js | ≥ 20 | 前端构建与测试 |

---

## 快速开始

### 1. 服务端

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"

$env:PRESENCE_DATA_DIR = "..\data"
$env:PRESENCE_ADMIN_TOKEN = "<换成高熵随机串>"
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

启动时自动执行 Alembic 升级与内置字段/设置 seeding（幂等）。

- `http://127.0.0.1:8000/healthz` · `/readyz` · `/docs`
- 管理接口用 `Authorization: Bearer $env:PRESENCE_ADMIN_TOKEN`

### 2. 前端（两个入口）

```powershell
cd frontend
npm install
npm run dev     # 公开页 http://127.0.0.1:5173/ ；管理台 /admin.html
```

| 页面 | 地址 | 说明 |
|---|---|---|
| 公开页 | `/` | 访客看的状态页，无鉴权 |
| 管理台 | `/admin.html` | 粘贴管理员 Token 登录；设备、Token、**键值管理**、**界面在线编辑**、设置、一键控制 |

两个入口**独立打包**，只共享设计令牌（`tokens.css`），互不引用。
改界面看 [`docs/19-ui-guide.md`](docs/19-ui-guide.md)。

### 3. 客户端

**Windows**（`clients/windows`）：

```powershell
cd clients/windows
$env:PYTHONPATH = (Resolve-Path '../../core').Path
..\..\.venv\Scripts\python -m presence_win init --base-url https://<host>/api/v1 `
    --device-id dev_xxxxxxxx --token pst_xxxxxxxx
..\..\.venv\Scripts\python -m presence_win run            # 常驻
..\..\.venv\Scripts\python -m presence_win status         # 本地状态（不含 Token）
```

子命令：`init` / `run` / `status` / `autostart` / `config-gui`。Token 存 Windows Credential Manager，
**永不写入配置文件**。

**键盘状态接入**（`docs/11` §3.5）：默认关闭。启用后客户端**只读** KeyStats 的
`%LOCALAPPDATA%\KeyStats\daily_stats.json` 里的**当日累计敲击总次数**，在本地换算成
`keyboard_active`（布尔，默认 60 秒内 ≥ 50 次）与 `keyboard_rate_kpm`（浮点，次/分钟）两个值上报；
逐键次数与分应用统计在解析阶段就被丢弃，**不装任何键盘钩子**。

```powershell
..\..\.venv\Scripts\python -m presence_win config-gui     # 图形配置（tkinter，无需手改 YAML）
```

**Linux**（`linux`）：

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e core -e linux
cd linux && pytest && ruff check .
```

安装脚本 `linux/install.sh`（Debian/Ubuntu/Arch）与 systemd 单元在 `clients/linux/systemd/`。

---

## Linux 客户端

按 `docs/10` 收缩后的范围，**只采四项**：

| 字段 | 来源 | 缺失时 |
|---|---|---|
| `uptime_seconds` | `/proc/uptime` | `null`（unavailable） |
| `battery_percent` / `charging` | `/sys/class/power_supply` | `null` |
| `power_mode` | `powerprofilesctl`，回退 ACPI `platform_profile` | `null` |
| `online` | `/sys/class/net` 是否有非回环网卡 `operstate=up` | `null` |
| `last_user_input_at`（私有） | Wayland `Mutter.IdleMonitor` / X11 `XScreenSaver` | `null` |

`last_user_input_at` 是服务端判定「正在使用 / 最近使用」的唯一依据：不采它，设备状态只能
判成「无法判断」。它是 `private` 字段（落库、不对外展示）。

另有两类**信号**处理（不改动服务端协议）：

- **挂起**：logind `PrepareForSleep` → 入队 `offline`（`reason="suspend"`）并 flush；
- **关机**：logind `PrepareForShutdown` 或 `SIGTERM`/`SIGINT` → flush 后退出。

进度、剩余待办与已知风险见 [`clients/linux/HANDOFF.md`](clients/linux/HANDOFF.md)。

> 测试规模：**184 个用例**（10 个测试文件：`test_activity` / `test_config` / `test_uptime` /
> `test_battery` / `test_online` / `test_power_mode` / `test_signals` / `test_cli` /
> `test_credentials` / `test_runtime`）。
> 在 Linux 上应全绿；在 Windows 上跑会有 2 条 `0600` 权限断言失败（Windows 没有 POSIX 权限位），
> 属预期，不是缺陷。

## 共享核心 `clients/core/`

配置严格校验、本地脱敏（进程名映射 + 窗口标题清洗）、SQLite 持久队列、防重放上报、
本地回环键盘计数接收端、累计计数→活跃判定的换算（`keyboard_counter`）。版本 **0.1.3**，
改动记录见 [`clients/core/CHANGELOG.md`](clients/core/CHANGELOG.md)，职责与硬约束见 [`clients/core/README.md`](clients/core/README.md)。

平台端**不要**复制核心代码：需要平台差异就新增采集器；改核心接口要同时跑三端测试。

---

## 隐私红线

- **不上传内容**：键盘只收计数（schema 无字符字段）；窗口标题必须经本地清洗
  （敏感词黑名单 / 去路径 / 截断 40 字）后才可能公开，且受服务端 `public_options.show_window_title` 二次把关。
- **不采集**：完整文件路径、进程命令行、浏览器 URL、屏幕内容、SSID/BSSID、短信与通知正文。
- **不伪造**：拿不到数据一律上报 `null`（`unavailable`），绝不复用旧值或填默认值。
- **不装钩子**：不使用 `SetWindowsHookEx`、`pynput`、`/dev/input` 等任何键盘钩子。
  累计计数方式（KeyStats）只读**当日累计敲击总数**，逐键次数与分应用统计在解析阶段丢弃。
- **只输出聚合结论**：键盘对外只有 `keyboard_active`（布尔）与 `keyboard_rate_kpm`（浮点，默认私有），
  不含任何键名、字符、序列或单次事件。
- **公开页只读白名单**：字段级 `privacy=public` + 键级白名单，新增字段默认 `private`。
- **管理 Token** 只存 `sessionStorage`，不写 URL、不进日志。

---

## 测试与静态检查

| 位置 | 命令 | 最近结果 |
|---|---|---|
| `backend/` | `.venv\Scripts\python -m pytest` | **225 passed** |
| `backend/` | `.venv\Scripts\python -m ruff check .` / `-m mypy app` | 全绿 / 35 files no issues |
| `frontend/` | `npm test` / `npm run typecheck` / `npm run build` | **182 passed** / 通过 / 两个入口都产出 |
| 端到端 | `python scripts/dev.py smoke` | **41/41 项通过**（临时实例 + 真 HTTP + 真 SQLite） |
| `clients/core/` | `pytest` / `ruff check .` | **150 passed** / 全绿 |
| `clients/linux/` | `pytest` / `ruff check .` | **184 passed** / 全绿（Windows 上 2 条 0600 断言不适用） |
| `clients/windows/` | `pytest` / `ruff check .` | **201 passed** / 全绿 |
| `clients/android/` | `gradlew.bat :app:testDebugUnitTest` / `:app:lintDebug` | **18 passed**（5 类）/ 0 error（模拟器联调见 `PROGRESS` 第 8–14 轮） |

---

## 文档索引

| 文档 | 内容 |
|---|---|
| [`docs/00`](docs/00-README.md) | 文档索引与阅读顺序 |
| [`docs/03`](docs/03-architecture.md) | 架构与模块划分 |
| [`docs/05`](docs/05-api-spec.md) | API 规格（公开 / 上报 / 管理） |
| [`docs/06`](docs/06-client-protocol.md) | 客户端协议与本地脱敏规则 |
| [`docs/08`](docs/08-privacy-security.md) | 隐私与安全设计（含窗口标题例外条款） |
| [`docs/09`](docs/09-windows-client.md) / [`docs/10`](docs/10-linux-client.md) | 两端客户端实现说明 |
| [`docs/07`](docs/07-activity-analysis.md) | 活动判定（含状态文案规则） |
| [`docs/11`](docs/11-keyboard-stats.md) | 键盘统计接入（KeyStats / 本地推送） |
| [`docs/12`](docs/12-web-ui.md) / [`docs/13`](docs/13-admin-console.md) | 公开页 / 管理台 |
| [`docs/api/README.md`](docs/api/README.md) | **API 入口**：端点清单与实现状态矩阵 |
| [`docs/clients/README.md`](docs/clients/README.md) | **三端接入契约（唯一权威）** |
| [`docs/15`](docs/15-deployment.md) / [`deploy/README.md`](deploy/README.md) | 部署设计与可执行步骤 |
| [`docs/17`](docs/17-testing.md) | 测试矩阵与发布门槛 |
| [`PROGRESS.md`](PROGRESS.md) | 进度 / 决策 / 偏差 / 交接记录 |
| [`docs/19-ui-guide.md`](docs/19-ui-guide.md) | UI 技术栈与定制指南 |

---

## 仓库目录结构

以远端仓库 `origin/main` 为准（`git ls-tree HEAD` 实测，2026-12-12 目录规整后）：

```
presence/
├── backend/                 # FastAPI 服务端：app/ + Alembic 迁移 + tests/
│   ├── app/                 # main/config/db/auth/ingest/analysis/presence/privacy/api
│   ├── migrations/          # Alembic 版本（0001_initial…）
│   ├── Dockerfile           # 非 root（uid 10001）+ 构建期版本注入（BUILD_COMMIT/TIME）
│   └── tests/               # 219 用例（含三端契约测试）
├── frontend/                # Preact + Vite，双入口：index.html（公开页）/ admin.html（管理台）
│   ├── src/components/      # 公开页组件（Hero/DeviceCard/ThemePanel/Footer/VisitorCard/PskReport…）
│   ├── src/admin/           # 管理台（views/ + api.ts + theme.ts + styles/）
│   ├── src/lib/             # theme / inject / visitor / format / debounce
│   └── tests/               # 182 用例（vitest + jsdom）
├── clients/                 # 所有客户端（**四端同级，一条规则**）
│   ├── core/                #   跨平台共享核心 presence_client_core（唯一权威位置）
│   ├── windows/             #   Windows 客户端 presence_win（采集器 + 托盘 + 配置 GUI）
│   ├── linux/               #   Linux 客户端 presence_linux（独立开发线，见 clients/linux/HANDOFF.md）
│   └── android/             #   Android 接入预留（仅契约与目录约定，未实现）
├── docs/                    # 设计文档 00–20
│   ├── 00-README.md         #   总索引与阅读顺序
│   ├── api/README.md        #   API 入口：端点清单 + 实现状态矩阵 + 最小示例
│   ├── clients/             #   三端接入契约（唯一权威）+ android.md
│   ├── 19-ui-guide.md       #   前端技术栈、设计令牌与定制指南（原根目录 UI.md）
│   └── 20-acceptance-stage3.md  # 阶段 3 验收清单（原根目录 ACCEPTANCE-stage3.md）
├── deploy/                  # 部署交付物：OpenResty 站点、离线包使用说明
├── scripts/                 # 运维脚本：dev.py（任务入口）/ smoke.py（端到端冒烟）/ make_deploy_bundle.py
├── docker-compose.yml       # 容器编排（presence-api 单服务，仅监听 127.0.0.1:18080）
├── .env.example             # 环境变量模板（含 BUILD_INFO 版本注入说明）
├── agent.md                 # 给 AI 代理的工作约定（隐私红线、部署硬约束）
├── PROGRESS.md              # 进度 / 决策 / 偏差 / 交接（权威记录）
└── README.md
```

顶层只放「必需且高频」的东西：三个工作文档（`README` / `agent.md` / `PROGRESS.md`）、
编排文件、环境变量模板，以及四个一级目录。**不再有** `config/`（无人读取的规划遗留）
与 `demo/`（静态原型，已由 `frontend/` 取代）。

## 本地工作副本

源码以仓库为准；本地开发目录 `D:\森林status\presence\` 与仓库布局**完全一致**
（2026-12-12 规整后不再有 `clients/core` ↔ `core` 这类映射）：

```
D:\森林status\presence\        # 本地工作副本（与仓库同名同层）
D:\森林status\presence-push\   # 推送用工作副本（git checkout，与仓库同布局）
```

常用命令（Windows / Linux 一致，不需要 `make`）：

```bash
python scripts/dev.py test     # 四套测试 + ruff/tsc
python scripts/dev.py smoke    # 端到端冒烟（临时实例，不碰本地演示库）
python scripts/dev.py check    # 只做静态检查
python scripts/dev.py build    # 构建前端产物
python scripts/dev.py bundle   # 打离线部署包
```

推送走 `presence-push`，不要在本目录 `git init`；
`presence/data/`、`frontend/dist/`、`.venv/`、`node_modules/` 均不纳入版本控制。
