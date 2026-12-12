# 05 — API 规范

## 1. 通用约定

- Base URL：`https://<域名>/api/v1`
- 内容类型：请求与响应均为 `application/json; charset=utf-8`
- 时间：统一 Unix 秒（整数），字段名以 `_at` 结尾
- 错误响应统一结构：

```json
{ "error": { "code": "invalid_payload", "message": "字段 'cpu_percent' 超出范围", "request_id": "req_2f1c..." } }
```

> `message` 为中文且**只包含字段键与原因，不回显字段原值**（见 `app/errors.py`），
> 这样即使客户端把敏感内容塞进字段，也不会被服务端原样回显或写进日志。

- 状态码语义：

| 码 | 含义 |
|---|---|
| 200 / 201 | 成功 |
| 204 | 成功无内容 |
| 400 | 参数/结构错误 |
| 401 | Token 缺失或无效 |
| 403 | Token 有效但无权限，或设备已停用 |
| 404 | 资源不存在 |
| 409 | 序号冲突（重复上报，幂等成功） |
| 413 | 请求体过大（上限 16 KB） |
| 422 | 字段语义错误（如 status 不在枚举） |
| 429 | 限流 |
| 503 | 服务不可用（存储故障），客户端应退避重试 |

## 2. 鉴权

| 场景 | 方式 |
|---|---|
| 设备上报 | `Authorization: Bearer <device_token>` |
| 管理接口 | `Authorization: Bearer <admin_token>`（阶段 3 见下方临时方案） |
| 公开查询 | 无需鉴权 |

Token 格式：`pst_<base62 随机 32 字节>`（前缀便于泄露扫描）。

> **阶段 3 临时方案（B1，需所有者确认）**：管理接口的 `admin_token` 直接取环境变量
> `PRESENCE_ADMIN_TOKEN`（高熵随机串），用 `Authorization: Bearer <该值>` 调用，
> **不建会话、不签发 `pad_` Token**。阶段 4 引入密码登录后，改为 §6.1 的
> `POST /admin/session`，**路由与请求头形状保持不变**，调用方只需换 Token 来源。
> 未设置该环境变量时，全部 `/api/v1/admin/*` 一律拒绝（fail closed）。

## 3. 防重放（所有设备上报接口必选）

请求必须包含以下头：

| Header | 说明 |
|---|---|
| `X-Timestamp` | 客户端 Unix 秒，与服务端时间相差 ≤ 120 秒，否则 401 |
| `X-Nonce` | 16 字节随机十六进制，60 秒窗口内唯一 |
| `X-Signature` | 可选：`HMAC-SHA256(token, method + path + timestamp + nonce + sha256(body))`，启用后更抗重放 |

MVP 要求 `X-Timestamp` + `X-Nonce` + `seq`；HMAC 签名作为增强选项（见 D11）。

## 4. 设备上报接口

### 4.1 设备心跳

```
POST /api/v1/devices/{device_id}/heartbeat
```

请求：

```json
{
  "seq": 1042,
  "observed_at": 1765420000,
  "client_version": "0.1.0"
}
```

响应 `200`：

```json
{
  "ok": true,
  "device_id": "dev_win01",
  "server_time": 1765420002
}
```

> `server_time` 同时用于客户端时钟校正：偏差 ≤ 60 秒才写入本地偏移，
> 偏差 > 120 秒按防重放规则直接 401（见 §3 与 docs/06 §7）。
> 心跳节奏由客户端配置决定（默认 30 秒），服务端不下发 `next_heartbeat_seconds`。

### 4.2 批量字段更新（主上报接口）

```
POST /api/v1/devices/{device_id}/fields
```

请求：

```json
{
  "seq": 1043,
  "observed_at": 1765420010,
  "fields": {
    "cpu_percent": 12.5,
    "memory_percent": 61.2,
    "memory_used_mb": 9830,
    "screen_locked": false,
    "foreground": {
      "category": "work",
      "display_name": "VS Code",
      "title": "森林status"
    },
    "network_type": "wifi",
    "last_user_input_at": 1765419980,
    "uptime_seconds": 86412
  }
}
```

