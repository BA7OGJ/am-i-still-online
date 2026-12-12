# PROGRESS — Personal Presence Dashboard

> 本文件是**跨执行窗口的进度与决策记录**。每轮开始先读本文件；若仓库后续启用了 Git，再配合 `git diff` 避免重复劳动。
> 注：当前 `D:\森林status` **不是 Git 仓库**（`git rev-parse` 失败）。如需版本化请告知，我不擅自 `git init`。
> 最近更新：2026-12-12（W9：`clients/core` 仓库化整理 + 两个运行问题修复）

---

## 1. 当前阶段与总体状态

| 阶段 | 范围 | 状态 |
|---|---|---|
| M0 文档 | `docs/00`–`17` 草案 + `agent.md` | ✅ 完成（草案，待所有者确认决策） |
| 阶段 3 · 服务端 | FastAPI + SQLAlchemy + Alembic + 隐私白名单 | ✅ 完成并通过测试 |
| 阶段 3 · Status Web | Preact + Vite + TS 公开页 | ✅ 完成并通过测试/构建 |
| 阶段 3 · 客户端核心 | `clients/core`（配置/脱敏/队列/上报/键盘接收） | ✅ 完成并通过测试 |
| 阶段 3 · Windows 客户端 | `clients/windows` | ✅ 代码 + 自动化 **65 passed / Ruff 全绿**；`docs/09` v0.5 与实现同步；验收报告 §4 已补全；**实机验收仍待所有者执行** |
| 阶段 3 · Linux 客户端 | `linux/`（本地 `clients/linux`） | ✅ 自动化 **156 用例**（另一条开发线完成，已同步）；实机验证（真实 `systemctl suspend`、systemd user 单元）待做 |
| 阶段 3 · 集成与交付物 | 配置示例、`.env.example`、README、验收报告、docs 同步 | ✅ **完成**（交付物齐全；实机验收与部署属阶段 5） |

**本轮可交付**：服务端 + 前端 + 客户端核心三块，均有自动化测试与命令证据。

> 👉 **下一个对话从这里接手**：见文末 §10「交接：下一步该做什么」。

---

## 2. 已确认的需求决策（用户答复）

| 编号 | 问题 | 结论 |
|---|---|---|
| D2 | 键盘统计软件输出形式 | **尚未确定** → 客户端已实现本地回环 HTTP 接收端；文件轮询方式待软件确定后补（阶段 3 尾部或阶段 4） |
| D3 | Linux 桌面环境与显示协议 | **GNOME + Wayland** → 前台应用默认 `unavailable`，X11 适配器仍实现以便备用 |
| SSE | 实时推送位置 | **阶段 4** → 阶段 3 前端使用 15 秒轮询 + ETag |
| P-1 | 手机平台 | **Android** → 阶段 4 路径，本轮只保留接口与字段 |
| D-L1 | Linux 客户端开发节奏（2026-12-11 新增） | **暂缓**：本轮先交付 Windows；`docs/10` 加了「暂缓（预留）」状态头，设计决策 D3 不变，恢复时按其继续 |
| D-W1 | Windows 客户端范围放宽（2026-12-11 新增） | **接受放宽**以提高效率：`disk` 采集器、完整托盘菜单、任务计划程序自启、交互式 `init` 降级或不做；隐私红线、可注入 Win32、ruff/pytest 全绿**不放宽** |

---

## 3. 已完成内容与验收证据

### 3.1 服务端 `presence/backend/`

运行方式（仅本地开发）：

