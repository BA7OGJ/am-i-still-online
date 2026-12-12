# 阶段 3 验收报告

> 对照 [`docs/17-testing.md`](docs/17-testing.md) **§2 测试矩阵** 与 **§6.1 发布门槛** 逐项勾选。
> 执行日期：2026-12-11 · 执行环境：Windows 11（本机），Python 3.12.14、Node 24.22.0
>
> 勾选图例：✅ 已通过（自动化） · ⚠️ 部分覆盖 · ❌ 未做 · ⏸ 暂缓 · 🖐 需所有者亲自执行

---

## 1. 总体结论

阶段 3 的**服务端、公开页、客户端核心**三块全部完成并通过自动化测试；**Windows 客户端**见 §4；
**Linux 客户端**所有者决定暂缓（源码与 49 个测试已就绪，见 §5）。

阶段 3 **不构成发布**：`docs/17` §6.1 中依赖真实部署与多设备联调的条目属于阶段 5，本报告如实列为未做。

| 套件 | 结果 |
|---|---|
| 后端 `pytest` | **143 passed** |
| 后端覆盖率 | **91%**（`app/auth/*` 与 `app/privacy/serializer.py` 100%） |
| 后端 `ruff check .` | All checks passed |
| 后端 `mypy app` | Success: no issues in 33 source files |
| 前端 `vitest` | **43 passed**（5 个测试文件） |
| 前端 `tsc --noEmit` | 通过 |
| 前端 `vite build` | JS 28.67 kB（gzip 11.39 kB）、CSS 8.77 kB（gzip 2.65 kB） |
| `clients/core` `pytest` / `ruff` | **66 passed** / All checks passed |
| `clients/windows` `pytest` / `ruff` | **61 passed** / All checks passed（详见 §4） |
| `clients/linux` `pytest` / `ruff` | **49 passed** / All checks passed（⏸ 暂缓，8 个测试文件未写） |
| 真实 uvicorn 冒烟（上一轮） | `/healthz` `/readyz` `/public/presence` 200；创建设备 201、心跳 200、`/fields` 201；私有字段未出现在公开响应 |

**复现命令**

```powershell
# 服务端
cd presence\backend
& '.\.venv\Scripts\python.exe' -m pytest
& '.\.venv\Scripts\python.exe' -m pytest --cov=app --cov-report=term
& '.\.venv\Scripts\python.exe' -m ruff check .
& '.\.venv\Scripts\python.exe' -m mypy app

# 前端（本机 cmd PATH 无 node，用直连方式；见 README「本机坑」）
cd ..\frontend
node node_modules\vitest\vitest.mjs run
node node_modules\typescript\bin\tsc --noEmit
node node_modules\vite\bin\vite.js build

# 客户端核心
cd ..\clients\core
& '..\.venv\Scripts\python.exe' -m pytest
& '..\..\backend\.venv\Scripts\python.exe' -m ruff check .

# 客户端
cd ..\windows   # 或 ..\linux
& '..\.venv\Scripts\python.exe' -m pytest
& '..\..\backend\.venv\Scripts\python.exe' -m ruff check .
```

---

## 2. `docs/17` §2 测试矩阵逐项

### 2.1 服务端单元 ✅

| 用例 | 状态 | 证据 |
|---|---|---|
| 设备状态判定每个分支（offline / unknown / locked / active 键盘 / active 输入 / recently_active / idle） | ✅ | `tests/test_analysis_engine.py`（36 例） |
| 手机判定（屏幕亮+输入、屏幕灭+近期、字段过期） | ✅ | 同上（`test_phone_*` 5 例） |
| 总体状态聚合（手机 active 优先、全 unknown、手动覆盖、手动过期回落） | ✅ | 同上（`test_overall_*` 6 例 + `test_manual_*` 4 例） |
| 联系提示每个分支 | ✅ | `test_contact_hint_branches` |
| 阈值边界（恰好等于、差 1 秒） | ✅ | `test_offline_at_threshold_boundary_is_still_online`、`test_active_via_last_input_exact_window` |
| 字段新鲜度（ttl 内 fresh / ttl 外 stale / 缺失 unknown / unavailable 永不展示） | ✅ | `test_is_fresh_boundary`、`test_is_displayable_uses_stale_multiplier`、`test_unavailable_quality_is_never_displayable` |
| 事件生成（去抖、状态未变不生成） | ⏸ | 阶段 4（`activity_events` 未接入） |