响应 `201`：

```json
{
  "ok": true,
  "accepted_fields": ["cpu_percent", "memory_percent", "memory_used_mb", "screen_locked", "foreground", "network_type", "last_user_input_at", "uptime_seconds"],
  "rejected_fields": [],
  "received_at": 1765420011
}
```

说明：

- `online` **不由客户端上报**：它由 `last_seen_at` / `offline_declared_at` 推导（见 docs/07）。
- 键盘计数**不走本接口**，走 §4.4 独立通道（服务端没有 `keyboard` 这个字段键，
  塞进来只会进 `rejected_fields`）。
- `fields` 中出现未注册或 `hidden` 字段 → 忽略并列入 `rejected_fields`，**不报错**，保证旧客户端兼容。
- 出现类型错误或越界值 → 整个请求 `422`，不做部分写入（事务原子性）。
- `foreground` 为受控结构：只接受 `category`（枚举）、`display_name`（≤ 40 字）、`title`（≤ 40 字）。
  `display_name` 拒绝路径/URL 字符（`\ / : * ? " < > |`）；`title` 只拒绝 `\` `/`、URL 与控制字符
  （标题里的 `:`、`|`、`-` 很常见，不做为难）。服务端二次校验，且不回显原值。
- 客户端某项「无法获取」时上报 `null`，服务端落库为 `quality=unavailable`，公开页显示未知，**不回填旧值**。

### 4.3 设备离线声明

```
POST /api/v1/devices/{device_id}/offline
```

```json
{ "seq": 1100, "reason": "shutdown" }
```

响应 `200`：`{ "ok": true, "device_id": "dev_win01", "status": "offline" }`

### 4.4 键盘统计（独立子通道，可关闭）

键盘数据与其他字段分开上报，便于单独开关：

```
POST /api/v1/devices/{device_id}/keyboard
```

```json
{
  "seq": 1044,
  "window_seconds": 900,
  "total_in_window": 3120,
  "last_1m": 41,
  "last_5m": 210,
  "last_15m": 690,
  "last_activity_at": 1765419995
}
```

服务端 schema 严格禁止任何其他字段（`extra=forbid`），**不存在可承载字符的字段**。

### 4.5 旧版兼容（legacy）

```
GET /api/v1/set?secret=<SECRET>&status=<int>&app_name=<str>
```

- 仅为兼容 MacroDroid 宏保留，**默认关闭**，需在 `settings` 中显式启用。
- 使用一个专用 legacy Token（同样存哈希），而不是全局 SECRET。
- 日志中 `secret` 参数必须脱敏为 `***`。
- 映射：`status` 数字映射为手动/自动状态的预置文案；`app_name` 仅作为前台分类的 `display_name`，且经过隐私过滤。
- 响应：`{ "ok": true }`，Content-Type 为 JSON。

## 5. 公开查询接口（无需鉴权，只输出 Public 字段）

### 5.1 总体状态

```
GET /api/v1/public/presence
```

响应 `200`（`Cache-Control: public, max-age=5`，支持 `ETag`）：

```json
{
  "profile": {
    "nickname": "森林",
    "avatar_url": null,
    "avatar_text": "森",
    "bio": "现在可能在忙，发消息我会尽快看"
  },
  "presence": {
    "label": "很可能正在使用设备",
    "level": "likely_active",
    "contact_hint": "电脑正在使用，可能会看到消息",
    "tone": "warn",
    "manual": null,
    "computed_at": 1765420011
  },
  "devices": [
    {
      "id": "dev_win01",
      "display_name": "Windows 主机",
      "kind": "desktop",
      "platform": "windows",
      "online": true,
      "freshness": "fresh",
      "last_seen_at": 1765420011,
      "state": "active",
      "state_label": "正在使用",
      "fields": {
        "foreground": { "category": "work", "display_name": "VS Code", "title": "森林status" },
        "cpu_percent": 12.5,
        "memory_percent": 61.2,
        "keyboard_last_1m": 41,
        "keyboard_active": true,
        "uptime_seconds": 86412
      }
    },
    {
      "id": "dev_phone",
      "display_name": "手机",
      "kind": "phone",
      "platform": "android",
      "online": true,
      "freshness": "stale",
      "last_seen_at": 1765419400,
      "state": "recently_active",
      "state_label": "最近使用过",
      "fields": {
        "battery_percent": 72,
        "charging": false,
        "network_type": "mobile",
        "screen_on": true
      }
    }
  ],
  "timeline": null,
  "theme": {
    "accent": "#7c9cff",
    "accent2": "#a78bfa",
    "background": "gradient",
    "background_value": "linear-gradient(135deg, #0b0d12 0%, #141a2e 45%, #1c1430 100%)",
    "overlay": 0.55,
    "card_opacity": 0.58
  },
  "updated_at": 1765420011
}
```

注意：

- **顶层键固定为** `profile` / `presence` / `devices` / `timeline` / `theme` / `updated_at`
  （隐私模式下为 `privacy_mode` / `theme` / `presence` / `devices` / `timeline` / `updated_at`）。
- `fields` 中仅包含 `privacy = public` 的字段；公开页不会出现 `memory_used_mb`、`keyboard_last_15m` 等 Private 字段。
- `state_label` 由服务端按 `settings.status_labels["device.<state>"]` 生成，前端**不硬编码状态文案**。
- `presence.tone` ∈ `ok` / `warn` / `busy` / `none`，仅用于配色，不含任何断言式措辞；
  `presence.level` ∈ `likely_active` / `recently_active` / `no_clear_activity` / `unknown` / `private`。
- `theme` 是**白名单导出**（`accent`、`accent2`、`background`、`background_value`、`overlay`、`card_opacity`），
  值在写入时已过 CSS 注入校验；访客只能在内置预设里选，不能提交自由 CSS/URL。
- `foreground.display_name` 与 `foreground.title` 受开关控制（`public_options`）：
  `show_app_name` 控制应用名，`show_window_title` 控制清洗后的窗口标题。
  **所有者 2026-12-11 决定两项默认均为 `true`**（此前 D7 为"只暴露分类"）；
  想收回隐私面就 `PUT /api/v1/admin/settings/public_options` 置 `false`。
- `freshness`：`fresh` / `stale` / `unknown`，由 `ttl_seconds` 判定。
- `state`：设备层活动状态（见 07）。
- `timeline`：**阶段 3 恒为 `null`**（时间轴在阶段 4 接入 `activity_events` 后返回数组）。
  即使 `public_options.show_timeline = true` 也是 `null`；返回 `null` 而不是 `[]`，
  是为了不把「还没做」表达成「没有活动」。
- 支持 `ETag` / `If-None-Match`，内容未变返回 `304`；`Cache-Control: public, max-age=5`。
- 隐私模式开启时，响应退化为（**不含 `profile` 与任何设备数据**）：

```json
{
  "privacy_mode": true,
  "theme": { "accent": "#7c9cff", "background": "gradient" },
  "presence": {
    "label": "隐私模式：暂不展示详细状态",
    "level": "private",
    "contact_hint": null,
    "tone": "none",
    "manual": null,
    "computed_at": 1765420011
  },
  "devices": [],
  "timeline": null,
  "updated_at": 1765420011
}
```

### 5.2 设备列表（公开）

```
GET /api/v1/public/devices
```

响应 `200`（同样支持 `ETag`）：

```json
{
  "devices": [ { "...": "同 5.1 的设备对象" } ],
  "privacy_mode": false,
  "updated_at": 1765420011
}
```

仅返回 `visible_public = true` 且 `enabled = true` 的设备及其 Public 字段。

### 5.3 实时订阅（SSE）

```
GET /api/v1/public/stream
Accept: text/event-stream
```

事件类型：

| event | 数据 | 触发 |
|---|---|---|
| `presence` | 同 5.1 的 `presence` 部分 | 总体状态变化 |
| `device` | 单设备公开快照 | 设备字段变化（节流 ≤ 1 次/5 秒） |
| `ping` | `{ "at": ... }` | 每 25 秒，保活 |
| `privacy` | `{ "privacy_mode": true }` | 隐私模式切换 |

示例：

```
event: device
data: {"id":"dev_win01","online":true,"freshness":"fresh","fields":{"cpu_percent":13.1}}

