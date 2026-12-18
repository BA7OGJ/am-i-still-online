# PROGRESS — Personal Presence Dashboard

> 本文件是**跨执行窗口的进度与决策记录**。每轮开始先读本文件；若仓库后续启用了 Git，再配合 `git diff` 避免重复劳动。
> 注：本地 `presence/` **不是 Git 仓库**；推送走与仓库同布局的工作副本 `presence-push/`（`origin/main`）。
> 最近更新：2026-12-18（手机离线阈值按 `kind=phone` 独立；仓库修复 `.gitignore` 误伤 Android `data` 包 + 补回 3 个源文件）

---

## 1. 当前阶段与总体状态

| 阶段 | 范围 | 状态 |
|---|---|---|
| M0 文档 | `docs/00`–`20` + `docs/api` + `docs/clients` + `agent.md` + `UI.md` | ✅ 完成（决策已回写；文档随实现滚动更新） |
| 阶段 3 · 服务端 | FastAPI + SQLAlchemy + Alembic + 隐私白名单 | ✅ 完成；**225 passed**、ruff / mypy 全绿（含手机离线阈值 2026-12-18） |
| 阶段 3 · Status Web | Preact + Vite + TS 公开页 | ✅ 完成；**182 passed（19 文件）**、双入口构建通过（W14/W15：毛玻璃、背景图、移动端、精简页脚、访客卡、PSK 位、CSS/JS 注入、主题切换、条件状态文案） |
| 阶段 3 · 客户端核心 | `clients/core`（配置/脱敏/队列/上报/键盘计数） | ✅ 完成；**150 passed**、ruff 全绿 |
| 阶段 3 · Windows 客户端 | `clients/windows` | ✅ 完成；**201 passed**、ruff 全绿（W18–W20：配置 GUI、无控制台启动、.NET 托盘/通知、托盘控制采集）；**实机验收仍待所有者执行** |
| 阶段 3 · 键盘状态接入（KeyStats） | core 累计计数换算 + Windows 只读采集器 + 服务端字段（`keyboard_active` / `keyboard_rate_kpm` / `keyboard_avg_kpm`） | ✅ 完成（W12 / W15 平均值）；跨天复验待做 |
| 阶段 3 · Linux 客户端 | `clients/linux/`（与 core/windows/android 同级） | ✅ 自动化 **184 passed**（Windows 上 2 例 0600 权限语义差异，属环境）；实机验证待做 |
| 阶段 3 · Android 客户端 | `clients/android/`（Java Gradle 工程） | ✅ 已实现（第八–十四轮）：协议/采集/队列/主题/电量/网络/内嵌 tsnet/内嵌浏览器；模拟器 API 37 联调、单测 18 例、lint 0 error；**真机待验** |
| 阶段 3 · 集成与交付物 | `docker-compose.yml`、`deploy/`、`.env.example`、`scripts/`（任务入口/冒烟/打包） | ✅ 完成；部署包可离线生成（服务器实机部署待做） |

> 👉 **下一个对话从这里接手**：见文末 §10「交接：下一步该做什么」。

---

## 2. 已确认的需求决策（用户答复）

| 编号 | 问题 | 结论 |
|---|---|---|
| D2 | 键盘统计软件输出形式 | **已确定（2026-12-12）**：KeyStats，本地 JSON 文件（`%LOCALAPPDATA%\KeyStats\daily_stats.json`）→ 按 `docs/11` §3.5「方式 B」接入；HTTP 接收端保留，`keyboard.source` 三选一 |
| D3 | Linux 桌面环境与显示协议 | **GNOME + Wayland** → 前台应用默认 `unavailable`，X11 适配器仍实现以便备用 |
| SSE | 实时推送位置 | **阶段 4** → 阶段 3 前端使用 15 秒轮询 + ETag |
| P-1 | 手机平台 | **Android** → 阶段 4 路径，本轮只保留接口与字段 |
| D-L1 | Linux 客户端开发节奏（2026-12-11 新增） | **暂缓**：本轮先交付 Windows；`docs/10` 加了「暂缓（预留）」状态头，设计决策 D3 不变，恢复时按其继续 |
| D-W1 | Windows 客户端范围放宽（2026-12-11 新增） | **接受放宽**以提高效率：`disk` 采集器、完整托盘菜单、任务计划程序自启、交互式 `init` 降级或不做；隐私红线、可注入 Win32、ruff/pytest 全绿**不放宽** |

---

## 3. 已完成内容与验收证据

> 本节 3.1–3.4 的数字是**阶段 3 收尾时的快照**（用于说明当时是怎么验的）；
> 当前权威基线见 §10.2 与 W12（backend 173 / frontend 59 / core 110 / windows 105）。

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
- 逐项验收在 [`docs/20-acceptance-stage3.md`](docs/20-acceptance-stage3.md) §4：`docs/17` §2.5 共 11 项 → **8 ✅ / 2 ⚠️ / 1 ⏸**；与 `docs/09` 的 9 条偏差汇总在 §4.3。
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
| B17 | 键盘活动只用**两个**输出：`keyboard_active`（bool，public）与 `keyboard_rate_kpm`（float，**private**） | 布尔值比次数更粗，公开不加剧暴露；速率按「新增字段默认 private」只存储，想公开可在管理台「键值」页 PATCH |
| B18 | 活动判定新增 `keyboard_active` 证据（与 `keyboard_last_1m` 达阈值同级），并加入 `core_keys` | 阈值只在客户端维护一份，避免服务端与客户端两处阈值漂移；`engine.py` 不重新解释阈值 |
| B19 | 配置 GUI 用 **tkinter（标准库）**，不引入 PyQt/Web 版 | 遵守「服务端依赖 < 10、客户端不引重依赖」；无 tkinter/无桌面时打印一行中文并返回退出码 2 |
| B20 | 代码里 `keyboard.source` 默认 `http`（向后兼容），`config.example.yaml` 与 `init` 模板写 `keystats` | 老配置升级后行为不变；新配置直接指向本轮接入的 KeyStats 文件，且键盘默认关闭（双开关） |
| B21 | 「累计计数」来源无法区分「KeyStats 没运行」与「真的没敲」 | 只保证不伪造：日期不是今天就 unknown；今天已写过的文件停更只会让速率趋 0（判不活跃）。更强语义（查进程）留待需要时再加 |

---

## 5. 尚未解决的问题

> 截至 2026-12-12（W12）：docs 同步（`06`/`07`/`09`/`11` 本轮补齐）与交付物（配置示例、`.env.example`、`README`、验收报告）**均已齐**。
> 下列只剩「需要外部条件」或「需要所有者决定」的事项。

1. **实机验收（只能所有者做）**：VS Code 前台识别、锁屏 ≤10 秒、常驻内存 < 60 MB / 空闲 CPU < 1%、无管理员权限运行；另有 `dwOperStatus=5` 的链路判定与 `Win+L` 实际行为需真机复验。
   **W12 新增两条**：① 真实 KeyStats 运行时公开页 1 分钟内变「活跃」、停手后回落 —— ✅ **已验（见 W12「实机联调」）**；② 跨天后第一分钟显示未知（等新基线）而不是 0 —— ⏸ 待 0 点后复验。
2. **联调覆盖不全**：Windows 端已做过一轮真实联调（`run --once`、断网入队、恢复补传、409/200 实测）；
   仍未压测 429 限流与 5xx 退避，`docs/17` §2.5、§2.7 的联调细项也未逐条勾。
3. **B1**：管理接口仍用 `PRESENCE_ADMIN_TOKEN`（阶段 4 换密码登录）—— 待所有者接受。
4. **D2 已关闭（2026-12-12）**：键盘统计软件确定为 KeyStats；**实测安装版 v1.0.2 用 SQLite**
   （`Data\key-stats.db`），demo 源码版用 JSON，两种形态都已接入并实机验证；跨天复验待做。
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

- `presence/docs/20-acceptance-stage3.md`：新增 §4（4.1 文件清单 27 个源文件 / 4.2 实跑结果 / 4.3 与 `docs/09` 的 **9 条偏差** / 4.4 `docs/17` §2.5 **逐项 8 ✅ 2 ⚠️ 1 ⏸** / 4.5 六条未覆盖项）；§2.5 改为汇总表并指向 §4.4；§1 套件表填实测；§6 新增待决 **D3**（`max_backfill` 语义）、**D4**（core 未声明为依赖）。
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
| `presence/docs/19-ui-guide.md` | **UI 定制说明**：技术栈、目录、设计令牌、6 类定制路径、部署、自查清单 |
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
| 新增 | `clients/clients/core/README.md`：职责表、**5 条硬约束**、安装与测试、被谁引用 |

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

core 因此升到 **0.1.2**（见 `clients/core/CHANGELOG.md`）。

**布局**（2026-12-12 规整后，见 W16）：

本地工作副本与仓库**同名同层**，不再有 `core/` ↔ `clients/core` 这种映射；
`clients/{core,windows,linux,android}` 四端同级，`clients/windows/pyproject.toml` 的
`pythonpath` 已收敛为单一路径 `["../core"]`。

**linux/ 零改动**：`.gitattributes` 声明 `linux/** -text`（连换行都不归一化），
推送前后 `git rev-parse origin/main:linux` 均为 `86afa023…d216790` —— 字节级未变。

**推送内容**：160 files changed / +22814 −74；仓库 193 个文件。
`backend/`、`frontend/`、`docs/`、（已删除的 `config/`）、（已删除的 `demo/`）、`clients/windows/`、验收报告与进度记录一次接入；
`README.md` 合并远端 Linux 自述（四项采集 + 挂起/关机信号 + 安装脚本）与全项目说明。

**校验**（在推送树 `presence-push/` 内跑，即仓库真实布局）：
`clients/core/` **82 passed** · `clients/linux/` **156 用例**（Windows 上 2 条 `0600` 断言不适用）·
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

**本地同步**（映射到本地布局）：`clients/core/` 无变化（仍 0.1.2）；`backend/`、`frontend/`、`docs/` 直接镜像；
`clients/linux/` → `clients/linux`；（已删除的 `config/`）、（已删除的 `demo/`）、`agent.md`、`docs/19-ui-guide.md`、`docs/20-acceptance-stage3.md`、忽略文件同步；
`README.md` 换成仓库版并附「本地工作目录说明」；`PROGRESS.md` 保留本文件 W10 段（远端版本没有它）。