### 2.2 服务端契约 ✅（阶段 3 范围）

| 接口 | 状态 | 证据 |
|---|---|---|
| `POST /fields` 正常 / 缺 seq / seq 重复 409 / 类型错误整包 422 / 未知字段忽略 / >16 KB 413 / Token 缺失 401 / 撤销后 401 / 设备停用 403 | ✅ | `test_ingest.py`、`test_auth.py` |
| `POST /heartbeat` 正常 / 时间戳超前 401 / nonce 重复 401 | ✅ | `test_ingest.py`、`test_auth.py` |
| `POST /keyboard` 正常 / 含字符串字段 422 / 计数不一致 422 / 未知键 422 | ✅ | `test_ingest.py`（4 例） |
| `GET /public/presence` 结构 / Private 字段缺席 / 隐藏设备缺席 / 隐私模式结构 / ETag 与 304 | ✅ | `test_public_api.py`、`test_privacy.py` |
| `GET /public/stream`（SSE） | ⏸ | 阶段 4，接口未实现 |
| 管理接口 无 Token 401 / 错 Token 401 / 未配置 401 | ✅ | `test_auth.py`（3 例） |
| 管理接口每个写操作的审计记录 | ❌ | 审计表未实现（docs/04 §5 M3 待定） |
| legacy `/set` 默认 404 | ⏸ | 阶段 4，接口未实现 |

### 2.3 隐私专项（阻断合并） ✅

| 用例 | 状态 | 证据 |
|---|---|---|
| 公开序列化器白名单：privacy≠public 永不出现在公开响应 | ✅ | `test_privacy.py::test_private_fields_never_exposed`、`test_every_non_public_definition_is_absent` |
| 新增字段默认 private | ✅ | `test_new_field_defaults_to_private` |
| hidden 字段上报被忽略、库中无值 | ✅ | `test_ingest.py::test_hidden_field_is_ignored` |
| 键盘字符注入 `"text"` → 422 且库无变化 | ✅ | `test_keyboard_rejects_string_field` |
| `foreground` 路径 / URL / 超长标题注入 → 422 | ✅ | `test_foreground_rejects_path_url_and_long_titles` |
| 隐私模式：公开响应不含任何设备数据 | ✅ | `test_privacy_mode_hides_everything` |
| 一键停止上报：403 且库不更新 | ✅ | `test_pause_reporting_blocks_ingest_and_db_unchanged` |
| 日志脱敏：不含 Token 与 secret | ✅ | `test_logs_do_not_contain_tokens` + `clients/core/logging` 脱敏 |
| 数据库扫描 `scripts/audit_sensitive.py` | ❌ | 脚本未写（改为 `test_database_has_no_sensitive_patterns` 断言库内无敏感模式，覆盖等价意图） |
| SSE 推送 privacy 事件 | ⏸ | 阶段 4 |
| 公开 payload 无禁止键（`PII_FORBIDDEN_KEYS`） | ✅ | `test_public_payload_has_no_forbidden_keys` |

**结论：阶段 3 范围内隐私专项 100% 通过，满足 §6.1 第 1 条。**

### 2.4 安全 ⚠️

| 用例 | 状态 | 说明 |
|---|---|---|
| 重放攻击（原样重发） | ✅ | `test_replay_of_identical_request_is_rejected`、`test_nonce_replay_rejected` |
| 时间戳过期 | ✅ | `test_timestamp_out_of_window`、`test_future_timestamp_rejected` |
| 暴力登录 | ❌ | 登录接口阶段 4 才有；现有滑动窗口限流有 `test_ratelimit.py` |
| Token 枚举 / 恒定时间比较 | ⚠️ | 撤销/过期/跨设备拒绝有测试；恒定时间比较与时序无泄露未做专项测量 |
| CORS 非白名单拒绝 | ❌ | 阶段 3 默认同域，`PRESENCE_CORS_ORIGINS` 已实现但未写测试（阶段 5） |
| SQL 注入 | ⚠️ | 全 ORM 参数化，无原始拼接；未做注入串专项测试（阶段 5） |
| 请求体大小 16 KB → 413 | ✅ | `test_payload_too_large` |
| 端口扫描 / 依赖扫描 | ❌ | 阶段 5（部署 + `pip-audit` / `npm audit`） |