```powershell
# 依赖安装（首次）
cd presence/backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"

# 测试 / 覆盖率 / 静态检查
.venv\Scripts\python -m pytest
.venv\Scripts\python -m pytest --cov=app --cov-report=term-missing
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m mypy app

# 启动（自动 Alembic 升级 + 内置字段 seeding）
$env:PRESENCE_DATA_DIR="..\data"; $env:PRESENCE_ADMIN_TOKEN="<自选高熵串>"
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

最近一次结果：

| 检查 | 结果 |
|---|---|
| `pytest` | **143 passed** |
| 覆盖率 | **91%**；`app/auth/*` 与 `app/privacy/serializer.py` 100% |
| `ruff check .` | All checks passed |
| `mypy app` | Success: no issues found in 33 source files |
| 真实 uvicorn 冒烟 | `/healthz` 200、`/readyz` 200、创建设备 201、心跳 200、`/fields` 201、`/public/presence` 200 且私有字段未出现 |

实现要点：

- 表结构：`devices`、`device_tokens`、`field_definitions`、`device_fields`、`presence_state`、`activity_events`、`ingest_log`、`settings`。
- 鉴权：设备 Token `pst_` + 32 字节随机，服务端仅存 SHA-256，恒定时间比较；撤销/过期立即 401，设备停用 403。
- 防重放：`X-Timestamp`（±120s）+ `X-Nonce`（16–64 hex，60s 窗口，进程内缓存 + DB 回查）+ `seq` 主键幂等（重复 409）。
- 上报：`heartbeat` / `fields` / `offline` / `keyboard`；`fields` 严格按字段定义校验，整包原子拒绝；未知/hidden 字段忽略并列入 `rejected_fields`。
- 限流：进程内滑动窗口（设备按 device_id、公开按 IP），429 带 `Retry-After`；请求体上限 16 KB（413）。
- 公开序列化：**白名单式**，只输出 `privacy=public` 字段；`foreground.display_name` 默认不公开（`public_options.show_app_name`）。
- 活动判定：`app/analysis/engine.py` 纯函数，覆盖 active/recently_active/idle/locked/offline/unknown、手机分支、总体级别、联系提示、手动覆盖与过期。
- 管理接口（阶段 3 最小集）：设备创建/改、Token 签发/撤销、设置读写（含主题注入校验）、隐私模式、手动状态、一键停报。

### 3.2 前端 `presence/frontend/`

```powershell
cd presence/frontend
npm install
npm run typecheck   # tsc --noEmit
npm test            # vitest run
npm run build
```

| 检查 | 结果 |
|---|---|
| `tsc --noEmit` | 通过 |
| `vitest run` | **43 passed**（5 个测试文件） |
| `vite build` | 成功；JS **28.67 kB（gzip 11.39 kB）**、CSS 2.65 kB gzip |

实现要点：

- 迁移 demo 的视觉与信息架构：Hero（头像/昵称/大字状态/最后更新/可能看到消息）、紧贴 Hero 的联系提示、设备卡片网格（手机/电脑差异化）、页脚隐私说明。
- 数据来自真实 `GET /api/v1/public/presence`：15 秒轮询 + ETag/304；页面隐藏时暂停，恢复可见立即刷新。
- 断网时显示「状态暂时无法更新（上次成功 X 前）」横幅，卡片降噪，**不用缓存冒充最新**；首次失败只显示重试入口。
- 隐私模式：清空设备 DOM 与 `presence:` 前缀的本地存储，只显示统一提示。
- 主题：服务端 `theme`（强调色/背景/遮罩/卡片透明度）下发；访客只能选择**内置预设**，无自由 CSS/URL 输入；前后端双重校验背景值。
- 时间轴组件已就绪，但服务端阶段 3 返回 `null`，因此整块不渲染（阶段 4 接入事件后再显示）。

### 3.3 客户端核心 `presence/clients/core/`

```powershell
cd presence/clients
.venv\Scripts\python -m pip install -e core
cd core
..\.venv\Scripts\python -m pytest
```

| 检查 | 结果 |
|---|---|
| `pytest` | **77 passed** |
| `ruff check` | All checks passed |

模块：

| 模块 | 职责 |
|---|---|
| `config.py` | YAML 严格校验、环境变量展开、Token 不许写进配置、应用映射展示名清洗 |
| `sanitizer.py` | 进程名 → 分类 + 展示名；丢弃路径/标题；hidden_apps → 无前台 |
| `queue.py` | SQLite 队列、`seq` 持久化、溢出时先丢最旧心跳、不丢离线事件 |
| `uploader.py` | 防重放头、状态码分类（ok/duplicate/401/403/422/429/transient/clock_skew）、时钟校正 |
| `keyboard_ingest.py` | 本地回环 HTTP 接收端，只接受 `kbd-count/v1` 数字计数，无字符字段 |
| `client.py` | 采集→聚合→入队→补传主循环；键盘接收端依双开关启动并于退出时停止；401 停上报、403 暂停 10 分钟、429 按 Retry-After、5xx 指数退避 |
| `logging.py` | 兜底对 `pst_*` / `Bearer *` 脱敏 |

### 3.4 Windows 客户端 `presence/clients/windows/`（2026-12-11 收尾）

```powershell
cd presence/clients/windows
$env:PYTHONPATH = (Resolve-Path '..\core').Path   # core 未装进 venv 时必需
..\.venv\Scripts\python -m pytest
..\..\backend\.venv\Scripts\python -m ruff check .
```

| 检查 | 结果 |
|---|---|
| `pytest` | **65 passed / 0 failed** |
| `ruff check .` | All checks passed |

- 27 个源文件：`presence_win/`（`win32` / `runtime` / `cli` / `credentials` / `tray` / `autostart` + `collectors/` 9 个）、`tests/` 6 个文件、`launcher.py`（打包预留入口）、`pyproject.toml`、`config.example.yaml`。
- 逐项验收在 [`ACCEPTANCE-stage3.md`](ACCEPTANCE-stage3.md) §4：`docs/17` §2.5 共 11 项 → **8 ✅ / 2 ⚠️ / 1 ⏸**；与 `docs/09` 的 9 条偏差汇总在 §4.3。
- 本轮修掉 2 个真缺陷：`launcher.py` 首行 `E501`；**`init --help` 直接崩溃**（argparse 对 help 串做 `%` 格式化，裸 `%APPDATA%` 触发 `ValueError`），已加 4 个 `--help` 回归用例（测试 57 → 61）。

---

## 4. 关键实现决策与偏差（需要所有者知悉）

| # | 决策/偏差 | 原因与影响 |
|---|---|---|
| B1 | 管理接口用环境变量 `PRESENCE_ADMIN_TOKEN`（Bearer），而非 docs/05 §6.1 的密码登录会话 | 阶段 3 没有管理后台；先用高熵 Token 引导设备与 Token 管理。阶段 4 换成密码登录时保留同样路由。**需要所有者确认** |
| B2 | `devices` 表新增 `offline_declared_at` 列 | 区分「主动声明离线」与「心跳超时」，公开状态不因此多暴露信息。docs/04 待同步 |
| B3 | 公开设备对象新增 `state_label`；`presence` 新增 `tone`；顶层新增 `theme` | 文案与主题由服务端配置下发，前端不硬编码；均为展示元数据，不含隐私数据。docs/05/08 待同步 |
| B4 | `last_user_input_at` 定为 `private`（文档未逐字段规定） | 它是「最后一次操作的精确时刻」，公开页只需状态结论。符合「新增字段默认 private」 |
| B5 | `keyboard_last_1m` 保持 `public`（按 docs/11 §7），但页面只显示「活跃/一般/很少」等级 | 遵守已确认设计；展示层再收敛 |
| B6 | 手机判定用 `last_user_input_at` 近似「屏幕亮起/前台变化」 | 服务端暂无屏幕事件历史（时间轴在阶段 4），docs/07 已注明 MVP 简化 |
| B7 | 时间轴、SSE、legacy `/set`、YAML 批量导入不在本轮 | 与 `agent.md` 阶段 4 划分一致；公开响应里 `timeline` 固定 `null` |
| B8 | Windows 锁屏用 `OpenInputDesktop` **轮询**（已实现） | 文档首选 WTS 事件通知；轮询是文档的兜底方案，已在 `docs/09 §4` 注明，且未用 core 的 `Quality` 表达 `approximate`。≤10 秒时延仍待实机验证 |
| B9 | `init --help` 曾因 help 串里的裸 `%APPDATA%` 直接崩溃 | argparse 会对 help 做 `%` 格式化；本轮改为 `%%APPDATA%%` 并补 `init/run/status/autostart` 四个 `--help` 用例（顶层 `--help` 不展开子命令 help，原有用例漏检） |
| B10 | `max_backfill` 语义与文档不一致：文档写"其余丢弃"，实现是"留在队列下轮继续补" | 当前**不丢数据**（更保守）；待所有者定是改文档还是改实现（见 `ACCEPTANCE` §6 D3） |
| B11 | `clients/windows/pyproject.toml` 未声明 `presence-client-core` 依赖 | 实机 `pip install -e` 后仍需 `PYTHONPATH` 指向 `clients/core`；是否改成 `presence-client-core @ file:../core` 待定（`ACCEPTANCE` §6 D4） |

---

## 5. 尚未解决的问题

> 截至 2026-12-11 收尾：docs 同步（`04`/`05`/`06`/`08`/`09`/`10`）与交付物（配置示例、`.env.example`、`README`、验收报告）**均已齐**。
> 下列只剩「需要外部条件」或「需要所有者决定」的事项。

1. **实机验收（只能所有者做）**：VS Code 前台识别、锁屏 ≤10 秒、常驻内存 < 60 MB / 空闲 CPU < 1%、无管理员权限运行；另有 `dwOperStatus=5` 的链路判定与 `Win+L` 实际行为需真机复验。
2. **联调覆盖不全**：Windows 端已做过一轮真实联调（`run --once`、断网入队、恢复补传、409/200 实测）；
   仍未压测 429 限流与 5xx 退避，`docs/17` §2.5、§2.7 的联调细项也未逐条勾。
3. **B1**：管理接口仍用 `PRESENCE_ADMIN_TOKEN`（阶段 4 换密码登录）—— 待所有者接受。
4. **D2**：键盘统计软件输出形式未定，因此「文件轮询」接入未开工（本地回环 HTTP 接收端已完成并随双开关启停）。
5. **D3**：`max_backfill` 语义对齐（文档写"丢弃"，实现是"留在队列继续补"）—— 改文档还是改实现？
6. **D4**：`clients/windows` 未把 `presence-client-core` 声明为依赖，实机需 `PYTHONPATH`；是否改成本地路径依赖？
7. **上报通道形态未定**：是否把 `heartbeat/fields/offline/keyboard` 合并为单一 `POST /api/v1/report`（所有者 2026-12-11 选择"先不定"，故本轮零改动）。
8. **Linux**：自动化已 156 用例（远端另一条线完成并同步到本地）；剩下的只有**实机验证**：
   真实 `systemctl suspend` 的挂起事件、systemd user 单元启停。`docs/10` 仍是旧规格，需要按现在这份精简实现重写。
9. 前端默认 API 地址依赖同域 `/api`；跨域部署需 `PRESENCE_CORS_ORIGINS` 或反向代理（阶段 5）。
10. 未做 `pip-audit` / `npm audit` / `gitleaks`（阶段 5 安全检查）。

---

## 6. 下一阶段任务（按序，每项带验收）

> **2026-12-11 晚更新**：Windows 客户端子智能体已按所有者要求**停止**（模型不稳、对话卡顿）。
> 它停止时的交接实测为 `28 passed / 26 errors`（`tmp_path` 夹具阶段被沙箱 ACL 挡住，测试体根本没跑）；
> 主线复测与修复后的状态见下方 **W1 ✅ / W2 ✅**：
> `presence/clients/windows/` 源码齐备（`presence_win/` 8 个模块 + 9 个采集器 + `tests/` 6 个文件），
> 收尾后为 **`pytest` 61 passed / 0 failed、`ruff` All checks passed**。
> **W1–W6 已全部完成，阶段 3 的收尾任务清空**；剩余只有实机验收、Linux 恢复与阶段 4/5 内容。

### W1 · 修到全绿 —— ✅ 已完成（2026-12-11）

- 根因：`cli.py::cmd_init` **从未读取 `args.token`**（argparse 定义了 `--token`，实现却只走
  「admin 自建设备」或「复用凭据库已有 Token」两条路），导致粘贴的 Token 被忽略、
  `store.data["dev_test"]` 取不到值 → `KeyError`。
- 修复：`if token is None: token = getattr(args, "token", None) or store.load(device_id)`（粘贴的 `--token` 优先）。
- 顺带：把名不副实的 `test_cli_init_writes_config_without_token` 改名为
  `test_cli_init_stores_pasted_token_only_in_credential_store`，并**补了一个真正覆盖「无 token」分支的用例**
  （`test_cli_init_without_any_token_still_writes_config`：退出码 0、凭据库为空、配置已写、stderr 有「警告」）。
- **验收达成**：`pytest` = **55 passed / 0 failed**（W1 当时的基线；W4 补 4 个 `--help` 用例后为 61，见 §3.4）；`ruff check .` = **All checks passed**。

### W2 · 测试遗留清理 —— ✅ 已完成（2026-12-11）

- 已删除 `.pytest_cache/`、`.pytest-tmp/`、`pytest-cache-files-*`（4 个）共 6 个目录；
  `presence/.gitignore` 补了 `.pytest-tmp/` 与 `pytest-cache-files-*/`。
- 复跑后仅剩 `.pytest_cache`、`.pytest-tmp`、`.ruff_cache`（**均已被 gitignore**），不再产生未忽略的仓库内垃圾。

### W3 · `docs/09` 与实现同步 —— ✅ 已完成（2026-12-11）

- §2 标注 GPU 未实现、disk 已实现但默认关闭，CPU 采样窗口与实现一致；
- §4 记录 `OpenInputDesktop` 轮询、`approximate` 质量值未表达、≤10 秒上报的采集周期条件；
- §5 补充键盘接收端须同时启用 `modules.keyboard` 与 `keyboard.enabled`；
- §8 明确 init 是参数式 CLI；§9 对齐实际目录并标明尚无 installer；§10 区分自动化与实机验收；文末新增变更记录。
- **验收**：文档不再将 WTS 事件、GPU 或安装器描述为已实现。

### W4 · 验收报告 §4 + README Windows 段 —— ✅ 已完成（2026-12-11）

- `presence/ACCEPTANCE-stage3.md`：新增 §4（4.1 文件清单 27 个源文件 / 4.2 实跑结果 / 4.3 与 `docs/09` 的 **9 条偏差** / 4.4 `docs/17` §2.5 **逐项 8 ✅ 2 ⚠️ 1 ⏸** / 4.5 六条未覆盖项）；§2.5 改为汇总表并指向 §4.4；§1 套件表填实测；§6 新增待决 **D3**（`max_backfill` 语义）、**D4**（core 未声明为依赖）。
- `presence/README.md`：第 3 步 Windows 段按**实际 CLI** 重写（`init|run|status|autostart`、`run --once`、`status` 在未 init 时退出码 1 属正常、`init` 为参数式无交互），测试表 Windows 行填 **61 passed**。
- **核对时抓到 2 个真缺陷**（都已修）：`launcher.py` 首行 `E501`；`init --help` 因 help 串裸 `%APPDATA%` 触发 argparse `ValueError` 崩溃，补 4 个 `--help` 回归用例（57 → 61）。
- **验收达成**：两处命令照抄可跑（`init --help` 已实跑验证输出正常）；报告无占位文字。

### W6 · Windows 监控接收端生命周期 —— ✅ 已完成（2026-12-11）

- 修复共享 core 生命周期缺口：键盘 HTTP 接收端之前只在 `PresenceClient` 构造时创建，运行时未调用 `start()`，因此启用模块也不会监听；现仅当 `keyboard.enabled` 与 `modules.keyboard` 同时为 true 时随首轮 `run_once()` 启动，启动失败不影响其他采集，正常 shutdown 会停止接收端。
- 增加 core 单元测试与 Windows 运行时 HTTP 集成测试：验证监听回环地址、POST 数字聚合计数并进入键盘上报、关闭模块时不创建/不监听、停止时释放端口。
- 自动化验证：Windows **57 passed**（W4 补测后为 **61**）、core **66 passed**；两处 Ruff 检查全绿。
- **隐私边界保持不变**：无键盘钩子、无原始 body 日志、HTTP schema 仍拒绝未声明字符串/嵌套字段。

### W5 · 全量回归 + PROGRESS 收尾 —— ✅ 已完成（2026-12-11）

四套重跑结果（同一台机、同一时段）：

| 套件 | pytest | 其他 |
|---|---|---|
| `backend/` | **143 passed** | 覆盖率 **91%**（TOTAL 1474 语句，83 未覆盖）· ruff 全绿 · mypy `no issues in 33 source files` |
| `frontend/` | **43 passed**（5 文件） | `tsc --noEmit` 通过 · `vite build` JS 28.67 kB（gzip 11.39 kB）、CSS 8.77 kB（gzip 2.65 kB） |
| `clients/core/` | **66 passed** | ruff 全绿 |
| `clients/windows/` | **61 passed** | ruff 全绿 |

- 已写回：§1 阶段表（Windows ✅ / 集成与交付物 ✅）、§3.4 新增 Windows 小节、§4 B8 改"已实现"并新增 B9–B11、§5 重写为"只剩外部条件与待决项"。
- 顺带清掉 `clients/` 下 30 项 pip 临时目录与 `build/`、`*.egg-info`；`.gitignore` 补 `*.egg-info/`、`pip-build-env-*/`、`clients/pip-*/`、`clients/tmp*/`。
- **验收达成**：四套全绿，本文件无「已完成却标未开始」的条目。**阶段 3 自动化部分到此收口**。

### W7 · 窗口标题公开 + 极简深色 + 键盘通道 —— ✅ 已完成（2026-12-12）

**所有者决定（覆盖既有红线，已写入 `agent.md` §6.2 与 `docs/08` §4）**

| # | 决定 | 说明 |
|---|---|---|
| B12 | 允许读取窗口标题，**清洗后公开**（原「一律不读、不上传」作废） | 客户端 `show_window_title`（默认 `false`，关掉连 `GetWindowTextW` 都不调用）→ 本地清洗 → 服务端 `public_options.show_window_title` 二次把关 |
| B13 | `public_options.show_app_name` 与 `show_window_title` 默认改 `true`（原 D7 为「只暴露分类」） | 应用名来自 `app_map` 的**人工映射**，本身不含隐私；想收回就 PATCH 设置 |
| B14 | 页面改「极简深色」：去光晕/毛玻璃/渐变光斑，平面色 + 1px 描边 | 样式集中在 `tokens.css`（789 B）+ `global.css`（7.5 kB 构建后），组件 7 个 |
| B15 | 键盘通道默认仍关，本轮在预览配置里手动打开 | `settings.keyboard.enabled` 也必须同时为 true |

**清洗规则（`sanitize_window_title`）**：敏感词黑名单（银行/工资/离职/简历/绩效/考核/面试/password/bank/salary/otp…）→
路径分隔符 → `://`/`www.` → 控制字符 → 去扩展名 → 去掉「文档 - 应用名」后缀 → 截断 40 字。
命中任一项**整条丢弃**，不打码、不猜。标题关键词只用于**本机**分类纠偏。