**发现并修复 1 处不兼容**（交子智能体 `sync-adapter`）：

- `backend/app/api/routes_admin.py::delete_field` 用 `session.execute(delete(...)).rowcount`，
  运行时是 `CursorResult`，但 `Session.execute` 签名是 `Result` → **mypy strict 报错**。
  修法：显式 `cast("CursorResult[Any]", ...)`（已 import `CursorResult`），行为不变，
  仍返回本次 DELETE 的命中行数。

**文档补齐**：`docs/09` v0.5（gpu 行改为「服务端已移除」，说明 `UNSUPPORTED_MODULES`）、
`docs/06` 示例注释与变更记录、`docs/19-ui-guide.md`（管理台 4 个 tab、`FieldsView` 作为新增面板模板、`.adm-table`）。

**实库验证**（起真实服务端后检查 `data/presence.db`）：`gpu_percent` 的定义与取值**已自动清理**，
`power_mode` 已种入，字段数 19；`GET /api/v1/admin/fields` 正常返回。

**回归**：backend **167 passed**（mypy 零错误、ruff 全绿）· frontend **58 passed**（tsc 通过、双入口构建成功）·
core **82 passed** · windows **65 passed** · linux **156 用例**（Windows 上 2 条 `0600` 断言不适用）。

**已推送**：适配结果 + 本记录共 5 个文件（`routes_admin.py`、`docs/06`、`docs/09`、`docs/19-ui-guide.md`、`PROGRESS.md`）
已推送到 `origin/main`，提交 **`2fedb2e`**（`c43218f..2fedb2e`，快进，无强推）。
推送后核验：`origin/main:linux` 树哈希 `a17aee0c…a687` 推送前后一致（`clients/linux/` 零改动）。

---

### W20 · `run` 自带 .NET 托盘 + 托盘控制采集 —— ✅ 完成（2026-12-12）

上一轮遗留问题：只跑 `presence_win run` 时托盘依赖 pystray，在本机受限会话里
`ChangeWindowMessageFilterEx` 报 `WinError 5` 后降级——**看似在跑，其实没有托盘**。所有者要求「改」。

**做法**

| 项 | 实现 |
|---|---|
| `run` 也有托盘 | 启动时先 `desktop.ensure_tray()`（.NET），失败才退回 pystray |
| 不留僵尸图标 | `run` 退出时 `desktop.stop_tray()`（读 `tray.pid` → taskkill → 删文件） |
| 单实例 | 托盘脚本内 `Local\presence-tray-icon` 互斥锁 + `tray.pid` 双重保证；GUI 关窗与 run 不会叠图标 |
| 托盘能控制采集 | 新 `control.py`：JSON 行文件命令通道（`pause/resume/flush/quit`），
采集主循环每 tick `drain()` 执行；命令带时间戳（>5 分钟丢弃）、白名单校验、读后立即截断 |
| 命令行同样能控 | 新子命令 `presence_win control <pause|resume|flush|quit>` |

托盘菜单（采集在跑时）：打开配置 / 查看状态 / **暂停 15 分钟** / **立即上报** / **停止采集** / 退出托盘。
「停止采集」发的是 `quit` 而不是 `taskkill`，采集进程会走 `shutdown()` 正常收尾（含离线声明）。

**真机实测（不是 mock）**

```
run 启动          → 托盘进程 1 个，tray.pid=18340，tray_running=True
control pause     → control.jsonl 被采集进程取走（文件清空）
control quit      → 10 秒内：采集进程 0 个、托盘进程 0 个、tray.pid 已删除
```

**修掉的坑**

- `argparse` 位置参数取名 `command` 与子命令 dest **同名互相覆盖**，导致 `presence_win control pause`
  被当成未知命令（`control` 变成了 `pause`）。改名为 `action` 并补了一条回归用例；
- 托盘启动/退出路径上的 `subprocess` 调用补了 `S603/S607` 说明（taskkill 走 `shutil.which` 取全路径）。

**回归**

```
clients/windows  174 → 201 passed（+27：control 11、runtime 5、desktop 11）+ ruff 全绿
backend / core / frontend 未受影响
```

**未做**

- 托盘图标仍是系统默认图标；
- `control` 通道是「尽力而为」：没有 ack，命令文件被读走就算送达（对本地单用户场景够用）。

---
### W19 · Windows 桌面集成（无命令行 GUI + .NET 托盘 + 原生通知）—— ✅ 完成（2026-12-12）

所有者要求：**GUI 以无命令行形式启动；关闭 GUI 后弹 Windows 原生通知提示「正在后台采集」，
并显示托盘图标；此处可以直接调 .NET。**

**做法**

| 需求 | 实现 |
|---|---|
| 无命令行 | `config-gui --detach` → `spawn_config_gui()` 用 **pythonw.exe** 另起进程后立即返回；实测进程为 `pythonw.exe`，无 conhost |
| 关窗通知 | `desktop.on_window_closed()` 在窗口关闭后探测采集状态，再拉起托盘；托盘脚本里 `ShowBalloonTip(6000, …)` 弹一次原生气泡 |
| 托盘图标 | **PowerShell + `System.Windows.Forms.NotifyIcon`**（不新增 Python 依赖），常驻独立进程，隐藏窗体跑消息循环 |
| 状态一致 | 采集在跑 → 「presence · 后台采集中」+「正在后台采集…」；没在跑 → 「采集未运行」+ 菜单多一项「启动采集」（不谎报） |

托盘菜单：打开配置（pythonw）/ 查看状态（气泡显示设备、队列、鉴权）/ 启动采集（仅未运行）/ 退出托盘；
双击图标 = 打开配置。另加 `presence_win tray` 子命令，可手动把托盘找回来。

**过程中撞到的三个坑（都已修）**

1. **harness 崩了一次**（`subprocess-local` 3161），当时 `desktop.py` 的补丁没落盘；
   恢复后重新应用并逐条校验，没有半截状态进仓库。
2. **`%LOCALAPPDATA%` 在本会话不可写**（AppData 整个目录写不进去，和之前 `%TEMP%` 一样）。
   只拼路径不探测的话托盘会**静默失效**——现在按 `%LOCALAPPDATA%` → `%APPDATA%` →
   **配置文件所在目录** → 临时目录逐级做真实写入探测；本机回退到配置目录后才跑通。
3. 托盘目录原本做了进程内缓存，导致单测之间互相污染（缓存命中别的用例的临时目录）；
   已去掉缓存（每次探测一次，代价可忽略）。

**真机验证（不是 mock）**

```
python -m presence_win config-gui --detach   → 退出码 0，窗口出现（pythonw.exe，无控制台）
发 WM_CLOSE（等价点×）                        → GUI 进程归零
                                             → 自动出现 powershell.exe 跑 tray.ps1
tray.ps1                                     → notify.Text = 'presence · 后台采集中'
                                             → ShowBalloonTip(6000, 'presence', '正在后台采集…')
```

**回归**

```
clients/windows  151 → 172 passed（+21：desktop 21 例）+ ruff 全绿
backend / core / frontend 未受影响
```

**未做**

- 托盘图标用的是系统默认图标（`SystemIcons.Application`），没有做专属 .ico；
- 「查看状态」的气泡是点击时现查（隐藏进程 + 临时文件），没有做常驻刷新；
- `run` 内嵌的 pystray 托盘与本 .NET 托盘并存（职责不同），未来若统一需先做进程间状态通道。

---
### W18 · Windows 客户端配置 GUI 扩展（服务器 / Token / 连接状态）—— ✅ 完成（2026-12-12）

所有者要求把 Token 输入、与服务器的通信状态、IP（服务器地址）配置都集成进 GUI。
原先 `config-gui` **只**管键盘接入，Token 只能靠 `init` 命令行、服务器地址只能手改 YAML。

**窗口结构（`presence · 客户端配置`，621×635）**

| 区块 | 内容 |
|---|---|
| 服务器与设备 | `base_url`（默认 `http://127.0.0.1:8000/api/v1`）、设备 ID、**Token 输入**（`show="*"` + 显示开关） |
| 凭据 | 「已保存 Token（长度 N，存于系统凭据库）」/「未保存」/「读取失败」+ 「查凭据」「移除」 |
| 连接状态 | 「测试连接」按钮 + 一行结果；**打开窗口自动探测一次**，后台线程执行不卡界面 |
| 键盘接入 | 原有 5 项 + **平均速度采样周期（30–600）** |

**实现要点**

- 新增 `presence_win/client_settings.py`（不导入 tkinter，纯逻辑可单测）：
  `load_client_draft` / `validate_client_draft` / `save_client_draft` / `stored_token_state` /
  `forget_token` / `check_connection`；
- **Token 永不写 YAML**：只进系统凭据库（`credentials.save_token`），保存后输入框清空、回到掩码；
- 连接探测是**真的发请求**：先 `GET /healthz`（探活 + 取版本），再带
  `Authorization`/`X-Timestamp`/`X-Nonce` 打只读的 `GET /devices/{id}/server-time`（验 Token）；
  失败按 401 / 403 / 404 / 409 / 429 / 5xx 给中文原因，另报本机时间偏差（≥3s 提示校准）；
- 界面只显示 Token **长度**，从不回显原文；
- `check_connection` 支持注入 `http_get`，测试不联网。

**真实端到端验证（不是 mock）**

拿本机演示实例跑通：`ok=True | 已连接 · v0.2.0 · 鉴权通过 · 30 ms`。
过程中发现并修掉一个**我自己造的坑**：

> 新写的单测用 `save_client_draft(token=...)` 落盘，结果把假 Token 写进了**本机真实凭据库**，
> 覆盖了正在使用的设备 Token（`stored_token_state` 读到的是 `pst_b…`，与库里 `pst_EsmH…` 哈希不符）。
> 现在所有测试都用 `monkeypatch` 注入假凭据库，并在用例注释里写明原因；
> 演示设备的 Token 已通过 `POST /admin/devices/{id}/tokens` 重新签发并写回凭据库。

**回归**

```
clients/windows  119 → 151 passed（+32：client_settings 32 例）+ ruff 全绿
backend 219 / core 150 / frontend 182 / tsc 通过    （未受本轮影响）
clients/linux    184 passed, 2 failed（Windows 文件权限语义，既有问题）
```

**未做**