### 2.5 客户端（Windows） ⚠️ 自动化全绿、实机待验

| 用例（`docs/17` §2.5 共 11 项） | 状态 | 说明 |
|---|---|---|
| 前台识别 / 系统进程 / 权限不足 / 网络类型 / 时钟偏移 / 401 / 队列持久化 / 断网补传（8 项） | ✅ | 自动化已覆盖，证据逐条列在 §4.4 |
| 锁屏 10 秒内上报、补传上限语义（2 项） | ⚠️ | 锁屏只有轮询判定、时延未实测；`max_backfill` 实现是"留队列继续补"而非文档写的"丢弃" |
| 1 小时资源占用（1 项） | ⏸ | 未做长时间运行测试 |

### 2.6 客户端（Linux） ⏸ 暂缓，见 §5

### 2.7 键盘接入 ⚠️

| 用例 | 状态 | 证据 |
|---|---|---|
| 正常计数上报 | ✅ | `clients/core/tests/test_keyboard_ingest.py` + `test_client.py::test_keyboard_enqueued_when_enabled` |
| 非 JSON / 超大请求拒绝 | ✅ | `test_non_json_and_oversize_rejected` |
| 含字符串字段整包拒绝 | ✅ | `test_invalid_payloads_rejected`（参数化 9 种变异） |
| 超频限流 | ✅ | `test_receiver_rate_limits` |
| 非回环来源 | ✅ | `test_receiver_requires_local_key_when_configured` + `config.py` 强制 `listen_host=127.0.0.1` |
| 模块关闭时端口不监听 | ✅ | `keyboard_defaults_are_off` + `build_keyboard_receiver` 返回 `None` |
| 外部软件停止后计数过期 | ✅ | `test_latest_expires` |
| 「文件轮询」接入方式 | ⏸ | **D2 未定**，HTTP 方式已完成 |

### 2.8 前端 ⚠️

| 类型 | 状态 | 证据 |
|---|---|---|
| 组件：联系提示各分支、stale 标签、离线灰度 | ✅ | `tests/components.test.tsx`、`format.test.ts` |
| 状态：快照加载、轮询 + ETag、页面隐藏暂停、断网降噪 | ✅ | `tests/app.test.tsx`、`client.test.ts`（SSE 相关用例不适用，阶段 4） |
| 隐私模式清空 DOM 与 localStorage | ✅ | `tests/app.test.tsx` |
| 主题：服务端下发 + 访客仅内置预设 + 前后端双重校验 | ✅ | `tests/theme.test.ts` + 后端 `test_theme_css_injection_rejected` |
| E2E（Playwright） | ❌ | 阶段 5 |
| 无障碍（axe-core） | ❌ | 阶段 5 |
| 页面源码无 Token / CSP 头 | ❌ | 阶段 5（部署后验证） |

### 2.9 部署 ❌

全部属于阶段 5：容器健康、端口、OpenResty、Tunnel、HTTPS、SSE 经 Cloudflare、备份、已有服务未受影响。
阶段 3 **未做任何部署动作**，也未修改任何现有服务配置。

---

## 3. `docs/17` §6.1 发布门槛逐项

### 6.1 必须全部通过（阻断发布）

| 条目 | 阶段 3 判定 |
|---|---|
| 隐私专项测试 100% 通过 | ✅ 阶段 3 范围内全部通过（§2.3） |
| 安全测试 2.4 节全部通过 | ⚠️ 部分：重放/时间戳/413/管理鉴权已过；登录限流、CORS、SQL 注入、依赖扫描属阶段 4/5 |
| 覆盖率 ≥ 80%（隐私与鉴权 ≥ 95%） | ✅ **91%**；`app/auth/*`、`app/privacy/serializer.py` **100%** |
| 多设备联调 10 步全部通过 | ❌ 阶段 5（需真实 Windows + Linux 实机） |
| 断网恢复测试全部通过 | ⚠️ 单元级已覆盖（`test_queue_survives_restart_and_backfills`、断网入队→恢复补传）；实机 10 分钟断网未做 |
| 部署清单全部通过，且已有服务未受影响 | ❌ 阶段 5（阶段 3 未触碰部署环境） |
| 无高危依赖漏洞 | ❌ `pip-audit` / `npm audit` 未执行 |

