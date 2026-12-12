# 08 — 隐私与安全

## 1. 定位声明

本项目是**设备所有者自主控制**的个人状态展示系统。它：

- **不是**企业监控、员工考勤或键盘记录器；
- **不**记录按键内容、按键序列或单次按键事件；
- **不**采集通讯内容、通讯录、通话、短信、精确位置；
- **不**向公开页面暴露任何可还原用户行为细节的数据。

所有采集项默认关闭，由所有者在本地配置中逐项开启。

## 2. 数据流与责任边界

```
原始 ──▶ 本地脱敏 ──▶ 本地聚合 ──▶ 传输(HTTPS) ──▶ 服务端校验 ──▶ 存储 ──▶ 公开白名单过滤 ──▶ 页面
```

| 层 | 责任 | 验证方式 |
|---|---|---|
| 本地脱敏 | 丢弃标题/路径/URL/参数 | 单元测试：喂入含敏感串的样本，输出中不得出现 |
| 本地聚合 | 键盘只保留计数 | 单元测试：键盘输入接口无字符参数 |
| 传输 | HTTPS，Token，防重放 | 集成测试：重放请求被 401 |
| 服务端校验 | schema 白名单、`extra=forbid` | 契约测试：未知字段被拒/忽略 |
| 存储 | 不存原始敏感数据 | 数据库审计脚本：扫描表中是否有敏感模式 |
| 公开过滤 | 字段级白名单 | 契约测试：Private 字段永远不出现在公开响应中 |
| 页面 | 只渲染公开响应 | E2E：检查 DOM 与网络响应 |

## 3. 字段隐私级别

| 级别 | 含义 | 公开 API | 管理后台 | 存储 |
|---|---|---|---|---|
| `public` | 可公开 | ✅ | ✅ | ✅ |
| `private` | 仅所有者可见 | ❌ | ✅ | ✅ |
| `hidden` | 不采集、不存储、不展示 | ❌ | ❌（仅显示"已禁用"） | ❌ |

新增字段**默认 `private`**。升级为 `public` 需要管理员明确操作，并记录审计。

## 4. 绝对禁止项（代码与评审的硬约束）

以下内容在任何级别、任何接口中均不得出现：

| 类别 | 示例 |
|---|---|
| 键盘内容 | 字符、按键序列、单次按键类型、可还原输入的时间序列 |
| 凭证 | 密码、Token 明文、SSID 密码、API Key |
| 位置 | 经纬度、IP 地理解析结果、Wi-Fi SSID/BSSID |
| 文件 | 完整路径、文件名列表 |
| 窗口与网页 | 完整窗口标题、浏览器 URL、网页标题（**清洗后的短标题例外**，见下） |
| 进程 | 命令行参数、完整可执行路径、私有应用列表 |
| 通讯 | 短信、通知正文、通讯录、通话记录 |

**实现层保障**：
- 服务端 `foreground.display_name` 经字符集拒绝：含 `\` `/` `:` `*` `?` `"` `<` `>` `|`
  或含控制字符或长度 > 40 的值直接 `422`，错误消息只回显字段键，不回显原值。
- 键盘接口 schema 只有数字字段与时间戳，`extra=forbid`，任何字符串字段直接 422。
- 客户端 `AppSanitizer` 在本地先做一次同样的清洗（双保险），并丢弃路径前缀。
- **窗口标题例外（所有者 2026-12-11 决定，覆盖原「一律丢弃」）**：
  - 开关：客户端 `show_window_title`（默认 `false`，关掉完全不读）→ 服务端
    `public_options.show_window_title`（默认 `true`）；两处都开才会出现在公开页；
  - 本地清洗：`presence_client_core.sanitizer.sanitize_window_title` 先做敏感词黑名单
    （银行 / 支付 / 密码 / 验证码 / 工资 / 薪资 / 合同 / 离职 / 简历 / 绩效 / 考核 / 面试 /
    password / login / bank / salary / invoice / resume / otp …）、路径分隔符、`://`、`www.`、
    控制字符过滤，再截断到 40 字符；
  - 服务端：`foreground.title` 拒绝 `\` `/`、URL、>40、控制字符，错误消息不回显原值；
  - 风险已知并接受：标题可能携带文档名、聊天对象、网页标题等**内容线索**，所以清洗是「宁可少显示」，
    命中黑名单整条丢弃而不是打码；
  - 收回方式：`PUT /api/v1/admin/settings/public_options` 把 `show_window_title` 置 `false`。
- 代码评审清单中包含"是否引入了任何被禁止的字段"。

## 5. 公开过滤器（白名单式）

公开序列化器**只能**输出显式列在白名单中的键（见 `app/privacy/serializer.py`）：

```python
# 设备对象白名单（断言 set(payload) <= PUBLIC_DEVICE_KEYS，越界即测试失败）
PUBLIC_DEVICE_KEYS = {"id", "display_name", "kind", "platform", "online",
                      "freshness", "last_seen_at", "state", "state_label", "fields"}