**顺带修掉的真缺陷（B16）**：服务端 `403 keyboard_disabled` 被客户端一律当成「设备被封禁」，
导致整客户端暂停 600 秒、心跳与字段全停。现在按错误码区分：通道级关闭只丢该条（`invalid`），
设备级才 `forbidden`。新增 `test_channel_disabled_403_does_not_pause_whole_client`。

**回归**：backend **149 passed** · core **77 passed** · windows **65 passed** · frontend **44 passed**；四套 ruff/tsc 全绿。

**已知小问题（未修，记录在案）**：`clients/.venv` 里残留了 pystray/Pillow（早先 `pip install` 成功了一半），
托盘线程在本机会因沙箱拒绝 `ChangeWindowMessageFilterEx` 抛 `PermissionError`；
托盘降级只捕获依赖缺失，没兜住运行期异常。真机上通常不触发，列入阶段 4 打磨。

---

### W8 · 管理台（独立前端）+ UI 说明 —— ✅ 已完成（2026-12-12）

**交付**

| 文件 | 作用 |
|---|---|
| `frontend/admin.html` | 管理台入口（`noindex`），Vite 第二个入口 |
| `frontend/src/admin/api.ts` | 管理端唯一 HTTP 客户端 + 全部类型（与公开页零共享） |
| `frontend/src/admin/session.ts` | Token 只存 `sessionStorage`（关标签即失效） |
| `frontend/src/admin/App.tsx` | 登录门禁 + 三个 tab（总览 / 设备 / 设置） |
| `frontend/src/admin/views/{Dashboard,Devices,SettingsView}.tsx` | 三块面板 |
| `frontend/src/admin/styles/admin.css` | 管理台样式（只 `@import` tokens） |
| `frontend/vite.config.ts` | `rollupOptions.input` 双入口；产物 `dist/index.html` + `dist/admin.html` |
| `backend/app/api/routes_admin.py` | 新增 `GET /api/v1/admin/session`（Token 探针 + `capabilities` 能力探测） |
| `presence/UI.md` | **UI 定制说明**：技术栈、目录、设计令牌、6 类定制路径、部署、自查清单 |
| `frontend/tests/admin-api.test.ts` | 5 个契约测试（Bearer、URL、401/网络错误归一、整组设置语义） |