- 托盘图标仍是坏的（`ChangeWindowMessageFilterEx` 在受限会话下 `WinError 5`），GUI 已能替代大部分用途；
- GUI 里没有「重新注册设备」入口（设备由管理台创建，符合当前权限模型）。

---
### W17 · 全量回归 + 端到端冒烟 —— ✅ 完成（2026-12-12）

所有者要求「跑一遍能跑的，冒烟测试一下先」。这轮不改业务代码，只补任务入口与回归证据。

**新增 `scripts/smoke.py`（41 项断言）**

起一个**干净数据目录**的临时实例（不碰本地演示库），只用标准库 `urllib` 走真实 HTTP，
故意**不 import 后端代码**——验证的是「外部客户端按文档能不能跑通」：

| 分组 | 覆盖 |
|---|---|
| 健康与版本 | `/healthz`、`/readyz`、`/public/version` 的 `commit`/`built_at` |
| 公开页 | `theme.mode`（默认 light）、`ui` 配置块、无设备时 `devices: []` |
| 访客自述 | `CF-Connecting-IP` 优先于 `X-Forwarded-For`；iPhone UA → `mobile` + `iOS` |
| 鉴权 | 无 Token 401 / 有 Token 200 |
| 上报 | 注册设备（一次性明文 Token）、`heartbeat`、`fields`（含 `keyboard_avg_kpm`） |
| 条件文案 | 平均 200 次/分 → 「奋笔疾书」；私有字段不出现在公开 payload |
| 规则编辑 | 自定义规则立即生效；非法字段 422 |
| 主题/外观 | `theme.mode` 下发与非法值 422；`ui`（glass/页脚/PSK）下发 |
| registry | 22 个字段；`keyboard_avg_kpm` float/private/min_interval 60 |
| 生命周期 | `offline` → 公开页转离线；隐私模式 → `privacy_mode: true`、`devices: []`、无 `profile` |

**真实结果**

```
python scripts/dev.py test    backend 219 / core 150 / windows 119 / frontend 182 / tsc 通过
                              clients/linux 184 passed, 2 failed（Windows 权限语义，非本次改动）
python scripts/dev.py smoke   41/41 项通过
```

**顺手修的开发环境问题**

`dev.py` 首次跑 vitest 时 19 个文件全报 `EPERM: mkdir ...\Temp\...`：受限环境下系统 `%TEMP%`
不可写，Node 的 `os.tmpdir()` 直接失败。现在 `dev.py` 跑 node 系命令时把 `TEMP/TMP/TMPDIR`
指到 `frontend/node_modules/.vite-tmp`，不再依赖宿主临时目录。

**真机渲染抽检（headless Edge dump-dom，非新增依赖）**

对运行中的演示实例（`:5173` + `:8000`）：

- `<html data-theme="light">` ✔；可见文本含昵称/简介/「很可能正在使用设备」/设备卡
  （CPU 23%、内存 76%、键盘「很少」、运行 12 小时、有线）/「16 秒前」；
- PSK Reporter 卡（标题 + 打开外链 + 「数据待接入」占位）✔；
- 访客卡：IP + 桌面/Windows/Edge，外部探测 `62.106.70.123` 且正确提示「两者不一致（可能经代理）」✔；
- 页脚单行 `© 2026 森林` + 隐私按钮 + 「主题：跟随服务器」✔。

---
### W16 · 目录规整（客户端四端同级、清死目录、文档规范化）—— ✅ 完成（2026-12-12）

**背景**：所有者问「这个目录规范吗」。诊断结论是主干没问题（monorepo 分层清晰、测试跟包、
构建产物零入库），但有三处是两次决策叠加留下的债：客户端三种放法、`config/` 死目录、`demo/` 原型遗留。
所有者拍板：**linux 也要和 core/windows 待在一起**，demo 删掉。

**结构变更（全部 `git mv`，保留历史）**

| 变更 | 说明 |
|---|---|
| `core/` → `clients/core/` | 共享核心与三端客户端同级 |
| `linux/` → `clients/linux/` | 另一条开发线的目录，**这次动了，必须通知对方** |
| 删除 `config/` | 全仓库无代码读取（grep `presence.example.yaml`/`PRESENCE_CONFIG` 零命中），是规划遗留 |
| 删除 `demo/` | 29 KB 单文件静态原型，深色老版、无任何引用，已被 `frontend/` 取代 |
| `UI.md` → `docs/19-ui-guide.md` | 纳入 00–20 编号体系 |
| `ACCEPTANCE-stage3.md` → `docs/20-acceptance-stage3.md` | 同上 |
| 新增 `scripts/dev.py` | `test` / `build` / `bundle` / `check` 四个任务；**不引入 make**（Windows 上没有） |

**连带修掉的技术债**

- `clients/windows/pyproject.toml`：`pythonpath = ["../core", "../../core"]`（用双路径兼容目录不对称）
  → **`["../core"]`**；
- `clients/linux/pyproject.toml` 的注释同步（路径恰好不变）；
- 本地工作副本与仓库布局**现在完全一致**，`PROGRESS` 的映射表、`README` 的「本地 ↔ 仓库」章节都改成同名同层。

**文档规范化（本轮一并做）**

- `README.md`：目录树重写（四端同级、docs 00–20、api/clients 子目录、19/20 新位置），
  明确「顶层只放必需且高频的东西」，并记录删掉的两个目录；
- `docs/00`：索引补 19/20 两行（标注原路径），路径说明改为「本地与仓库同名同层」；
- `docs/03`、`docs/10`、`docs/18`、`docs/api/README`、`clients/android/README`、`agent.md`：
  所有 `core/`、`linux/` 表述改为 `clients/core/`、`clients/linux/`。

**回归（新布局下）**

| 套件 | 结果 |
|---|---|
| `backend/` | **219 passed** |
| `clients/core/` | **150 passed** |
| `clients/windows/` | **119 passed** |
| `clients/linux/` | **184 passed / 2 failed / 2 skipped**（失败为 Windows 环境差异：两例断言文件权限 0600，改动前同样失败，与本次结构无关） |
| `frontend/` | **182 passed**、`tsc` 通过、构建成功 |

**风险与后续**

- `clients/linux/` 属另一条开发线，它下次 pull/push 前必须知道路径已变（否则会重新建出根目录 `linux/`）；
- `scripts/dev.py` 的 `test` 任务在 Linux 上会自动跳过不存在的 venv，需实机再验一次调用。

---

### W15 · 主题切换 + 条件状态文案 + 平均敲击速度 —— ✅ 完成（2026-12-12）

**所有者要求**：① 现在的界面太暗，做蓝粉白配色 + 样式切换 + 自定义样式；
② 在线状态文本可自定义、支持条件触发；③ 客户端每分钟采样并上传**平均敲击速度**，
用来驱动「奋笔疾书（大于某值）/ 干不动一点（小于某值）」这类可自定义预设状态。
分工：主智能体做服务端契约与文档，三个子智能体分别做公开页主题、管理台编辑、客户端采样。

**1. 服务端契约（主智能体）**

| 项 | 内容 |
|---|---|
| 新字段 `keyboard_avg_kpm` | float / **private** / ttl 120 / **min_interval 60**，`BUILTIN_FIELDS` 第 22 个；`RANGES` 0–100,000 |
| 新设置组 `status_rules` | `{enabled, rules[]}`，每条 `{field, op, value, text, tone}`；≤10 条、**按顺序首个命中**、文案 1–40 字 |
| 规则字段白名单 | `keyboard_avg_kpm` / `keyboard_rate_kpm` / `keyboard_last_1m` / `cpu_percent` / `memory_percent` / `battery_percent` / `disk_percent` / `uptime_seconds` |
| 规则语义 | **只替换展示文案**（`state_label`），不改活动判定算出的 `state`；只用新鲜证据（过期/不可用不参与）；可用 private 字段做条件 |
| 主题 `mode` | `theme.mode` ∈ `light|dark`，默认改为 **light（蓝粉白）**：`#4f7cf7` / `#f48fb1` / 浅色渐变 / overlay 0.08 / card_opacity 0.92 |
| 校验 | `_validate_status_rules`（未知键/非法字段/运算符/阈值/文案/色调/超 10 条 → 422）；`theme.mode` 非法 → 422 |

**2. 公开页主题系统（子智能体 `theme-web`）**

- `tokens.css` 拆成两套完整色板（`data-theme="light|dark"`），浅色是新的**蓝粉白**（白卡、蓝粉强调、正文 `#1e2430`，对比度 ≥ 4.5:1）；
- 4 个访客可选预设：**樱雪**（蓝粉白）/ **雾蓝** / **深夜** / **墨绿**，选择写 `presence:theme`，**优先级：服务端 theme < 访客预设 < 所有者 custom_css**；
- `ThemePanel` 显示当前预设名 + 展开选择 + 「跟随服务器」；隐私模式清 `presence:theme`；
- 毛玻璃/背景图蒙层按 mode 区分（浅色用白蒙层，暗图也能读）；切主题不重排、不闪、`reduced-motion` 关闭过渡；
- 真机渲染核验（headless Edge + CDP，非新增依赖）：1280/390/320 三种宽度、浅深两套，`scrollWidth == 视口宽`、溢出元素 0；像素采样确认浅底 `#f7f9fe`、深底 `#0b0d12`；管理台仍是深色未受影响。

**3. 管理台（子智能体 `rules-admin`）**

- 新增「状态文案」tab（`views/StatusRulesView.tsx`）：规则增删/上下移、字段与条件下拉、阈值、文案（≤40 字实时计数）、色调；整组 `PUT /settings/status_rules`；「恢复默认两条」；
- 「界面 → 配色」与「设置 → 主题」共用 `admin/theme.ts`：模式 radio（light/dark）+ `<input type=color>` + 十六进制校验 + 两个快捷预设（蓝粉白 / 深夜），保存走整组 `PUT /settings/theme`（含 `mode`，修掉了从设置页保存会丢 mode 的隐患）。

**4. 客户端（子智能体 `calc-client`）**

- 新配置 `keyboard.sample_seconds`（默认 60，30–600）；
- core 新增 `MinuteAverage`：**每满一个采样周期才结算一次**，`avg = 增量 × 60 / 实际跨度`（1 位小数）；周期内重复采集返回上次结果（不重算、不推进基线）；
- 不可用语义沿用：周期未满 / 计数回退 / 来源不可用 / 跨度 > 2×周期 → `unavailable`，**0.0 只有在真的整分钟没敲时出现**；
- Windows 新增第 3 个采集器 `keyboard_avg_kpm`（interval 60），`status()["keyboard"]` 增加 `avg_kpm` / `avg_settled_at`；
- **时间戳**：字段走 `POST /fields`，请求体 `observed_at` 就是采样时刻（已满足「上传带时间戳」），本地另在 status 里记结算时刻便于排错。