### 6.2 应当通过（可带已知问题发布）

| 条目 | 阶段 3 判定 |
|---|---|
| 前端 E2E 全部通过 | ❌ 阶段 5 |
| 无障碍无 serious 违规 | ❌ 阶段 5 |
| 性能指标达标 | ❌ 阶段 5 |
| Linux 发行版矩阵全部通过 | ⏸ Linux 客户端暂缓 |

### 6.3 产品体验验收（所有者亲自确认） 🖐

以下 5 条**必须由你打开页面亲自判断**，我不能代签：

- [ ] 打开页面 5 秒内能回答「是否在用设备、能否联系」
- [ ] 文案不出现「正在看屏幕」类断言
- [ ] 手机与电脑状态的区分直观
- [ ] 隐私模式下，朋友看不到任何设备细节
- [ ] 数据明显过期时，页面不会误导

**建议验收路径**：起服务端（§1 第 1 步）→ 起前端（`npm run dev`）→ 用管理接口建一台假设备并上报几条
（或跑客户端 `run --once`）→ 打开 `http://127.0.0.1:5173` 逐条判断 → 再开一次隐私模式看第 4 条。

---

## 4. Windows 客户端

### 4.1 文件清单（27 个源文件，无构建产物入库）

| 路径 | 内容 |
|---|---|
| `clients/windows/pyproject.toml` | 运行依赖 `PyYAML` + `psutil`；`dev` extras 含 `pytest` / `ruff`；`pythonpath=["../core"]` |
| `clients/windows/config.example.yaml` | 可加载的示例配置（无 Token；由 `test_example_config_has_no_token` 守住） |
| `clients/windows/launcher.py` | PyInstaller 预留入口，本轮**未**打包 |
| `presence_win/__init__.py`、`__main__.py` | 包入口，`python -m presence_win` |
| `presence_win/win32.py` | ctypes 只读 Win32 封装：前台进程名、`GetLastInputInfo`、`GetTickCount64`、网卡状态、`OpenInputDesktop` |
| `presence_win/runtime.py` | 采集器装配、模块开关、本地暂停、状态汇总 |
| `presence_win/cli.py` | `init` / `run` / `status` 三个子命令 |
| `presence_win/credentials.py` | Credential Manager 优先，失败回退 0600 文件 |
| `presence_win/tray.py` | 托盘，依赖缺失时静默降级为无托盘 |
| `presence_win/autostart.py` | 向「启动」文件夹写 `presence-client.bat` |
| `presence_win/collectors/` | `cpu` `memory` `disk` `foreground` `screen_lock` `network` `last_input` `uptime` `guard` + `__init__` |
| `tests/` | `conftest.py` + `test_collectors`(17) `test_config`(5) `test_credentials`(9) `test_foreground_privacy`(9) `test_runtime_cli`(21) |

### 4.2 实跑结果（2026-12-11 复测）

| 命令（工作目录 `clients/windows/`） | 结果 |
|---|---|
| `..\.venv\Scripts\python -m pytest` | **61 passed / 0 failed**，1.17s |
| `..\..\backend\.venv\Scripts\python -m ruff check .` | **All checks passed** |

> 本轮修掉两个真问题（都不是"文档对不上"级别的）：
> `launcher.py` 首行 `E501`（docstring 拆行）；`init --help` **直接崩溃**——argparse 会对 help 串做 `%` 格式化，
> 而 help 里写了裸 `%APPDATA%`，抛 `ValueError: unsupported format character`。
> 已改成 `%%APPDATA%%` 并补 `test_cli_subcommand_help_smoke`（init/run/status/autostart 各测一次），
> 测试数因此由 57 增至 **61**。

### 4.3 与 `docs/09` 的偏差（文档已标注，此处汇总）