**解耦边界**：公开页只读 `/api/v1/public/*`，管理台只调 `/api/v1/admin/*`；
两者不共享组件/类型/样式，只共享 `tokens.css`；后端不认识前端框架，前端不认识后端框架。

**回归**：backend **152 passed** · frontend **49 passed** · `tsc` 与 `vite build` 全绿（两个 html 都在产物里）。

**已验证**：`/admin.html` 200；经 Vite 代理 `GET /api/v1/admin/session` 200；错误 Token → 401。

---

### W9 · `clients/core` 仓库化整理 + 运行问题修复 —— ✅ 已完成（2026-12-12）

**整理（为接入远程仓库做准备）**

| 项 | 处理 |
|---|---|
| 测试残留 | 删除 `.pytest-tmp/`（154 个 `case-*/queue.db`）、`.pytest_cache/`、`.ruff_cache/`、`presence_client_core.egg-info/`、全部 `__pycache__/` |
| 依赖错误 | `pyproject.toml` 去掉 **未被使用的 `psutil`**（core 源码零 psutil 引用，平台端各自声明） |
| dev extras | 补 `ruff==0.17.7`（与两个平台端一致） |
| 元数据 | 补 `readme` / `license` / `classifiers` / `keywords`；版本改为 `dynamic = ["version"]` 读取 `__version__`，消除两处重复 |
| 新增 | `clients/core/README.md`：职责表、**5 条硬约束**、安装与测试、被谁引用 |