**回归（同一台机）**

| 套件 | 结果 |
|---|---|
| `backend/` | **219 passed**（200 → +19）；`ruff` 全绿；`mypy app` 35 files no issues |
| `frontend/` | **182 passed / 19 文件**（133 → +49）；`tsc --noEmit` 通过；双入口构建成功（主 CSS 12.38 kB / 管理 JS 52.65 kB，gzip 15.57） |
| `clients/core/` | **150 passed**（110 → +40）；`ruff` 全绿 |
| `clients/windows/` | **119 passed**（106 → +13）；`ruff` 全绿 |
| `clients/linux/` | 零改动 |

**未做 / 待确认**

- 公开页与管理台的「主题」编辑入口有两处（界面页配色 / 设置页主题），本轮已共用同一份 payload 逻辑，**要不要只保留一处**等所有者决定；
- `custom_css` 想覆盖 `--accent` 这类变量需要 `!important`（服务端/预设写在 `<html>` 内联样式上），已写进 `docs/19-ui-guide.md §5.7`；
- 规则触发只改了文案，**没做**「按规则换卡片颜色」（`tone` 目前只透传、前端未用于配色）；
- 实机验证待做：解锁后敲 1 分钟，看 `keyboard_avg_kpm` 结算与「奋笔疾书/干不动一点」是否按阈值切换。

---
### W14 · 版本回报 + 公开页/管理台 UI 扩展 —— ✅ 完成（2026-12-12）

**背景**：所有者问「接口有没有版本回报」→ 答案是没有（`/healthz` 只回 `{"status":"ok"}`，
`/openapi.json` 的 `version` 是硬编码 `0.1.0`，与部署的 commit 无关）。同轮要求改公开页与管理台的
一批界面能力，并「同步」上游。

**0. 先同步上游**：本地 `presence/` 从 `cf693db` 镜像（216 个文件：backend/core/linux/
clients/windows/frontend/docs/deploy/scripts + 根文件），之后所有改动都在同步后的树上做。

**1. 版本回报（backend）**

| 位置 | 内容 |
|---|---|
| `app/__init__.py` | `__version__` 升到 **0.2.0**，作为唯一真源（`main.py` 的 `FastAPI(version=…)` 改用它） |
| `app/build_info.py`（新） | `build_info()` → `{name, version, api, commit, built_at}`；commit/time 来自构建期环境变量，没配就是 `null`（不编造） |
| `GET /api/v1/public/version`（新，公开） | 部署后一条 curl 确认线上版本与提交 |
| `/healthz`、`/readyz` | 各加一个 `version` 字段（只含语义版本） |
| `backend/Dockerfile` + `docker-compose.yml` | `ARG BUILD_COMMIT/BUILD_TIME` → `ENV PRESENCE_BUILD_*`；compose 从 `.env` 传入 |
| `scripts/make_deploy_bundle.py` | 打包时额外生成 `BUILD_INFO`；服务器上 `cat BUILD_INFO >> .env` 即可注入 |

**2. 公开页外观配置（backend）**

- 新设置组 `ui`（`app/db/seed.py`）：`glass` / `background_image` / `custom_css` / `custom_js` /
  `footer_text` / `pskreport{enabled,title,note,link}` / `visitor_card{enabled,probe_url}`；
- `PUT /api/v1/admin/settings/ui` 走既有通用设置接口，新增**嵌套对象校验**（未知子键 422、
  子键缺省用默认补齐）、**多行文本**（CSS/JS 允许 `\n`，各 8000 上限）、外链必须 http(s)、
  整组上限 32 KB；
- `privacy/serializer.py::public_ui()` 白名单导出并截断，随 `presence` 一起下发（隐私模式下也保留，
  因为隐私提示本身要按外观配置渲染）；
- **键名用 `link` 而不是 `url`**：公开 payload 有一条「不得出现 `url` 键」的隐私不变量测试，
  因此所有公开外链统一叫 `link`；
- `GET /api/v1/public/whoami`（新，公开）：访客自己的 IP（`CF-Connecting-IP` → `XFF` 首段 → 直连）
  + UA 粗分类（`app/ua.py`：`desktop/mobile/tablet/bot`、系统、浏览器），**不做地理/运营商解析**、
  不落库、不写日志；`probe_url` 只回传给前端，由前端自行请求第三方。

**3. 公开页（子智能体 `public-ui`）**

可选毛玻璃（`ui.glass`，14px，平面态仍保持原设计）、背景图可替换（`ui.background_image`，
真正画到页面上并加双层暗化）、移动端适配（`viewport-fit=cover`、`100dvh`、≤640px 单列、
40px 点击区、安全区）、**页脚精简为单行**（`© 年份 昵称` + 「隐私」折叠按钮；参考
`10.2.3.27:8090` 的极简页脚）、PSK Reporter 预留展示位（关闭时不渲染、无数据只显示占位）、
访客 IP 卡（`/whoami` + 可选外部探测对照，失败静默）。

**4. 管理台（子智能体 `admin-ui`）**

总览**心电图式心跳指示**（数据只来自现成的 `admin/devices`，12 秒轮询、页面隐藏暂停、
`prefers-reduced-motion` 下静态）、「界面」页新增外观/注入/PSK/访客卡四组编辑（整组 PUT）、
**头像可修改**（URL + 文字，实时预览，URL http(s) 校验，不做文件上传）、
总览底部版本行（取不到就隐藏）。

**回归（同一台机、同一时段）**

| 套件 | 结果 |
|---|---|
| `backend/` | **195 passed**（183 → +12）；`ruff` 全绿；`mypy app` 35 files no issues |
| `frontend/` | **133 passed / 16 文件**（73 → +60）；`tsc --noEmit` 通过；双入口构建成功（主 JS 24.05 kB gzip 8.77、管理 JS 39.78 kB gzip 12.34） |
| `clients/core/` | 未改动（沿用 110 passed 基线） |
| `clients/windows/` | 未改动（沿用 114 passed 基线） |
| `clients/linux/` | 只镜像上游，未改动 |

**未做 / 已知限制**

- 访客卡与心电图**只做了 jsdom 组件测试**，没有真机浏览器截图（本机无浏览器调试入口）；
- 头像只支持 http(s) URL，**没有文件上传**（需要新接口与存储，留到下一轮）；
- PSK Reporter 只做「展示位 + 占位」，真实数据源（抓 spot 或自建接口）未接；
- `custom_js` 若被站点 CSP 禁止内联脚本会静默失效（样式注入不受影响）。

---

### W13 · 部署交付物（容器环境契约）—— 🟡 文件已就绪，待服务器验证（2026-12-12）

所有者准备在服务器上开容器，本轮给出「可接受的配置环境」并落成文件（都在仓库里）：

| 文件 | 作用 |
|---|---|
| `docker-compose.yml` | 项目名固定 `presence`；单服务 `api`；端口 `127.0.0.1:${PRESENCE_API_PORT:-18080}`（**不对外**）；`./data` 唯一持久卷；非 root、`read_only`、`cap_drop: ALL`、`no-new-privileges`；内存 256m / 0.5 核；json-file 日志 3×10m；healthcheck 打 `/readyz` |
| `backend/Dockerfile` | `python:3.12-slim`；源码树放 `/app`（启动迁移要按 `parents[2]` 找 `alembic.ini`，装进 site-packages 会找不到）；uid 10001；`uvicorn --proxy-headers --forwarded-allow-ips "*"`（端口只发布在回环，XFF 才可信，按 IP 限流才准） |
| `backend/.dockerignore` | 排除 `.venv`、测试数据、缓存、`tests/` |
| `deploy/openresty/presence.conf` | 只新增站点文件：`127.0.0.1:8080` 监听；`real_ip_header CF-Connecting-IP`（拿访客真实 IP）；安全响应头；`/` 静态 + `/assets/` 长缓存（用 `expires` 而非 `add_header`，避免丢掉 server 级安全头）；`/api/` 与 `/api/v1/admin/` 反代到 `127.0.0.1:18080`；管理台留 IP 白名单位置；`client_max_body_size 16k` 与服务端一致 |
| `deploy/openresty/presence-zones.conf` | **可选**反代层限流区（须在 http 块，放 `conf.d/`；主配置不 include 时**不要**为它改全局配置） |
| `deploy/README.md` | 环境契约：宿主机要求、目录布局、环境变量表、端口/卷契约、预检清单、上线步骤、验收、备份/升级/回滚、明确不做的 5 条、待确认 3 个问题 |
| `docs/15` | 顶部加指针，声明与 `deploy/README.md` 冲突时以后者为准 |

**未验证（本机没有 Docker / OpenResty）**：镜像未在本机 `docker build`，站点文件未在本机
`openresty -t`。服务器上必须按 `deploy/README.md` §6/§7 先跑预检再 `docker compose build`
与 `openresty -t`，任一步报错把输出发我。

**待所有者回答**：① OpenResty 是宿主进程还是容器（决定 `proxy_pass` 用回环还是容器网络别名）；
② 主配置是否 include `conf.d/*.conf`（决定反代层限流能否用）；③ 域名/隧道名与管理台保护方式。

---

### W12 · 键盘状态接入（KeyStats 累计计数 → 布尔值 + 浮点数）—— ✅ 完成（2026-12-12）

**所有者要求（本轮红线）**

1. 参考 `C:\Users\21451\Desktop\demo\keyStats`（KeyStats：macOS/Windows 键鼠统计应用）；
2. **只读当前键盘的总输入计数**，对外输出**只有一个布尔值 + 一个浮点数**；
3. 布尔值 = 是否活跃，默认「一分钟内累计敲击 ≥ 50 次」；
4. 浮点数 = 每分钟敲击速率；
5. 修改 core 的「记录部分」，并把这两个数接入服务端；
6. Windows 端做一个**配置 GUI**（交子智能体 `kbd-gui` 完成）；
7. 不动 `clients/linux/`，中文注释文档，隐私红线不放宽。

**数据来源（只读，方式 B）—— 实机发现两种发行版，都支持**