PUBLIC_FIELD_KEYS_BY_PRIVACY = "fields where privacy == 'public'"

# 主题白名单（值在写入时已过 CSS 注入校验）
PUBLIC_THEME_KEYS = ("accent", "accent2", "background", "background_value",
                     "overlay", "card_opacity")

# 这些键名一旦出现在任何公开结构里即视为泄露，测试会断言
PII_FORBIDDEN_KEYS = {"ssid", "bssid", "path", "url", "title", "window_title",
                      "cmdline", "ip", "location", "latitude", "longitude",
                      "text", "keys", "keystrokes", "content"}
```

顶层键固定为 `profile` / `presence` / `devices` / `timeline` / `theme` / `updated_at`
（隐私模式下为 `privacy_mode` / `theme` / `presence` / `devices` / `timeline` / `updated_at`）。

规则：

1. 新增字段默认不在公开响应中。
2. 过滤发生在服务端序列化阶段，不依赖前端。
3. SSE 与 REST 使用同一过滤函数，避免推送通道泄露。
4. 管理接口使用独立序列化器，不得复用公开序列化器的"放宽版"。
5. `presence.tone`、`state_label`、`theme` 属于**展示元数据**（文案与配色），
   由服务端配置下发；它们不携带设备细节，也不允许写入任意 CSS/HTML。
6. 隐私模式下只返回 `privacy_mode` / `theme` / `presence` / `devices:[]` / `timeline` / `updated_at`，
   **不返回 `profile`**。

## 6. 一键控制

| 控制 | 效果 | 生效时机 |
|---|---|---|
| **停止所有上报** | 所有设备 `enabled=false`，上报返回 403，客户端进入暂停探测 | 立即 |
| **隐藏所有设备** | 公开页不返回任何设备卡片，只保留总体状态文案 | 立即（SSE 推送） |
| **隐私模式** | 公开页切换为统一提示，不展示任何缓存数据 | 立即（SSE 推送 `privacy` 事件） |

隐私模式的响应见 `05-api-spec.md` 第 5.1 节。**前端不得在隐私模式下使用本地缓存的旧数据渲染**，这是硬性要求。

## 7. 认证与授权

| 资源 | 认证 | 授权 |
|---|---|---|
| 设备上报 | 设备 Token（Bearer） | 只能写自己的 `device_id` |
| 管理接口 | 阶段 3：环境变量 `PRESENCE_ADMIN_TOKEN`（Bearer）；阶段 4：管理员会话 Token | 所有者权限 |
| 公开查询/SSE | 无 | 仅 Public 字段 |
| legacy `/set` | 专用 legacy Token | 只能写总体状态 |

### 7.1 Token 管理

- 生成：`pst_` 前缀 + 32 字节随机，只在创建时明文显示一次。
- 存储：服务端仅存 SHA-256 哈希，比较使用恒定时间函数。
- 撤销：立即生效，并在 `ingest_log` 之外写审计。
- 轮换：生成新 Token → 客户端更新 → 撤销旧 Token；允许新旧并存一段时间。
- 泄露应对：撤销 Token + 将设备 `enabled=false` + 检查审计。

### 7.2 管理员认证

- **阶段 3 临时方案（B1，需所有者确认）**：`PRESENCE_ADMIN_TOKEN` 高熵环境变量，
  `Authorization: Bearer <值>` 直接调用；未设置时管理接口全部拒绝（fail closed）。
  该值不落盘、不进日志、不写入任何仓库文件（`.env.example` 只有占位符）。
- 阶段 4 目标：单管理员密码，存 `PRESENCE_ADMIN_PASSWORD_HASH`（argon2 或 bcrypt）。
- 会话：签发短期 Token（默认 12 小时），存于 HttpOnly + Secure + SameSite=Strict Cookie 或仅 Authorization 头。
- 叠加：在 Cloudflare Access 中为 `/admin` 路径增加一层邮箱验证（推荐）。
- 管理入口路径与公开页分离（如 `/admin/`），并且 OpenResty 对其增加 IP 白名单（可选）。

## 8. 传输与网络安全

| 项 | 要求 |
|---|---|
| TLS | 公网仅 HTTPS（443）；HTTP 301 跳转；HSTS 开启 |
| 证书 | 由 Cloudflare 边缘与源站配合，源站使用 Cloudflare Tunnel，**不暴露源站 IP** |
| CORS | 白名单：仅公开页域名；管理接口不开放跨域 |
| 端口 | 仅开放 443（经 Tunnel 则公网入站端口为 0） |
| 数据库 | 不映射到宿主机；仅 Docker 内网可达 |
| 容器 | 非 root 运行；只读根文件系统（数据目录除外） |

## 9. 限流与防滥用

- 设备上报：按 `device_id` 限流（见 05 第 9 节）。
- 公开查询：按 IP 限流，并在 OpenResty 层做第二道限流。
- 管理登录：失败计数 + 指数退避，超过阈值临时封禁 IP 15 分钟。
- 请求体大小：上报 ≤ 16 KB，管理导入 ≤ 1 MB。
- 输入：所有字符串经 Unicode 规范化、去控制字符、长度截断。

## 10. 日志与审计

| 日志 | 内容 | 禁止 |
|---|---|---|
| 访问日志 | 时间、路径（去 query）、状态码、耗时、设备 ID | Token、secret 参数、完整 IP（保留到 /24） |
| 应用日志 | 事件、错误码、请求 ID | 字段原值（只记 key） |
| 审计日志 | 管理员操作：Token 撤销、字段变更、数据清空、隐私模式切换 | — |

- 日志保留 14 天，经 Docker 日志驱动轮转。
- 审计日志保留 180 天。

## 11. 数据生命周期

| 阶段 | 规则 |
|---|---|
| 采集 | 只采集已开启模块 |
| 存储 | 最新值 + 24 小时事件（可配） |
| 导出 | 管理员可导出，不含 Token 哈希 |
| 清空 | 需 `confirm: "PURGE"`，记审计，不可撤销 |
| 设备删除 | 级联删除该设备全部数据 |
| 备份 | 使用 `sqlite3 .backup` 定时快照，加密存放（见 16） |

## 12. 威胁模型（简版）

| 威胁 | 可能性 | 影响 | 对策 |
|---|---|---|---|
| Token 泄露 | 中 | 可伪造上报 | 哈希存储、撤销、限流、只能写自己设备 |
| 重放攻击 | 中 | 伪造在线 | 时间戳窗口 + nonce + seq 去重 |
| 公开页数据泄露 | 中 | 隐私暴露 | 服务端白名单过滤、契约测试 |
| 管理后台被爆破 | 中 | 全部数据可控 | 限流、退避、Cloudflare Access |
| 键盘内容意外采集 | 低（设计上不可能） | 严重 | schema 禁止字符字段、接口无字符参数、代码评审 |
| 源站 IP 暴露 | 低 | 绕过 Tunnel | 只通过 Tunnel 访问，防火墙仅允许本机 |
| 依赖漏洞 | 中 | 多种 | 锁版本、定期 `pip-audit` / `npm audit` |
| 本地日志含敏感信息 | 中 | 泄露 | 日志脱敏测试 |
| 客户端被恶意篡改 | 低 | 伪造数据 | 不做承诺；仅保证服务端不信任超范围字段 |

## 13. 合规与伦理提醒

- 本项目只展示所有者**主动授权**的粗粒度状态。
- 如果未来要把此页分享给他人，**应告知其用途与数据范围**。
- 不得用于监视他人设备；客户端只能在所有者本人设备上运行。
- 键盘统计软件必须由所有者自行安装、自行控制，本项目不提供任何键盘记录能力。

## 14. 安全测试清单（阶段 5 执行）

> **阶段 3 已自动化覆盖**的条目见下方括注（测试文件在 `backend/tests/`、`clients/core/tests/`、
> `frontend/tests/`）；其余依赖真实部署环境，留阶段 5。

- [ ] Private/Hidden 字段在公开 REST/SSE 中均不出现（自动化测试） → ✅ 阶段 3：`test_privacy.py`、`test_privacy_serializer.py`、`test_public_api.py`（SSE 待阶段 4）
- [ ] 键盘接口传入字符串字段被拒绝 → ✅ 阶段 3：`test_ingest.py::test_keyboard_rejects_string_field`
- [ ] 重放请求（相同 nonce/seq）被拒绝 → ✅ 阶段 3：`test_auth.py::test_nonce_replay_rejected`、`::test_seq_duplicate_returns_409`
- [ ] 过期时间戳被拒绝 → ✅ 阶段 3：`test_auth.py::test_timestamp_out_of_window`
- [ ] Token 撤销后立即 401 → ✅ 阶段 3：`test_auth.py::test_revoked_token_rejected`
- [ ] 管理接口未带 Token 返回 401，越权返回 403 → ✅ 阶段 3：`test_auth.py::test_admin_requires_token`、`::test_admin_token_not_configured`
- [ ] 登录暴力尝试被限流 → ⏳ 阶段 4（登录接口未实现）；阶段 3 已有 `test_ratelimit.py`
- [ ] 日志中不含 secret/Token（grep 验证） → ✅ 阶段 3：`test_privacy.py::test_logs_do_not_contain_tokens` + `clients/core/` 日志脱敏测试
- [ ] 数据库端口未映射到宿主机 → ⏳ 阶段 5（部署时检查）
- [ ] 隐私模式下前端不显示任何设备数据（E2E） → ⚠️ 阶段 3 有组件级测试 `frontend/tests/app.test.tsx`，Playwright E2E 留阶段 5
- [ ] CORS 对非白名单来源拒绝 → ⏳ 阶段 5（阶段 3 默认同域，`PRESENCE_CORS_ORIGINS` 已实现）
- [ ] `pip-audit` / `npm audit` 无高危 → ⏳ 阶段 5

## 15. 待确认决策

- S1：管理员认证是否叠加 Cloudflare Access？（建议：是）
- S2：是否需要"自动隐私模式"（如连续 N 天无上报时自动隐藏）？（建议：需要，默认 7 天）
- S3：审计日志保留 180 天是否合适？
- S4：公开页是否允许显示"娱乐类"前台（如"正在玩游戏"）？（建议：默认不显示具体分类，仅显示设备状态）

## 16. 变更记录

| 日期 | 变更 | 原因 |
|---|---|---|
| 2026-12-11 | §4 `foreground.display_name` 拒绝规则改为实际字符集（`\ / : * ? " < > \|`、控制字符、>40） | 原文只写了 `\` `/` `://`，与 `app/ingest/values.py` 不符 |
| 2026-12-11 | §5 白名单补 `state_label`、顶层键、`PUBLIC_THEME_KEYS`、`PII_FORBIDDEN_KEYS` | 与 `app/privacy/serializer.py` 对齐（PROGRESS B3） |
| 2026-12-11 | §7、§7.2 管理接口鉴权补阶段 3 临时方案 `PRESENCE_ADMIN_TOKEN` | 与 §6.1 密码登录的差异（PROGRESS B1） |
| 2026-12-11 | §14 清单标注阶段 3 已自动化覆盖的条目与测试文件 | 供阶段 3 验收报告引用 |
| 2026-12-11 | §4 新增「窗口标题例外」：双开关 + 本地黑名单清洗 + 服务端结构校验 + 收回方式 | 所有者 2026-12-11 决定允许清洗后的标题公开；原「一律丢弃」被覆盖 |