**修掉两个运行问题**

| # | 现象 | 根因 | 修复 |
|---|---|---|---|
| P1 | `client.shutdown()` 之后再调 `status()` 抛 `sqlite3.ProgrammingError: Cannot operate on a closed database` | `shutdown()` 关掉队列连接，`status()` 仍去查 `COUNT(*)`；托盘菜单/退出路径会踩到 | `UploadQueue` 记录 `_closed` 与关闭时的 `size` 快照，`size()` 关闭后返回快照；写入类方法改为抛明确的 `QueueClosedError`；`close()` 幂等 |
| P2 | 每次启动都打印一段 `presence-tray` 的 `PermissionError` traceback | `build_tray` 只捕获「依赖缺失」，`icon.run()` 里的 `ChangeWindowMessageFilterEx` 权限拒绝发生在子线程 | 托盘线程入口包 `try/except`，降级为一行 warning「以无托盘模式运行」 |

**验证（真实链路，不只是单测）**

- `run --once` → exit 0，服务端 `/public/presence` 收到实时字段；
- 停机后 `run --once` → heartbeat+fields 入队（`pending: [('fields',1),('heartbeat',1)]`）；
- 起服务后再跑 → 队列 **0 条**、服务端 `online=true`（补传成功、无重复 seq 卡死）；
- `presence_win status` 输出合法 JSON、`autostart status` 正常；
- 托盘：`WARNING presence 托盘启动失败（PermissionError…），以无托盘模式运行`，**无 traceback**。