所有者机器上装的是 **KeyStats v1.0.2 安装包**（`I:\KeyStats-V1.0.2-full-win-x64\`），
它**不用 JSON，而是 SQLite**（`Data\key-stats.db`，WAL 模式）；demo 源码那套才是 `daily_stats.json`。
本轮据此把数据源做成**按路径自动识别**，两种形态都能接：

形态 | 数据位置 | 只读的内容
---|---|---
SQLite（v1.0.2，实机） | `<安装目录>\Data\key-stats.db` | `minute_buckets.total_count` 当日求和
JSON（demo 源码） | `%LOCALAPPDATA%\KeyStats\daily_stats.json` | `date` + `keyPresses`

SQLite 版逐键次数存在 `counts` BLOB 里，本项目只执行一条 SQL（只出现聚合列）：
`SELECT COALESCE(SUM(total_count),0) FROM minute_buckets WHERE bucket_start_utc >= <今天0点>`；
连接 `mode=ro` 只读打开，不写、不 checkpoint。JSON 版用 `object_pairs_hook` 在解析阶段丢弃逐键结构。
两种形态都只提供「累计总量」，因此「一分钟内几下」仍是采样差值（`keyboard_counter`）。

**core 的「记录部分」（新模块 `clients/core/presence_client_core/keyboard_counter.py`）**

累计值没有事件流，因此按采样差值算窗口：每 10–15 秒读一次累计值 → 取「不晚于 now−窗口」的
最后一个样本作参考 → `窗口内次数 = 当前 − 参考`，`kpm = 次数 × 60 / 实际跨度`，
`active = kpm ≥ 阈值`。同一时刻重复调用幂等（两个采集器共用一次采样）。

**以下情况一律 `unavailable`（上报 null），绝不用 0 或旧值冒充**：窗口未跑满、累计计数回退
（跨天/KeyStats 重启）、文件缺失/非法/非 UTF-8/超大、`date` 不是今天、相邻样本间隔 > 2×窗口。

**接入服务端（两个字段，无新接口）**

| 字段 | 类型 | 隐私 | TTL | 说明 |
|---|---|---|---|---|
| `keyboard_active` | boolean | **public** | 120s | 客户端本地判定的「窗口内是否活跃」 |
| `keyboard_rate_kpm` | float | private | 120s | 每分钟速率（两位小数），只存储不对外 |

- 走普通 `POST /devices/{id}/fields`；字段定义在 `backend/app/db/seed.py`，
  取值范围在 `app/ingest/values.py::RANGES`（0–100000）；
- 活动判定：`app/analysis/engine.py` 把 `keyboard_active=true` 当作与 `keyboard_last_1m`
  达阈值**同级**的 ACTIVE 证据，并把它加入 `core_keys`（有它就不算 unknown）；
- 公开页：`keyboardLevel()` 在缺少 `keyboard_last_1m` 时用 `keyboard_active` 兜底
  （true→活跃 / false→很少），仍然只显示等级、不显示次数。

**配置（新键 4 个）**

```yaml
keyboard:
  source: keystats              # http | keystats | both（代码默认 http，示例/init 模板为 keystats）
  source_path: '%LOCALAPPDATA%\KeyStats\daily_stats.json'
  active_threshold_per_minute: 50   # 1–100000
  active_window_seconds: 60         # 60–3600
```

生效条件仍是**双开关**（`modules.keyboard` 与 `keyboard.enabled` 同时为 true）；
`source` 不含 `http` 时**不启动**本地回环接收端（core 的 `build_keyboard_receiver` 已按此收紧）。

**Windows 配置 GUI（子智能体 `kbd-gui`）**

| 文件 | 作用 |
|---|---|
| `presence_win/keyboard_settings.py` | 纯逻辑：`load_draft` / `validate_draft` / `save_draft`（原子写入，坏 YAML 不覆盖，`pst_` 拒绝） |
| `presence_win/gui.py` | tkinter 窗口（导入不建窗；无 tkinter/无桌面 → 一行中文 + 退出码 2） |
| `presence_win/cli.py` | 新增子命令 `config-gui`（`--config` 默认与 `run`/`status` 一致）；`init` 模板补 4 个键盘键 |
| `tests/test_keyboard_settings.py` | 25 个用例（默认值、范围、保留其它段、原子写、坏文件不覆盖、Token 前缀拒绝…） |

GUI 只改 `keyboard` 段与 `modules.keyboard`（一个复选框同写两处），不读不写任何 Token。
保存为原子写入，坏 YAML 不覆盖；**重新序列化整份 YAML 时只保留文件头注释**（含「Token 不进本文件」
提醒），段内注释不保留，无改动时完全不重写文件——这是本轮已知取舍，已写进 `docs/09`/`docs/11`。

**改动文件清单（本轮）**

- core：`keyboard_counter.py`（新）、`config.py`、`client.py`、`tests/test_keyboard_counter.py`（新）、`tests/test_config.py`
- windows：`collectors/keyboard.py`（新）、`collectors/__init__.py`、`runtime.py`、`config.example.yaml`、
  `keyboard_settings.py`（新）、`gui.py`（新）、`cli.py`、`tests/test_keyboard_collector.py`（新）、`tests/test_keyboard_settings.py`（新）
  —— 其中 `collectors/keyboard.py` 在实机联调后**追加 SQLite 数据源**（`read_sqlite_total` + 按路径自动识别）
- backend：`db/seed.py`、`ingest/values.py`、`analysis/engine.py`、`tests/test_ingest.py`、`tests/test_analysis_engine.py`
- frontend：`lib/format.ts`、`components/DeviceCard.tsx`、`tests/format.test.ts`
- docs：`06`、`07`、`09`、`11`；本文件

**实机联调（2026-12-12 14:41，所有者真机敲击，一次成功）**

本地起真实服务端（`127.0.0.1:8000`）+ 真实客户端（采集间隔 5 秒、阈值临时降到 20/分钟），
所有者按提示连续敲键盘，观测器同步记录两边：

```text
14:40:54  KeyStats 今日累计=4328  | 服务端 active=false  rate=0
14:41:14  累计=4346  (+18)        | 服务端 active=false  rate=18     ← KeyStats 首次落盘
14:41:54  累计=4499  (+153)       | 服务端 active=true   rate=171    ← 越过阈值
14:42:14  累计=4521               | 服务端 active=true   rate=175
14:42:54  累计=4521               | 服务端 active=true   rate=22     ← 敲击滑出 60 秒窗口
14:43:14  累计=4521               | 服务端 active=false  rate=0
```

- 公开接口 `GET /api/v1/public/presence`：设备 `state=active`、`keyboard_active=true`，
  总体 `likely_active / 很可能正在使用设备`（与 `docs/07` 的 ACTIVE 证据规则一致）；
- `keyboard_rate_kpm` 在库里是 private（公开接口不出现），值随窗口滑动 0 → 18 → 171 → 22 → 0；
- 端到端延迟 ≈ **几十秒**（取决于 KeyStats 落盘节奏；本次约 30–40 秒），停止敲击后约 1 分钟回落；
- 说明：本次为便于演示把 `active_threshold_per_minute` 设为 **20**（代码默认仍是 50）。

**回归（同一台机、同一时段）**

| 套件 | 结果 |
|---|---|
| `backend/` | **173 passed**（167 → +6）；`ruff` 全绿；`mypy app` 33 files no issues |
| `frontend/` | **59 passed**（58 → +1）；`tsc --noEmit` 通过；`vite build` 双入口成功 |
| `clients/core/` | **110 passed**（82 → +28）；`ruff` 全绿 |
| `clients/windows/` | **114 passed**（65 → +49）；`ruff` 全绿 |
| `clients/linux/` | **零改动**（另一条线） |

**真实链路冒烟（本地，合成数据）**：喂 0/13/26/39/52 五个采样（间隔 15 秒）→
前 4 次均为 `unavailable/None`（窗口未跑满），第 60 秒得到
`keyboard_active=True`、`keyboard_rate_kpm=52.0`；上报 payload 只有这两个值，
用 `json.dumps` 检查不含任何逐键信息。`presence-client config-gui --help` 退出码 0。

**已推送**：本记录与 33 个文件（26 改 + 7 新）已推送到 `origin/main`，提交 **`83a6f11`**
（`e2c45c8..83a6f11`，快进，无强推）。推送前在**仓库布局**（工作副本 `presence-push/`）复跑：
backend **173** / core **110** / windows **106**，`ruff` 全绿；`origin/main:linux` 树哈希
`a17aee0c…a687` 推送前后一致（`clients/linux/` 零改动）；暂存区无 Token、`.env`、venv 或缓存文件。

**未完成 / 待所有者**

- ✅ **实机已验（2026-12-12 14:41）**：真实 KeyStats（v1.0.2，SQLite）运行时，敲击后约 30–40 秒
  服务端出现 `keyboard_active=true`、`rate=171`，公开页转 `active / 正在使用`，停手约 1 分钟回落
  （明细见本节「实机联调」）；
- ⏸ 实机：跨天后第一分钟显示未知（等新基线），不报 0（需等到 0 点后复验）；
- 已知取舍：KeyStats 未运行时（今天已写过数据但不再增长）速率会趋近 0 → 判「不活跃」。
  这是"唯一能看到的事实"，不是伪造；若需要更强语义，下一轮可加「KeyStats 进程存在性」检查。
- 说明：KeyStats 落盘有节奏（本次首次落盘比敲击晚约 30 秒），所以「活跃」会比真实敲击稍有延迟；
  若所有者希望更快，可缩短 `collect_interval_seconds`（已经是 5 秒），但**客户端无法快于对方的写库**。

---

### N2 · Linux 客户端 `clients/linux/` —— ⏸ 暂缓（D-L1）

- 已完成 30 个文件、**49 passed / ruff 全绿**，详见 `presence/clients/clients/linux/HANDOFF.md` 与 `docs/10` 顶部状态头。
- 恢复时第 1 步：按 `HANDOFF.md` §3 补 8 个测试文件（conftest 假件已就绪），基线 49 passed。

### N3 · 集成与交付物 —— 大部分已完成

- ✅ `presence/（已删除的 config/presence.example.yaml）`（已校验与 `DEFAULT_SETTINGS` 键完全一致）
- ✅ `presence/.env.example`（逐条标注阶段 3 已实现 / 阶段 4-5 规划）
- ✅ `presence/README.md`（启动三步、测试命令、隐私边界摘要）
- ✅ `docs/` 同步：04 / 05 / 06 / 08 / 09 / 10 已更新并加变更记录；09 本轮按 W3 完成。
- ✅ `presence/docs/20-acceptance-stage3.md`（含 §4 Windows 逐项与 §4.5 未覆盖项）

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

阶段 3 的**服务端 / 公开页 / 管理台 / Windows 客户端 / 客户端核心 / 键盘状态接入**全部完成并通过自动化；
**Linux 端**由另一条开发线完成（156 用例）并已同步进仓库；仓库已在 GitHub
（`BA7OGJ/am-i-still-online`，`main` = `e2c45c8`）。剩下的都是**阶段 4/5**，以及只有所有者能做的实机验收。

### 10.2 当前基线（照抄用）

| 套件 | 命令（在对应目录） | 结果 |
|---|---|---|
| backend | `.venv\Scripts\python -m pytest` / `-m ruff check .` / `-m mypy app` | **195 passed** / 全绿 / 35 files no issues |
| frontend | `node node_modules\vitest\vitest.mjs run` / `tsc --noEmit` / `vite build` | **133 passed** / 通过 / 双入口 |
| core | `..\.venv\Scripts\python -m pytest` | **110 passed** |
| windows | `..\.venv\Scripts\python -m pytest`（`PYTHONPATH=..\core`） | **114 passed** |
| linux | `..\.venv\Scripts\python -m pytest` | 156 用例（Windows 上 2 条 `0600` 断言不适用） |

### 10.3 三条候选路径（按建议顺序）

**A. 实机验收（约 15 分钟，只有你能做）** ← 建议先做
关掉 `docs/17` §2.5 里还剩的 ⏸：VS Code 前台名是否正确、锁屏 ≤10 秒、常驻内存 < 60 MB / 空闲 CPU < 1%、
无管理员权限可运行、网络 `dwOperStatus=5` 判定；再按 W12 做键盘两条（1 分钟内变活跃/停手回落、跨天不报 0）。
做完这一项，阶段 3 才算真正盖章。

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
- presence/docs/19-ui-guide.md —— 前端技术栈与定制方式

当前事实：
- 阶段 3 全部完成：backend 173 / frontend 59 / core 110 / windows 105 / linux 156 用例
- 仓库 https://github.com/BA7OGJ/am-i-still-online（main = e2c45c8），本地与远端已同步
- 键盘状态接入已完成（KeyStats 累计计数 → keyboard_active 布尔 + keyboard_rate_kpm 浮点，
  Windows 端有 `presence-client config-gui`）；实机验收待做（见 PROGRESS §5 第 1 条）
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
4. `clients/linux/` 是另一条开发线，任何情况下不覆盖。

---

## 10. 界面三项设置 + 客户端接入统一化（2026-12-12，第五轮）

### 界面在线编辑 / 刷新速度 / 数据去抖

- 服务端新增设置组 `public_page`（`poll_seconds` 3–300、`debounce_enabled`、`debounce_seconds` 0–120、
  `debounce_threshold_percent` 0–50），越界 422；公开载荷新增 `page` 块，**隐私模式下同样下发**
  （否则页面无法轮询发现"已退出隐私模式"）。
- 管理台新增「界面」页：`profile` / `theme` / `public_options` / `public_page` 四组在线编辑，
  右侧配色与文案预览；提交按服务端的"整组替换"语义带上全字段，数值越界自动夹紧、非数字不提交。
- 公开页：轮询间隔改为读 `page.poll_seconds`（前端再夹 3–300 秒）；新增 `lib/debounce.ts`
  做展示去抖——阈值内的小抖动直接忽略，超过阈值也要稳定够 `debounce_seconds` 才上屏，
  非数值字段要求连续两次一致，字段消失立即跟随。

### 客户端接入统一化与 Android 预留（子代理产出，本轮补齐）

- `docs/clients/README.md`：**所有设备接入口的唯一权威契约**（鉴权头、`seq` 幂等、四端点、
  字段 registry、`null` 语义、错误码与退避）。
- `docs/clients/android.md` + `clients/android/README.md`：Android 接入预留（平台/类型取值、
  必报与可选字段子集、离线队列要求、隐私红线、验收清单），不建工程。
- `docs/api/README.md`：API 文档入口与实现状态矩阵；`docs/00` 索引补齐新目录。
- `backend/tests/test_client_contract.py`：三端（Windows/Linux/Android）典型载荷契约测试——
  同一套头与 `seq`、所有上报键都在 registry 中、`null` 落成 `unavailable`、缺任一头 401。

**回归**：backend **183 passed** · frontend **73 passed**（tsc + build 通过）· core **110 passed** ·
linux **156 passed**；四套 ruff 全绿。

---

## 11. 接入内网部署实例（2026-12-12，第六轮）

- 目标实例：`http://10.2.3.27:8081`（openresty + 本仓库 HEAD 构建，`main-BkFU0KXJ.js` 与本地
  构建产物一致；`page` 块存在）。探测结论：`/healthz` ok、公开接口 200、上报端点返回
  JSON `401 invalid_token`（反代与协议链路正常）。