| # | `docs/09` 的设计 | 实际实现 | 影响 |
|---|---|---|---|
| 1 | §1 依赖 `psutil` / `pywin32` / `pystray` / `Pillow` | 只声明 `PyYAML` + `psutil`；Win32 全部走 `ctypes`；`pystray`/`Pillow` 可选，缺失时**无托盘运行**（`tray.py:29-34`） | 本机无托盘；不影响采集与上报 |
| 2 | §2 `network_type` 仅 `wifi/wired/none` | 实际四值，越界一律收敛为 `unknown` | 文档本轮已改 |
| 3 | §2 `gpu_percent` 可选实现 | **未实现**，不上传该字段（W1 待定） | 公开页无 GPU 数据 |
| 4 | §4 锁屏用 WTS 事件通知 | `OpenInputDesktop` **轮询**兜底（B8）；未用 core 的 `Quality` 表达 `approximate` | 语义为近似信号；≤10 秒依赖采集间隔 ≤10s |
| 5 | §6 托盘含「打开本地状态页 `127.0.0.1:17890`」 | 未实现本地状态页；菜单精简为 状态 / 暂停 15 分钟 / 立即上报 / 退出 | 无本地 Web 页 |
| 6 | §7 自启用快捷方式，可选任务计划程序 | 仅写 `presence-client.bat` 到「启动」文件夹 | 无快捷方式、无计划任务 |
| 7 | §9 目录结构未列 `launcher.py` | 已存在（打包预留入口） | 文档本轮已补 |
| 8 | §1 打包 PyInstaller + `install.ps1` / 卸载脚本 | 未打包，无 `installer/` | 只能源码运行 |
| 9 | §8「CLI 参数式可用」 | `init --help` 曾因 help 串里的裸 `%APPDATA%` 崩溃（argparse 的 `%` 格式化） | 本轮已修，并补 4 个 `--help` 用例防回归 |

### 4.4 `docs/17` §2.5 逐项

| 用例 | 结论 | 证据 |
|---|---|---|
| 前台识别：输出 display/category，无标题、无路径 | ✅ 自动化 ⏸ 实机 | `test_win32_returns_basename_only`、`test_foreground_payload_has_no_path_or_title`、`test_foreground_json_sent_over_wire_is_clean`、`test_collect_result_value_never_carries_path` |
| 系统进程 `ShellExperienceHost.exe` → `foreground=null` | ✅ 自动化 | `test_hidden_apps_report_null` |
| 权限不足进程 → `permission_denied`，不伪造 | ✅ 自动化 | `test_open_process_failure_is_permission_denied`、`test_win32_open_process_failure_raises_permission_error` |
| 锁屏后 10 秒内上报 `screen_locked=true` | ⚠️ 判定有覆盖，时延未验证 | `test_screen_lock_not_locked`、`test_screen_lock_locked_when_input_desktop_denied`、`test_screen_lock_api_unavailable`；方案为轮询（4.3 #4） |
| 网络类型三值输出正确、不含 SSID | ✅ 自动化 ⏸ 实机复验 | `test_network_type_passthrough`、`test_network_type_unknown_when_out_of_enum`；`dwOperStatus=5` 视为链路通的映射需真机确认 |
| 队列持久化：强杀重启后不丢、`seq` 连续 | ✅ 自动化 ⏸ 强杀未实做 | 核心层 `test_seq_is_monotonic_and_persistent`、`test_queue_survives_restart_and_backfills`（用新队列实例读同一文件模拟重启） |
| 断网 10 分钟，恢复后按 `seq` 补传、服务端无重复 | ✅ 自动化 ⏸ 真服务端未联调 | `test_run_once_enqueues_offline_then_backfills_by_seq`（Windows 层）、`test_queue_survives_restart_and_backfills`（core） |
| 补传上限：超过 `max_backfill` 仅补最近 200 条，其余丢弃 | ⚠️ **语义与文档不一致** | 实现是"每轮最多取 `max_backfill` 条，**剩余留在队列**下轮继续"（`core/presence_client_core/client.py:129`），不丢弃；`test_queue_survives_restart_and_backfills` 未断言 200 条上限 |
| 时钟偏移 90 秒修正、130 秒暂停 | ✅ 自动化 | `test_clock_offsets_small_skew`、`test_clock_ignores_tiny_skew`、`test_large_skew_reported_as_clock_skew` |
| 401 停止上报、不无限重试 | ✅ 自动化 | `test_unauthorized_stops_uploading_but_keeps_queue`、`test_unauthorized_forbidden_invalid_and_ratelimit` |
| 运行 1 小时内存增长 < 10 MB、空闲 CPU < 1% | ⏸ 未测 | 无长时间运行测试；CPU 为非阻塞采样，未做内存泄漏回归 |