```

SSE 不推送 Private 字段；服务端对每个订阅者走同一公开过滤器。

## 6. 管理接口（需管理员鉴权）

> 表内路径省略 `/api/v1` 前缀；完整路径为 `/api/v1/admin/...`。
> **阶段 3 已实现**的子集见下表 ✅ 列；❌ 为阶段 4 管理后台的范围（见 docs/13 §6）。

| 方法 | 路径 | 说明 | 阶段 3 |
|---|---|---|---|
| GET | `/admin/devices` | 设备列表（含私有字段与 Token 前缀） | ✅ |
| POST | `/admin/devices` | 创建设备，返回一次性明文 Token | ✅ |
| PATCH | `/admin/devices/{id}` | 修改展示名、排序、启用/公开开关 | ✅ |
| DELETE | `/admin/devices/{id}` | 删除设备（级联数据） | ❌ |
| POST | `/admin/devices/{id}/tokens` | 生成新 Token（旧 Token 保持有效直到撤销） | ✅ |
| POST | `/admin/tokens/{token_id}/revoke` | 撤销 Token | ✅ |
| GET | `/admin/fields` | 字段定义列表（含 `hidden` 停用字段） | ✅ |
| POST | `/admin/fields` | 新增自定义字段（类型从枚举选） | ❌ |
| PATCH | `/admin/fields/{key}` | 改 label / privacy（`public`/`private`/`hidden` 停用）/ ttl / 最小间隔；**不允许改 key 与类型** | ✅ |
| DELETE | `/admin/fields/{key}` | 删除自定义字段（内置字段返回 400，请改用停用）；同时清掉历史取值 | ✅ |
| GET | `/admin/presence` | 查看当前手动/自动状态 | ✅ |
| PUT | `/admin/presence/manual` | 设置手动覆盖 `{ "status": "busy", "note": "...", "until": 1765430000 }` | ✅ |
| DELETE | `/admin/presence/manual` | 取消手动覆盖 | ✅ |
| POST | `/admin/controls/pause-reporting` | 一键停止所有上报（设备 `enabled=false`，拒绝上报） | ✅ |
| POST | `/admin/controls/hide-all` | 一键隐藏所有设备（公开页不显示设备卡片） | ❌ |
| POST | `/admin/controls/privacy-mode` | 开启/关闭隐私模式 `{ "enabled": true }` | ✅ |
| GET | `/admin/settings` | 读取全部可热更新设置 | ✅ |
| PUT | `/admin/settings/{key}` | 更新设置（服务端 schema 校验，未知键拒绝） | ✅ |
| POST | `/admin/data/export` | 导出数据（JSON/CSV），不含 Token 哈希 | ❌ |
| POST | `/admin/data/purge` | 清空历史（需 `confirm: "PURGE"`，记审计） | ❌ |
| GET | `/admin/audit` | 审计日志 | ❌ |

> 上报侧另有 `GET /api/v1/devices/{device_id}/server-time`（设备 Token 鉴权），
> 供客户端校时；见 docs/06 §7。

### 6.1 管理员登录（阶段 4）

> **阶段 3 未实现**：当前用 §2 的 `PRESENCE_ADMIN_TOKEN` 直接作为 Bearer。
> 下面的会话接口是阶段 4 的目标形态，**路由不变、请求头形状不变**，届时只替换 Token 来源。

```
POST /api/v1/admin/session
```

```json
{ "password": "******" }
```

响应：`{ "token": "pad_...", "expires_at": ... }`，有效期默认 12 小时，密码错误限流。

## 7. 健康检查

```
GET /healthz        → { "status": "ok" }                 （存活，不查库）
GET /readyz         → { "status": "ok", "db": "ok" }     （就绪，查 SELECT 1）
```

仅在容器网络内可达，OpenResty 不对外暴露这两个路径。

## 8. 限流策略（默认值，可配）

进程内滑动窗口（无 Redis，单进程有效）；超限返回 `429` 并带 `Retry-After` 头。

| 范围 | 默认限制 | 环境变量 |
|---|---|---|
| 设备上报（按 `device_id`） | 60 次/分钟 | `PRESENCE_INGEST_RATE_TIMES` / `_SECONDS` |
| 公开查询（按客户端 IP） | 120 次/分钟 | `PRESENCE_PUBLIC_RATE_TIMES` / `_SECONDS` |
| 管理登录（按 IP） | 5 次/分钟，失败后指数退避 | 阶段 4（当前无登录接口） |
| legacy `/set`（按 IP） | 30 次/分钟 | 阶段 4（当前未实现） |

> 阶段 3 没有「突发 20」的令牌桶设计，实现是纯滑动窗口；如需突发额度需另行提出（改实现要先经所有者确认）。

## 9. 版本策略

- 路径版本 `/api/v1`；破坏性变更才升 `v2`。
- 新增字段为向后兼容；客户端须忽略未知响应字段。
- 旧客户端通过 `client_version` 上报，服务端可对过旧版本返回 `426 Upgrade Required` 的提示（仅提示，不强制）。

## 10. 待确认决策

- P1：公开 SSE 是否需要限制并发连接数（建议每 IP ≤ 5）？
- P2：管理员认证用单密码还是 OIDC/Cloudflare Access？（建议 MVP 用单密码 + Cloudflare Access 叠加保护）
- P3：`legacy /set` 在 MVP 是否必须做？（建议做，且默认关闭）
- D11 复述：是否启用 HMAC 签名（建议 MVP 不启用，后续增强）

## 11. 变更记录

| 日期 | 变更 | 原因 |
|---|---|---|
| 2026-12-11 | §2 增补管理接口临时鉴权方案（`PRESENCE_ADMIN_TOKEN`，阶段 4 换会话登录） | 实现与 §6.1 密码登录的差异，PROGRESS B1 |
| 2026-12-11 | §4.1 响应移除未实现的 `next_heartbeat_seconds`；补充 `server_time` 的校时语义 | 与 `record_heartbeat` 实际返回对齐 |
| 2026-12-11 | §4.2 示例移除 `online` 与嵌套 `keyboard`，补充 `null`（unavailable）语义 | `online` 由心跳推导；键盘走 §4.4 独立通道 |
| 2026-12-11 | §5.1 响应补 `state_label`、`presence.tone`、顶层 `theme`、`profile.avatar_text`；`timeline` 改为阶段 3 恒 `null` | 与 `build_public_payload` 对齐，PROGRESS B3 |
| 2026-12-11 | §5.1 说明 `foreground.display_name` 默认不出现（`show_app_name`） | 与 `_public_field_value` 对齐 |
| 2026-12-11 | §5.2 补公开设备列表的实际响应结构 | 原文只有描述 |
| 2026-12-11 | §6 表格增加「阶段 3」列，标注已实现子集；§6.1 标注阶段 4 未实现 | 避免把规划接口当成可用接口 |
| 2026-12-11 | §8 限流改为实际实现（滑动窗口，无突发额度），补环境变量 | 与 `app/auth/ratelimit.py` 对齐 |
| 2026-12-11 | §1 错误示例改为中文且不回显字段原值 | 与 `app/errors.py`、docs/08 §4 对齐 |
| 2026-12-11 | `foreground.title`（清洗后 ≤40 字）纳入受控结构与 `public_options.show_window_title`；`show_app_name`/`show_window_title` 默认改 `true` | 所有者 2026-12-11 决定公开清洗后的窗口标题（替代原 D7 只暴露分类） |