- **拦路石**：客户端只允许 `127.0.0.1/localhost` 用 http → 新增 `server.allow_private_http`
  （默认 false，仅放行 RFC1918 / 100.64/10 / IPv6 ULA / `.local` 等内网后缀；公网仍拒绝），
  CLI 对应 `presence-client init --allow-private-http`。core +15 / linux +2 测试。
- **接入结果**：`dev_9bdaeb7e`（thinkpad T440p）上报成功，远端公开页五项字段可见
  （`battery_percent` / `charging` / `online` / `power_mode` / `uptime_seconds`），
  `last_seen` 秒级新鲜，客户端已常驻（独立 `PRESENCE_HOME=~/.config/presence-remote`）。
- **顺带修复多实例隐患**：`init` 原先把队列路径写死为 `~/.local/state/presence/queue.db`，
  同机两个实例会共用队列（条目可能被另一个实例发出、挂到错误设备上）。现在设置
  `PRESENCE_HOME` 时队列落在该目录内（`$PRESENCE_HOME/queue.db`），默认行为不变。

**回归**：core **125 passed** · linux **158 passed** · backend 188 · frontend 73；ruff/tsc 全绿。

---

## 12. Linux 端补活动信号（2026-12-12，第七轮）

**问题**：只上报四项状态的设备，服务端 `device_state()` 找不到任何 `core_keys`
（`screen_locked` / `screen_on` / `last_user_input_at` / `keyboard_last_1m` / `foreground`），
状态恒为 `unknown`——远端接入后公开页一直显示「无法判断」。

**改动**：
- 新增 `linux/presence_linux/collectors/activity.py`（`last_user_input_at`，module `last_input`）：
  Wayland 走 `gdbus call` 调 `org.gnome.Mutter.IdleMonitor.GetIdletime`，X11 走
  `XScreenSaverQueryInfo`（python-xlib 懒加载）；两条通道都注入可测，拿不到就 `unavailable`；
  输出 `now - idle` 并 clamp 到 `[0, now]`。
- `runtime.build_client` 现在把**同一个时钟**传给采集器：否则活动时间戳会被
  `collect_fields` 的 `min(payload, observed_at)` 夹到节拍时间，出现"最近输入=现在"的假象。
- `config.example.yaml` / `init` 生成的配置默认开启 `last_input`。
- 测试：linux +28（`test_activity.py` 27 例 + runtime 装配用例），共 **188 passed**。

**实机验证**：
- 本机：`last_user_input_at` 距现在 0 秒（Wayland 通道）；
- 远端 `10.2.3.27:8081` 与本机 dev 实例：状态均从「无法判断」变为
  **「正在使用」/ `likely_active`**；`last_user_input_at` 属 `private`，不在公开页展示。
---

## 13. Android 客户端实现（2026-12-13，第八轮）

**目标**：把 `clients/android/` 从「只有约定文档」变成可编译、可联调、可验收的手机端上报器，
界面按 Native 设计语言（暖白画布 + 冷雾与暖光、浮动玻璃面板、系统字体、单枚琥珀色调、浮动胶囊标签栏）。

**实现范围**：
- **协议**：四个上报端点 + `server-time`；`Authorization` / `X-Timestamp` / `X-Nonce` 头；
  16 KB 本地预检；单调 `seq` 落 SQLite；`409` 幂等成功、`401` 停报并要求重新配对、
  `422` 丢弃该条、`429`/5xx/网络错误保留队列。
- **采集**：电量、充电、网络类型、`screen_on`（系统公开 API）；可选 `foreground`
  （只发 `category` + `app_map.json` 映射名，**包名不出设备**）与 `last_user_input_at`
  （UsageStats，需用户手动授权）。
- **调度**：JobScheduler 周期任务（15 分钟，`setPersisted`）+ 亮屏/灭屏/电源事件即时补报
  + 网络恢复补传（15 秒节流）+ 开机重排；不申请精确闹钟、不开前台服务。
- **存储**：`Prefs`（键名与 `docs/06` §9 对齐）、AES/GCM + Android Keystore 的令牌 blob、
  SQLite 三张表（队列 / 上报记录 / 亮屏事件，后者用于「最近活动」时间带）。
- **界面**：概览（公开状态、设备列表与详情面板）、本机（电量、时间带、队列与记录）、
  设置（连接 / 采集开关 / 隐私 / 关于），配对页；深色外观齐全。
- **联调脚本**：`clients/android/tools/` 下 `dev_env.py`（建设备签 Token）、
  `simulate_desktop.py`（模拟电脑端）、`inspect_shot.py`（截图转调色板统计 + 亮度图）。

**验证**（模拟器 API 37，`adb reverse tcp:8765`）：
- 装机 → 配对 → 上报：公开接口出现 `display_name=手机`、`kind=phone`、`state=active`，
  字段与系统设置一致（改电量 68% / 拔充电后同步变化）。
- **断网补传**：停掉服务端后队列 0→4，重启服务端后 4→0；服务端 ingest 表 749 条、
  `(device_id, seq)` **0 条重复**。
- **暂停上报**：公开页立刻显示 `online=false state=offline`，恢复后回到 `active`。
- **不加权限也能用**：未授权 UsageStats 时 `foreground` 不发送，其余字段照常。
- **质量**：`:app:assembleDebug` / `:app:testDebugUnitTest` / `:app:lintDebug` 全绿
  （lint 14 个 error 级问题已清零，剩余为依赖版本提示与 i18n 提示）。