### 4.5 未覆盖项 / 需要实机确认

1. **实机四件事**（`docs/17` §2.5 中 ⏸）：切到 VS Code 看 `display_name`、锁屏 ≤10 秒、常驻内存 < 60 MB / 空闲 CPU < 1%、无管理员权限可运行。
2. `presence_client_core` **未写进** `pyproject.dependencies`：实机 `pip install -e "windows[dev]"` 之后仍需 `PYTHONPATH` 指向 `clients/core`（或先装 core），README 已注明该前置。
3. 键盘只在本地回环 + 队列层验证，**未与真实服务端联调**（`docs/17` §2.7 整节仍属联调范围）。
4. 409 / 429 / 5xx 只在 core 的假传输层验证，未对真服务端压测。
5. 打包（PyInstaller）与自启脚本的实机效果未验证。
6. `max_backfill` 的"其余丢弃"语义差异（4.4 第 8 行）需要你定：改文档，还是改实现丢弃。

---

---

## 5. Linux 客户端（⏸ 暂缓）

所有者于 2026-12-11 决定暂停，文档 [`docs/10`](docs/10-linux-client.md) 保留为恢复时的规格。
交接详情见 [`clients/linux/HANDOFF.md`](clients/linux/HANDOFF.md)。

| 项 | 状态 |
|---|---|
| 单元测试（4/12 个测试文件） | ✅ **49 passed**；`ruff` All checks passed |
| `docs/17` §2.6 X11 前台 / Wayland unavailable / SSH 会话 / systemd 重启 / 无 Secret Service / 发行版矩阵 | ⏸ 全部未做实机验证；其中「Wayland unavailable 且其他字段正常」与「SSH 会话前台 unavailable」已有单元级覆盖（`test_wayland_unavailable.py` 10 例） |
| 剩余工作 | ⏳ 8 个测试文件 + 全部实机验证，步骤见 `HANDOFF.md` §3 |

**恢复开发的验收基线**：`pytest` 从 49 起步、`ruff` 全绿，补完 8 个文件后仍须 0 failed。

---

## 6. 本报告未覆盖 / 需要你决定的事

1. **B1**：阶段 3 管理接口用 `PRESENCE_ADMIN_TOKEN`（阶段 4 换密码登录）—— 是否接受？
2. **D2**：键盘统计软件的输出形式 —— 未定，文件轮询方式无法开工。
3. **D-L1**：Linux 是否恢复开发、何时恢复（`docs/10` 已预留）。
4. **锁屏方案（B8）**：Windows 本轮用 `OpenInputDesktop` 轮询兜底，WTS 事件驱动留待后续 —— 是否接受？
5. **GPU 采集（W1）**：本轮未实现，是否需要？
6. 未做 `pip-audit` / `npm audit` / `gitleaks`（阶段 5）。
7. 未做任何部署动作，**未影响任何已有服务**。
8. **D3（新增）**：`max_backfill` 语义不一致——`docs/17` §2.5 写"仅补最近 200 条，其余丢弃"，
   实现是"每轮最多补 `max_backfill` 条，剩余留在队列继续补"。改文档还是改成丢弃？
9. **D4（新增）**：`clients/windows/pyproject.toml` 未声明 `presence-client-core` 依赖，
   实机安装后仍需 `PYTHONPATH` 指向 `clients/core`。是否改成本地路径依赖（`presence-client-core @ file:../core`）？

---

## 变更记录

| 日期 | 说明 |
|---|---|
| 2026-12-11 | 初版：服务端 / 前端 / 客户端核心 / Linux（暂缓）四部分；Windows 客户端一节待交付后补全 |
| 2026-12-11 | §4 Windows 客户端补全：文件清单、实跑 **61 passed** / ruff 全绿、9 条与 `docs/09` 的偏差、`docs/17` §2.5 逐项（8 ✅ / 2 ⚠️ / 1 ⏸）、6 条未覆盖项；§2.5 改为汇总表；§1 套件表填入实测；新增待决项 D3（`max_backfill` 语义）、D4（core 未声明为依赖）；本轮另修 `launcher.py` 的 E501 与 `init --help` 的 argparse `%` 崩溃（测试 57 → 61） |