**回归**：backend **152** · core **79**（+2） · windows **65** · linux **49** · frontend **49**；四套 ruff + tsc + build 全绿。

**密钥扫描**：仓库内无真实 Token；`.env.example` 为占位符，测试里的 `pst_*` 均为明显假值
（提交后 `gitleaks` 可能对测试假 Token 报警，必要时加 `.gitleaksignore`）。

---

### W10 · 接入 GitHub 远程仓库 —— ✅ 已完成（2026-12-12）

**仓库**：`git@github.com:BA7OGJ/am-i-still-online.git`（main）· 最新提交 **46774e6**

**推送前发现的远端并行提交**：`81a0b36`（Linux 线）「补完客户端测试并修复 core 的跨平台环境变量展开」。
它改了 `core/config.py` 的 `_expand()` 并新增了 `test_env_var_expansion_supports_dollar_syntax`。
**不能简单覆盖**，否则会丢掉这个真修复。处理方式：把修复移植进本地 core 并扩展为双向语法：

| 语法 | 原来 | 现在 |
|---|---|---|
| `%VAR%` | 仅 Windows 展开 | 两个平台都展开 |
| `$VAR` / `${VAR}` | 仅 POSIX 展开 | 两个平台都展开 |

core 因此升到 **0.1.2**（见 `core/CHANGELOG.md`）。

**布局映射**（已写入本地 `README.md` 末尾）：

| 本地 `clients/core` | 仓库 `core/` |
|---|---|
| 本地 `clients/linux` | 仓库 `linux/`（远端为准，本地已同步到最新） |
| 本地 `clients/windows` | 仓库 `clients/windows/` |

`clients/windows/pyproject.toml` 的 `pythonpath` 改成 `["../core", "../../core"]`，两种布局都能跑。

**linux/ 零改动**：`.gitattributes` 声明 `linux/** -text`（连换行都不归一化），
推送前后 `git rev-parse origin/main:linux` 均为 `86afa023…d216790` —— 字节级未变。

**推送内容**：160 files changed / +22814 −74；仓库 193 个文件。
`backend/`、`frontend/`、`docs/`、`config/`、`demo/`、`clients/windows/`、验收报告与进度记录一次接入；
`README.md` 合并远端 Linux 自述（四项采集 + 挂起/关机信号 + 安装脚本）与全项目说明。

**校验**（在推送树 `presence-push/` 内跑，即仓库真实布局）：
`core/` **82 passed** · `linux/` **156 用例**（Windows 上 2 条 `0600` 断言不适用）·
`clients/windows/` **65 passed** · 工作区干净、无 `.venv`/`data`/`dist` 混入。

**遗留**：本地 `presence/` 仍未 `git init`（布局与仓库差一层 `clients/`，需要重排才能一一对应）；
日常推送用工作副本 `D:\森林status\presence-push`。

---

### W11 · 同步远端（键值管理 + 移除 GPU）—— ✅ 已完成（2026-12-12）

**远端新增两个提交**（`46774e6..c43218f`，25 文件 / +983 −38）：