**顺带修掉的两个环境坑**（根因都用最小实验确认，不是猜的）：

- **中文路径 → 单元测试全类 `ClassNotFoundException`**。机制：Gradle 把超长命令行写成
  `@argfile` 交给 java 启动器展开，**启动器按系统 ANSI 代码页解码**（本机 `chcp`=936 → GBK），
  而 Gradle 用 daemon 默认字符集写它（JDK 18+ = UTF-8）。用同一个 `Probe` 类实测：
  argfile 写 UTF-8 + 中文 classpath → `ClassNotFoundException`；写 GBK → `PROBE_OK`；
  写 UTF-8 + 全 ASCII classpath → 正常。修复：`org.gradle.jvmargs` 固定
  `-Dfile.encoding=GBK`（daemon 字符集必须等于系统 ANSI 码页），同时 `compileOptions.encoding
  = "UTF-8"` 显式钉住源码编码；并在 `app/build.gradle.kts` 加配置期自检 —— 路径含非 ASCII
  且 daemon 字符集 ≠ `sun.jnu.encoding` 时直接打印修复指令（已验证：故意用 UTF-8 daemon
  跑，会先出现该提示再复现失败）。
- **模拟器 `10.0.2.2` 不通**。本机模拟器默认网络是 `MOBILE[NR] … PARTIAL_CONNECTIVITY`：
  系统不给 `NET_CAPABILITY_INTERNET`，但 `adb reverse` 目标完全可达。原闸门看 INTERNET 能力，
  把能发出去的数据压死在队列里，界面还只写「网络不可用」。修复：闸门改为只看
  `hasAnyNetwork`（有活动网络且能取到能力），失败原因分三档
  `服务器错误 n` / `设备无网络` / `服务器不可达`、`网络未验证，服务器不可达`，
  抽成纯函数 `Reporter.failureReason` 并加单测（`ReporterFailureReasonTest`）。
  实测：飞行模式 → 队列 0→4、「设备无网络，已排队」；恢复 → 4→0，服务端 921 条 ingest、
  重复 seq 0 组。

**已解决（2026-12-18，见 §21）**：离线阈值缺口按 `kind=phone` 独立处理 ——
`thresholds.phone_offline_after_seconds` 默认 1800 秒（15 分钟周期 ×2），桌面仍用
`offline_after_seconds`（180 秒）；`engine.is_offline` 按 `device.kind` 选阈值，Android 客户端零改动。
---

## 14. Android 底部标签栏改为玻璃透镜（2026-12-13，第九轮）

**需求**：把底部切换控件从「灰色药丸」改成有玻璃折射感的选中态。

**做法**（`ui/RefractionPillDrawable.java`，替换原来 `GlassDrawable` 的 `well` 药丸）：
Android 没有 `backdrop-filter`，拿不到后方模糊，所以折射按**光学结构**画，五层叠加：
镜体竖向渐变（顶端受光 → 底端收暗，区间参照原药丸 236~253）→ 右下暖色焦散（glow，R-B 控制在 3~12）
→ 左上反射像（纯白核 + 柔晕）→ 上缘折射亮线 → 底缘聚光亮边；切换标签时高光横穿 320ms，与胶囊滑动同步。
深色外观强度减半，底缘改用画框色收边。

**踩过的坑（都在代码注释里留了原因）**：
- 镜体不能往白里推：栏体已是 72% 白（约 252），再白就整块糊成 255 的白片，只剩一条边；
- 对角渐变让大部分面积落在同一档，透镜反而变平 —— 竖向渐变才有厚度；
- 底部内影用渐变矩形会盖住图标与文字行，改成只作用在边缘的 1.5dp 描边；
- 深色下"压暗"看不出来，底缘必须靠白色收边才读得出厚度。

**验证**（不靠肉眼）：新增 `tools/check_lens.py`，把「像不像玻璃」拆成四个可测信号 ——
上→下落差、左上反射像峰值、右下暖度 R-B、底缘聚光相对最暗行的提亮，并给出阈值与结论。
浅色三个标签 + 深色选中项**全部四项通过**（落差 +13.5~14.5，月牙 255，暖度 +10.3~11.4，底缘 +12~19）。
回归：`assembleDebug` / `testDebugUnitTest`（14 passed）/ `lintDebug`（0 error，13 warning）全绿。

**工具本身的坑**：标签栏是浮在内容之上的半透明胶囊，用"亮度找栏体"在内容滚到导航栏后面、
或选中项文字正好压在探测列上时会误判（一度把 363px 的面板当成 163px 的栏）；现在支持
`--bar=x0,y0,x1,y1` 显式给几何，判据也改成透镜自身的落差，不再依赖"栏体参照亮度"。
---

## 15. 主题切换 · 电量统计 · 通信状态（2026-12-13，第十轮）

**主题切换**（`ui/ThemeSpec.java` + 重构后的 `ui/Palette.java`）：三套配色，各带浅/深两套令牌 ——
琥珀（默认，读 `values`/`values-night`）、暗黑（近黑画布 + 琥珀，`forceDark` 始终深色）、
蓝粉白（冷白画布，蓝 tint + 粉 glow）。换主题是整组令牌一起换，界面代码零改动；设置页「外观 → 配色」
选完 `recreate()`，所有屏自然重取色。

**电量统计**（`data/Store` v2 + `ui/BatteryChartView.java`）：每次上报采一条（节流 60 秒，7 天保留），
本机页画 24 小时曲线（走过段实色 tint、充电区间底部 glow 色带、末端白环 now marker），
下方三格印章：最高 / 最低 / 充电时长。DB 用 `onUpgrade` 增量建表，不重建、不丢队列。

**通信状态**（`net/ServerProbe.java`）：概览页新增「通信状态 / 待发队列」两行。探测只打
`/healthz`（公开、无鉴权、不消耗 nonce、不被限流），显示可达性与往返毫秒；
通了用 tint 着色，不通保持灰——本屏只有这一处允许用琥珀。

**踩到的坑（值得记）**：`ThemeSpec` 里的颜色写成 `0x0B0B0D`，**漏了 alpha 通道**，等于全透明——
结果画布画了个空、露出窗口底色，面板却是实色，屏幕看起来像「半套主题」。用「把 drawColor 临时改成
洋红」的探针才定位到：洋红出现了、但暗色没出现 ⇒ 不是绘制顺序问题，是颜色本身透明。教训是
颜色字面量统一写 8 位 ARGB，并用脚本把 6 位的补齐。

**验证**：三套主题的取样色都对（琥珀顶 220,229,235 / 画布 246,246,244；蓝粉白顶 228,238,251 /
画布 247,250,255；暗黑顶 20,26,32 / 画布 11,11,13）；电量曲线在 68% 处画出平线；概览显示
「通信状态 正常 · 9~25 ms」「待发队列 0 条」。`check_lens.py` 在蓝粉白下也通过（焦散判据从
只认 R-B 改成 max(R-B,R-G)，否则粉色焦散会被误判为「没有焦散」）。
质量门：`assembleDebug` / `testDebugUnitTest`（14 passed）/ `lintDebug`（0 error，14 warning）全绿。
---

## 16. 网络变化提醒 · 信号与本机网络面板（2026-12-13，第十一轮）

**网络变化识别 + 通知**（`sync/NetworkWatch.java`、`notify/NetworkNotifier.java`）：
监听默认网络回调，认出 Wi-Fi / 移动数据 / 有线 / 断网与切换，落本地事件后按需弹通知。
通知里的 IP **打码**（`127.0.0.*`）——通知栏在锁屏上也能看到，完整 IP 没必要露在那里；
本机页里显示完整值。同一内容 60 秒内不重复弹，否则系统网络抖动会连续回调刷屏。

**出口 IP 探测**（`net/ExitIpProbe.java`）：优先问自家服务端 `GET /api/v1/public/whoami`
（服务端只回请求者自己的 IP，不落库、不做归属解析），因此出口 IP 不会透露给任何第三方。
探测方式三档：关闭 / 仅网络变化时 / 定时（5·15·30·60 分钟）；定时探测复用上报的周期唤醒，
不额外起闹钟。

**信号采集**（`collect/NetworkMonitor.java`）：Wi-Fi 走 `NetworkCapabilities.getSignalStrength()`
（0~4 级，只需 `ACCESS_NETWORK_STATE`）；蜂窝走 `TelephonyManager.getSignalStrength()`，
实测拿到「很强 · -54 dBm」——**没有申请定位权限**。基站标识（CellIdentity）等价于粗定位，
属于红线，一行都没碰，所以也拿不到 CID/TAC 这类"原始基带数据"；界面上如实区分为
「系统限制读取」而不是编一个值。

**本机页网络面板**：当前网络 + 信号等级与 dBm + 出口 IP（点一下立即探测）+ 最近变化记录 +
「清除网络数据」（只清 `net_events`/`rssi_samples` 两张表，不动上报队列与电量历史）。

**权限的唯一新增**：`POST_NOTIFICATIONS`。白名单之外的一项，理由写在 manifest 注释里 ——
它只影响"能否弹通知"，与采集无关；拒绝授权时功能静默降级，不报错、不引导。

**本地存储**：DB v3 增量建表（`net_events`、`rssi_samples`），网络事件留 7 天、信号留 3 天，
60 秒节流；这些数据**从不上传**，上报体里没有任何网络/信号字段。

**验证**：飞行模式开关一次 → 通知「已切换到移动数据 · 出口 127.0.0.*」；
网络面板显示「移动数据 / 弱 · -92 dBm / 127.0.0.1 / 本地 6 条」。
新增 7 条单测（IP 打码、IP 形状校验、等级与传输类型文案），单测共 **21 passed**；
`lintDebug` 0 error / 15 warning。
---

## 17. 内嵌 tailnet 正式接入 App（2026-12-13，第十二轮）

**做了什么**：把子代理产出的 `tailnet/dist/tailnet.aar`（gomobile 编的 tsnet）作为
`:tailnet` 模块接进 `:app`，并在设置页加「内嵌 Tailnet」区：启用开关、预授权 key（Keystore 加密，
只显示「已安全保存」）、连接状态。**默认关闭**。