| 提交 | 内容 |
|---|---|
| `281023b` | Linux 字段契约对齐：`battery_charging` → `charging`；新增 `power_mode` 字段（enum，public，ttl 300）；前端 `ComputerBody`/`format.ts` 增补电量、充电、网络、电源模式展示 |
| `c43218f` | 管理台「键值」页 + `GET/PATCH/DELETE /api/v1/admin/fields`（三档隐私 public/private/**hidden 停用**、ttl、最小间隔；内置字段只能停用、自定义字段可删除）；**移除 `gpu_percent`**，seed 增加清理已删除内置字段的逻辑 |

**本地同步**（映射到本地布局）：`core/` 无变化（仍 0.1.2）；`backend/`、`frontend/`、`docs/` 直接镜像；
`linux/` → `clients/linux`；`config/`、`demo/`、`agent.md`、`UI.md`、`ACCEPTANCE-stage3.md`、忽略文件同步；
`README.md` 换成仓库版并附「本地工作目录说明」；`PROGRESS.md` 保留本文件 W10 段（远端版本没有它）。

**发现并修复 1 处不兼容**（交子智能体 `sync-adapter`）：

- `backend/app/api/routes_admin.py::delete_field` 用 `session.execute(delete(...)).rowcount`，
  运行时是 `CursorResult`，但 `Session.execute` 签名是 `Result` → **mypy strict 报错**。
  修法：显式 `cast("CursorResult[Any]", ...)`（已 import `CursorResult`），行为不变，
  仍返回本次 DELETE 的命中行数。

**文档补齐**：`docs/09` v0.5（gpu 行改为「服务端已移除」，说明 `UNSUPPORTED_MODULES`）、
`docs/06` 示例注释与变更记录、`UI.md`（管理台 4 个 tab、`FieldsView` 作为新增面板模板、`.adm-table`）。

**实库验证**（起真实服务端后检查 `data/presence.db`）：`gpu_percent` 的定义与取值**已自动清理**，
`power_mode` 已种入，字段数 19；`GET /api/v1/admin/fields` 正常返回。

**回归**：backend **167 passed**（mypy 零错误、ruff 全绿）· frontend **58 passed**（tsc 通过、双入口构建成功）·
core **82 passed** · windows **65 passed** · linux **156 用例**（Windows 上 2 条 `0600` 断言不适用）。

**已推送**：适配结果 + 本记录共 5 个文件（`routes_admin.py`、`docs/06`、`docs/09`、`UI.md`、`PROGRESS.md`）
已推送到 `origin/main`，提交 **`2fedb2e`**（`c43218f..2fedb2e`，快进，无强推）。
推送后核验：`origin/main:linux` 树哈希 `a17aee0c…a687` 推送前后一致（`linux/` 零改动）。

---

### N2 · Linux 客户端 `clients/linux/` —— ⏸ 暂缓（D-L1）

- 已完成 30 个文件、**49 passed / ruff 全绿**，详见 `presence/clients/linux/HANDOFF.md` 与 `docs/10` 顶部状态头。
- 恢复时第 1 步：按 `HANDOFF.md` §3 补 8 个测试文件（conftest 假件已就绪），基线 49 passed。

### N3 · 集成与交付物 —— 大部分已完成

- ✅ `presence/config/presence.example.yaml`（已校验与 `DEFAULT_SETTINGS` 键完全一致）
- ✅ `presence/.env.example`（逐条标注阶段 3 已实现 / 阶段 4-5 规划）
- ✅ `presence/README.md`（启动三步、测试命令、隐私边界摘要）
- ✅ `docs/` 同步：04 / 05 / 06 / 08 / 09 / 10 已更新并加变更记录；09 本轮按 W3 完成。
- ✅ `presence/ACCEPTANCE-stage3.md`（含 §4 Windows 逐项与 §4.5 未覆盖项）

### N4 · 可选（若时间允许）

- 键盘统计「文件轮询」接入（D2 确定后）。
- `activity_events` 生成 + `/public/presence` 时间轴（原属阶段 4，若提前需同步 docs/07/12）。
- 前端 E2E（Playwright）与 axe-core 无障碍检查。

---

## 7. 仓储与忽略项

- 后端虚拟环境：`presence/backend/.venv`
- 客户端虚拟环境：`presence/clients/.venv`
- 前端依赖：`presence/frontend/node_modules`、`.npm-cache`
- 测试产物：`presence/backend/.pytest_data`、`presence/clients/core/pytest-of-*`
- 运行数据：`presence/data/*.db*`

以上均已写入 `presence/.gitignore`（不含任何真实 Token 或 `.env` 内容）。

---

## 8. Linux 端收尾（2026-12-12，第三轮）

**背景**：所有者把采集范围收缩为 uptime / battery / power mode / online 四项，并要求保留挂起与关机信号处理；本轮把 Linux 端测试补齐并与服务端契约对齐。

- ✅ Linux 测试补完：**156 passed / ruff 全绿**（`test_config` / `uptime` / `battery` / `online` / `power_mode` / `signals` / `credentials` / `cli` / `runtime`）。
- ✅ core 顺手修跨平台缺陷：`_expand` 支持 `%VAR%` 与 `$VAR`/`${VAR}`（已并入 0.1.2）。
- ✅ **字段契约对齐**：Linux 端原上报 `battery_charging`，服务端字段名是 `charging` → 已改名；`power_mode` 原先服务端没有 → 已在 `backend/app/db/seed.py` 新增 enum 字段（`performance` / `balanced` / `power-saver`，privacy=public，ttl=300）。
- ✅ 前端：`ComputerBody` 增补电量 / 充电 / 网络 / 电源模式展示，`format.ts` 增 `POWER_MODE_LABELS`。
- ✅ 端到端实测（临时 data 目录、127.0.0.1）：`init --admin-token` 注册 → `run --once` → 公开页返回 `battery_percent / charging / online / power_mode / uptime_seconds` 五项；SIGTERM 后公开页转为「离线」，说明 `offline` 事件被服务端接受。
- ⚠️ 仍未验证：真实 `systemctl suspend` 下的挂起事件、systemd user 单元实机启停。

**回归**：backend **154 passed** · frontend **51 passed** · core **82 passed** · linux **156 passed**；ruff / tsc 全绿。

---

## 9. 键值管理 + 移除 GPU（2026-12-12，第四轮）

- ✅ 管理台新增「键值」页：列出服务端可接收字段，支持三档隐私（公开 / 仅存储 / **停用**）、
  改 ttl 与最小间隔；内置字段只能停用，自定义字段可删除（同时清历史取值并回报条数）。
- ✅ 新增接口：`GET /api/v1/admin/fields`、`PATCH /api/v1/admin/fields/{key}`、
  `DELETE /api/v1/admin/fields/{key}`；不允许改 `key` 与 `value_type`（会造成取值与校验错位）。
- ✅ 移除 `gpu_percent`：两个客户端都没有 GPU 采集器，服务端留着只会误导。seed 增加
  **清理已删除内置字段**的逻辑（只清 `builtin=True` 且不在内置表里的，自定义字段不动），
  已有数据库下次启动自动清掉 gpu 行与其取值。
- ✅ 实测（运行中的实例）：`GET /admin/fields` 返回 19 个字段、无 gpu；DB 中 gpu 行已删除；
  停用/恢复 `screen_on` 往返正常；`DELETE` 内置字段返回 400 并提示改用停用。
- 回归：backend **167 passed** · frontend **58 passed** · ruff / tsc 全绿。



---

## 10. 交接：下一步该做什么（2026-12-12）

### 10.1 一句话现状

阶段 3 的**服务端 / 公开页 / 管理台 / Windows 客户端 / 客户端核心**全部完成并通过自动化；
**Linux 端**由另一条开发线完成（156 用例）并已同步进仓库；仓库已在 GitHub
（`BA7OGJ/am-i-still-online`，`main` = `9ece33c`）。剩下的都是**阶段 4/5**，以及只有所有者能做的实机验收。

### 10.2 当前基线（照抄用）

| 套件 | 命令（在对应目录） | 结果 |
|---|---|---|
| backend | `.venv\Scripts\python -m pytest` / `-m ruff check .` / `-m mypy app` | **167 passed** / 全绿 / 33 files no issues |
| frontend | `node node_modules\vitest\vitest.mjs run` / `tsc --noEmit` / `vite build` | **58 passed** / 通过 / 双入口 |
| core | `..\.venv\Scripts\python -m pytest` | **82 passed** |
| windows | `..\.venv\Scripts\python -m pytest` | **65 passed** |
| linux | `..\.venv\Scripts\python -m pytest` | 156 用例（Windows 上 2 条 `0600` 断言不适用） |

### 10.3 三条候选路径（按建议顺序）

**A. 实机验收（约 15 分钟，只有你能做）** ← 建议先做
关掉 `docs/17` §2.5 里还剩的 ⏸：VS Code 前台名是否正确、锁屏 ≤10 秒、常驻内存 < 60 MB / 空闲 CPU < 1%、
无管理员权限可运行、网络 `dwOperStatus=5` 判定。做完这一项，阶段 3 才算真正盖章。

**B. 收尾决策（各 10 分钟，纯拍板 + 改一两行）**
- **D3** `max_backfill`：文档写"其余丢弃"，实现是"留队列继续补"——改文档还是改实现？
- **D4** `clients/windows` 没声明 `presence-client-core` 依赖，实机需 `PYTHONPATH`——要不要改成 `file:../core`？
- **B1** 管理接口继续用 `PRESENCE_ADMIN_TOKEN`，还是阶段 4 换密码登录？
- **上报通道**：4 个端点是否合并成单一 `POST /api/v1/report`（一直悬着）。

**C. 阶段 4（真正的下一块功能）**
1. `activity_events` 落库 + 公开接口 `timeline` 由 `null` 变成真数据（前端组件已就绪，等数据）；
2. **SSE 实时推送**（降级到现在的 15 秒轮询）；
3. **管理员密码登录 + 会话**（替代 `PRESENCE_ADMIN_TOKEN`）；
4. legacy `GET /api/v1/set`、YAML 批量导入；
5. （更后面）Android 客户端。

**D. 管理台补完（非阻塞）**：应用白名单编辑、审计日志、数据导出/清空、文案与阈值编辑。

### 10.4 新对话开场提示词（可直接粘贴）

```text
继续 Personal Presence Dashboard（工作目录 D:\森林status）。

先读这三份，不要凭记忆：
- presence/PROGRESS.md —— 尤其 §1 状态表、§5 未解决问题、§10 交接
- presence/agent.md —— 阶段划分与隐私红线（最高优先级）
- presence/UI.md —— 前端技术栈与定制方式

当前事实：
- 阶段 3 全部完成：backend 167 / frontend 58 / core 82 / windows 65 / linux 156 用例
- 仓库 https://github.com/BA7OGJ/am-i-still-online（main），本地与远端已同步
- 本地布局 presence/{backend,frontend,clients/{core,linux,windows},docs}
  ↔ 仓库布局 {backend,frontend,core,linux,clients/windows,docs}
- 推送走工作副本 D:\森林status\presence-push（与仓库同布局），本地 presence/ 不要 git init

本轮要做：<在这里写你要做的事，例如「阶段 4：activity_events + timeline」>

约束：中文文档与注释；隐私红线不得放宽；不要动 linux/（另一条线）；
改动完成后跑对应测试并把结果写回 PROGRESS.md。
```

### 10.5 每次收尾的纪律（免得下次又要考古）

1. 改动完必须跑受影响套件的测试，**把数字写回 `PROGRESS.md`**；
2. 决策变化写进 §2 / §4，不要只留在对话里；
3. 推送走 `presence-push`，提交前确认 `git diff --cached -- linux/` 为空；
4. `linux/` 是另一条开发线，任何情况下不覆盖。