**三条实测证据**（都在模拟器 API 37 上）：
- 关闭时：`/proc/.../maps` 里没有 `libgojni.so`，冷启动无额外开销；
- 打开时：`nativeloader: Load .../lib/x86_64/libgojni.so ... ok`，随后
  `TailnetBridge: tsnet start 用时 294ms`、`state=started authURL=无`；
- 状态目录 `files/tsnet/` 里出现 `tailscaled.state`（119B）与日志 —— nodekey 会复用，不必重登。

**数据面接法**：启用后 `ApiClient` 的每个请求都走 `TailnetBridge.proxy()` 给的
**回环 HTTP 代理**（`Proxy.Type.HTTP`），域名在 Go 侧解析，MagicDNS 才有效；
不用 SOCKS —— Java 会在本地解析域名。未启用时 `proxy()` 返回 null，走原直连，行为零变化。

**代价**：APK 从 ~13MB 涨到 **52.97MB**（含 arm64-v8a + x86_64 两个 ABI 的
`libgojni.so`，18.73MB / 20.32MB 未压缩）。发布版应做 ABI split（arm64-only），
能砍掉约一半；debug 留在双 ABI 是为了模拟器能直接跑。

**踩的坑**：`Ui.switchRow` 的第 7 个参数是 `enabled`，我给 tailnet 开关传了 `false`，
开关渲染成禁用态、点击无反应 —— 排查了半天才发现不是回调没接上。顺带补了两处：
保存 key 后标签不刷新（row 没留引用）、留空保存无法清除已存 key。

**状态如实呈现**：`state=started` 但没登录时显示「已启动 · 未登录」，不写成「已连接」；
没有 authKey 时不会假装连上。质量门：21 单测 / 0 lint error。
---

## 18. 体验修正批 + 内嵌浏览器立项（2026-12-13，第十三轮）

**出口 IP 改走公共回声**（`net/ExitIpProbe`）：先请求 `api.ipify.org` → `icanhazip.com` →
`ifconfig.me/ip`，一次只打一个，拿到就停；都失败才回退自家服务端 `/whoami`。
原因：App 连自家服务器可能经过回环隧道或 tailnet，服务端看到的不是真实公网出口。
实测拿到 **183.52.97.130**（此前一直是 127.0.0.1）。

**通知不再给 IP 打码**（`sync/NetworkWatch`）：按产品要求直接显示完整地址。
相应删掉了 `maskIp` 与它的三条单测。

**背景可换**（`ui/Backdrop`）：三种来源 —— 默认氛围 / 四种纯色（页岩灰·雾蓝·暖沙·墨黑）/
相册选图（缩到 1600px 存 filesDir）。程序接口：`Backdrop.setKind/setSolid/setPhoto/reset`，
设置页「外观 → 背景」是它的 UI。**关键一条**：深色背景会自动切深色令牌
（墨黑纯色、或平均亮度 < 0.42 的照片），否则深字压深底整屏读不出来 —— 这是实测撞到的。

**电量采样与上报解耦**（`sync/BatterySampler`）：AlarmManager `setInexactRepeating`
每 10 分钟采一条，不看上报状态、不联网。实测 `dumpsys alarm` 里
`repeatInterval=600000`、下次触发 +9m58s。

**修掉的三个 bug**：
- 右上角刷新按钮：原来只 `startPolling()` + 刷了**本机**页（索引写成了 1）。现在立即拉一次公开状态、
  刷新三屏、并把「通信状态」先置「刷新中…」再写结果；
- 内嵌 tailnet 开关：没填 key 时点开 → 弹 sheet → 直接退出，开关会停在「已启用」而实际什么都没起。
  现在先把开关拨回关闭再弹 sheet；
- `立即探测` 在「仅变化时」模式下被自己的模式门控挡住，点了没反应。加 `force` 参数绕开。

**WiFi RSSI 的决定性结论**：Android 16 上无定位权限时
`WifiManager.getConnectionInfo().getRssi()` 抛 `SecurityException`（模拟器 API 37 实测日志）。
所以：**蜂窝**拿得到 dBm（TelephonyManager，实测 -78 dBm），**WiFi 只拿得到 0~4 等级**
（NetworkCapabilities），dBm 显示为不可用。不申请定位权限去换 —— 那会同时拿到基站/WiFi 扫描，
等于允许反推位置，撞项目红线。

**另**：内嵌浏览器（WebView 走 ts 出口）已交给子代理 `webview-spike` 验证，见它的 SPIKE 报告。
---

## 19. 内嵌浏览器接进主 App（2026-12-13，第十四轮）

**子代理结论（`clients/android/webview-spike/SPIKE.md`）推翻了我原来的假设**：
`androidx.webkit` 的 `ProxyController` **在普通 App（非 device owner、user build）上就能用**，
不需要任何权限。它由 Chromium 原生转发（CONNECT），http/https/WebSocket/所有方法全保，
App 侧约 30 行、Go 侧零改动。相比之下：
- `shouldInterceptRequest` 只能做只读 GET —— **POST body 拿不到**（`WebResourceRequest` 没有 body API）、
  **3xx 表达不了**（`IllegalArgumentException: statusCode can't be in the [300,399] range`）、
  **WebSocket 拦不到**（`ws://` 不触发该回调）；
- 本地反向代理能覆盖明文 http 全部语义，但 https 需要终止 TLS + 自签信任，只留作兜底。

**接入结果**（`net/WebViewGateway` + `WebActivity` + 设置页「内嵌浏览」）：
- `ProxyController` 设置成功，状态行显示「出口已走内嵌 tailnet · 支持代理覆盖」；
- 加载 `http://example.com/` 拿到页面正文 **`Service Unavailable: tailnet node not ready`**
  —— 这是 Go 代理回的 503，不是 DNS/网络错误，**证明请求确实进了 tsnet**（未登录时的预期行为）；
- 进程级开关在 `onDestroy` 清理，避免污染 App 内其它 WebView。

**踩到的两个真问题**：
- `androidx.webkit` 的 lint 要求「调用 `getInstance()` 之前紧邻地检查 `PROXY_OVERRIDE`」，否则报错；
- `onBackPressed()` 在预测式返回手势下**根本不会被调用**（lint `GestureBackNavigation`），
  已迁移到 `OnBackPressedDispatcher`，否则网页内返回会直接退到桌面。

**新增依赖**：`androidx.webkit:webkit:1.14.0`（约 +0.06MB，APK 52.42MB）。**没有新增任何权限**。


## 20. 仓库修复：`.gitignore` 的 `data/` 误伤 Android `data` 包（2026-12-18）

**发现**：对比本地与 `origin/main`（`312126e`）时发现仓库的 Android 源码**缺 3 个文件**：
`clients/android/app/src/main/java/com/ciallo/status_online/data/{Prefs,Store,TokenCipher}.java`。
仓库里有 17 处 `import com.ciallo.status_online.data.*`（含测试 `PrefsNormalizeTest`），
缺了它们 **Android 工程编译不过**。

**根因**：2026-12-12 为阻止冒烟临时库入库，在根 `.gitignore` 加了 `data/`（**无前导斜杠**）。
gitignore 的 `data/` 会匹配**任意深度**名为 `data` 的目录，于是 Android 的 Java 包目录
`.../status_online/data/` 在 `git add clients/android` 时被静默忽略（`git check-ignore -v` 实锤：
`.gitignore:33:data/	.../data/Prefs.java`）。

**修复**：
- `.gitignore` 的 4 条 `data/*` 规则全部加上前导斜杠（`/data/`、`/data/*.db`、
  `/data/*.db-*`、`/data/preview/`），并写明原因；
- 补回 3 个源文件（从本地工作副本原样复制）；
- 同步本地缺的 `clients/android/webview-spike/.gitignore`。

**验证**（仓库副本 `presence-push`）：
- `git check-ignore`：根 `data/x.db` 仍被忽略；Android 的 `data/Prefs.java` 不再被忽略；
- `gradlew.bat :app:compileDebugJavaWithJavac --offline` → 通过；`testDebugUnitTest` → 5 个类
  **18 个用例全过**（验证时把被 gitignore 的 `tailnet/dist/tailnet.aar` 从本地临时复制过来；
  AAR 按设计由 `gomobile bind` 生成，不入库）；
- 仓库里其余检查：本地独有 7 个文件全部是正确忽略的（`local.properties`、含 Token 的
  `tools/.dev-env.json` / `.real-phone.json`、3 个运行日志等），0 个漏网。


## 21. 手机离线阈值按 `kind=phone` 独立（2026-12-18）

**背景**：`docs/clients/android.md` §A2 的缺口 —— 服务端 `offline_after_seconds=180` 对所有设备生效，
而 Android 客户端受 JobScheduler 限制最快 15 分钟一次心跳，两次唤醒之间公开页会把手机判成「离线」。

**决定**（桌面语义不变）：按 `kind=phone` 用独立阈值。
- 新阈值键 `thresholds.phone_offline_after_seconds`，默认 **1800 秒**（= 15 分钟心跳周期 ×2，容忍一次调度延迟）；
- `backend/app/analysis/engine.py::is_offline`：`device.kind == "phone"` 取该键，其它设备取 `offline_after_seconds`；
  旧调用方缺该键时回退 `DEFAULT_THRESHOLDS`（1800），不会退化成桌面 180 秒；
- `backend/app/db/seed.py` 的 `thresholds` 默认组加同键（`GET /admin/settings` 直接可见）。
  阈值组当前仍只读展示（管理台 `SettingsView` 用 `<pre>` 显示 + 「暂未开放编辑」），改值走 API/代码。

**测试**（backend 219 → **225 passed**，新增 6 例 + 1 条既有断言补充）：
- `test_analysis_engine.py` +5：手机 181 秒不判离线（桌面同刻已离线）、1800 边界仍在线、1801 判离线、
  阈值可被覆盖、缺键回退 1800；
- `test_public_api.py` +1：手机 `last_seen` 600 秒 → 公开卡片 `online=true` 且 `state != offline`；
  1801 秒 → `online=false`、`state=offline`、`state_label=离线`；
- `test_admin.py`：默认值断言补 `phone_offline_after_seconds == 1800`。

**文档**：`docs/07` 阈值样例、`docs/04` 离线说明、`docs/13` thresholds 样例、`docs/clients/android.md`
（头部提示 / §4.1 / §A2 / 变更记录）、`clients/android/README.md` 已知问题 1 全部改为「已解决」。

**未做**：没有给管理台加阈值编辑 UI；Android 客户端零改动。
