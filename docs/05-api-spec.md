# 05 — API 规范

> 状态：**已与阶段 3 实现对齐**（2026-12-12 复核）。
> 图例：✅ 已实现且被测试覆盖；⬜ 规划中（调用会得到 `404`，不要按已实现使用）。
> 事实来源：`backend/app/api/*.py`、`backend/app/ingest/*.py`、`backend/app/auth/*.py`、
> `backend/app/db/seed.py`、`backend/tests/*.py`。文档与代码冲突时以代码为准，并回头改本文。
> 客户端接入的统一约定见 [clients/README.md](clients/README.md)；API 导航见 [api/README.md](api/README.md)。

## 1. 通用约定

- Base URL：`https://<域名>/api/v1`
- 内容类型：请求与响应均为 `application/json; charset=utf-8`
- 时间：统一 Unix 秒（整数），字段名以 `_at` 结尾
- 请求体上限：**16 KB**（`PRESENCE_MAX_BODY_BYTES`，默认 16384），超限 `413`
- 请求 ID：每个响应都带 `X-Request-Id`，错误体中同值出现在 `error.request_id`
- OpenAPI：`GET /openapi.json`、`GET /docs`（Swagger UI）由 FastAPI 自动提供

错误响应统一结构：

```json
{
  "error": {
    "code": "invalid_payload",
    "message": "字段 'cpu_percent' 超出范围",
    "request_id": "req_2f1c9a7b3d5e4f60"
  }
}
```

> `message` 为中文且**只包含字段键与原因，不回显字段原值**（见 `app/errors.py`），
> 这样即使客户端把敏感内容塞进字段，也不会被服务端原样回显或写进日志。
> Pydantic schema 校验失败的文案形如 `字段 'seq' 校验失败：Field required`。

状态码语义：

| 码 | 含义 | 典型 `error.code` |
|---|---|---|
| 200 / 201 | 成功（201 用于创建类写入） | — |
| 304 | 公开查询 ETag 未变（无响应体） | — |
| 400 | 参数/结构错误（业务层） | `invalid_request` |
| 401 | Token 缺失/无效，或防重放失败 | `invalid_token`、`missing_timestamp`、`nonce_replayed` 等 |
| 403 | Token 有效但无权限、设备停用、通道关闭 | `device_disabled`、`device_mismatch`、`keyboard_disabled` |
| 404 | 资源不存在（设备/Token/字段/设置键/路由） | `not_found` |
| 405 | 路径存在但方法不允许 | `method_not_allowed` |
| 409 | `seq` 重复（幂等成功） | `duplicate_seq` |
| 413 | 请求体过大（上限 16 KB） | `payload_too_large` |
| 422 | 字段语义/结构错误（整包拒绝） | `invalid_payload` |
| 429 | 限流 | `rate_limited`（带 `Retry-After` 头） |
| 500 | 未预期错误 | `internal_error` |
| 503 | 服务不可用（存储故障 / 管理接口未启用） | `unavailable` |

## 2. 鉴权

| 场景 | 方式 |
|---|---|
| 设备上报 / `server-time` | `Authorization: Bearer <device_token>` + `X-Timestamp` + `X-Nonce` |
| 管理接口 | `Authorization: Bearer <PRESENCE_ADMIN_TOKEN>`（阶段 3 临时方案） |
| 公开查询 | 无需鉴权 |

设备 Token：

- 格式 `pst_` + 32 字节随机数的 base62 编码；服务端只存 SHA-256 哈希与前 8 位前缀。
- 明文只在创建/轮换时返回一次；列表接口只返回 `prefix` 与时间字段。
- 校验顺序：Token 不存在 / 已撤销 / 已过期 → `401`；Token 与路径 `device_id` 不符 → `403 device_mismatch`；
  设备 `enabled=false` → `403 device_disabled`。错误响应不区分「不存在 / 已撤销 / 已过期」，避免枚举。

管理员 Token（阶段 3）：

- 直接取环境变量 `PRESENCE_ADMIN_TOKEN`（高熵随机串），用 `Authorization: Bearer <该值>` 调用。
- **不建会话、不签发 `pad_` Token**；阶段 4 引入密码登录后改为 §6.1 的会话接口，
  但**路由与请求头形状保持不变**，调用方只换 Token 来源。
- 未设置该环境变量时，全部 `/api/v1/admin/*` 返回 `503 unavailable`
  （`管理接口未启用（未配置 PRESENCE_ADMIN_TOKEN）`），fail closed。
- Token 错误或缺失：`401 admin_unauthorized`。

## 3. 防重放（所有设备上报接口必选，含 `server-time`）

请求必须包含：

| Header | 说明 |
|---|---|
| `X-Timestamp` | 客户端 Unix 秒，与服务端时间相差 **≤ 120 秒**（`PRESENCE_CLOCK_SKEW_SECONDS`），否则 `401 timestamp_out_of_window` |
| `X-Nonce` | **16–64 位十六进制**（`^[0-9a-fA-F]{16,64}$`），同一设备 60 秒窗口内唯一 |
| `X-Signature` | **当前未实现、不校验**；仅为将来 HMAC 增强预留（D11），不要依赖 |

- nonce 先查进程内缓存，再回查 `ingest_log`（进程重启后仍能拦住窗口内重放）；重复 `401 nonce_replayed`。
- `seq` 由客户端持久化单调递增，服务端按 `(device_id, seq)` 去重；重复返回
  `409 duplicate_seq`，**客户端应视为成功**。同一设备所有通道共享同一个 seq 空间。
- 时间的另一种用途是校时：心跳/字段响应里的 `server_time` 可用于计算客户端时钟偏移
  （docs/06 §7）。
- 错误码速查：`missing_timestamp`、`invalid_timestamp`、`timestamp_out_of_window`、
  `missing_nonce`、`invalid_nonce`、`nonce_replayed` 均为 `401`。

## 4. 设备上报接口

> 表内路径省略 `/api/v1` 前缀；全部需要 §2 的设备 Token 与 §3 的 `X-Timestamp` + `X-Nonce`。
> 限流：按 `device_id` 默认 60 次/分钟（§9）。

| 方法 | 路径 | 成功码 | 用途 |
|---|---|---|---|
| POST | `/devices/{device_id}/heartbeat` | 200 | 心跳 |
| POST | `/devices/{device_id}/fields` | 201 | 批量字段（主通道） |
| POST | `/devices/{device_id}/offline` | 200 | 主动声明离线 |
| POST | `/devices/{device_id}/keyboard` | 201 | 键盘聚合计数（默认关闭） |
| GET | `/devices/{device_id}/server-time` | 200 | 校时 |

### 4.1 设备心跳 ✅

```
POST /api/v1/devices/{device_id}/heartbeat
Authorization: Bearer pst_<redacted>
X-Timestamp: 1765420000
X-Nonce: 0123456789abcdef
Content-Type: application/json
```

请求（`extra=forbid`，多任何顶层键 → `422`）：

```json
{ "seq": 1042, "observed_at": 1765420000, "client_version": "0.1.0" }
```

- `seq` 必填（`0 ≤ seq ≤ 2^62`）；`observed_at`、`client_version`（≤32 字符）可选。

响应 `200`：

```json
{
  "ok": true,
  "device_id": "dev_1a2b3c4d",
  "server_time": 1765420002,
  "next_heartbeat_seconds": 30
}
```

- `server_time` 用于时钟校正：偏差 ≤ 60 秒才写入本地偏移，偏差 > 120 秒直接 `401`（见 §3）。
- `next_heartbeat_seconds` 来自服务端设置 `heartbeat.seconds`（默认 30），仅供参考，不是强制值。
- 心跳只刷新 `last_seen_at` 并清除主动离线标记，不写入任何字段。

错误：`401`（Token/时间戳/nonce）、`403`（`device_mismatch` / `device_disabled`）、
`409`（`duplicate_seq`）、`413`、`422`、`429`、`503`。

### 4.2 批量字段更新（主上报接口）✅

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
      "title": "项目文档"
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
  "accepted_fields": [
    "cpu_percent",
    "memory_percent",
    "memory_used_mb",
    "screen_locked",
    "foreground",
    "network_type",
    "last_user_input_at",
    "uptime_seconds"
  ],
  "rejected_fields": [],
  "received_at": 1765420011
}
```

说明：

- `fields` 最多 64 个键；键名须匹配 `[A-Za-z][A-Za-z0-9_]*`（≤48 字符）。
- `fields` 中出现**未注册**或 `privacy=hidden` 的字段 → 忽略并列入 `rejected_fields`，**不报错**，
  保证旧客户端兼容。
- 出现类型错误或越界值 → 整个请求 `422 invalid_payload`，不做部分写入（事务原子性）。
- `observed_at` 缺省用服务端时间；超前服务端 300 秒以上会被**钳制**为服务端时间（不报错），
  避免「未来时间」污染新鲜度。
- 服务端写入每个字段的最新值，并刷新 `last_seen_at`、清除主动离线标记。
- `foreground` 是唯一的受控结构：只接受 `category`（`work / chat / entertainment / browse / other`）、
  `display_name`（≤ 40 字，拒绝 `\ / : * ? " < > |`）、`title`（≤ 40 字，拒绝 `\ /`、URL、控制字符）。
  服务端二次校验，且不回显原值。
- `null` 表示「客户端无法获取」：落库为 `quality=unavailable`，公开页显示未知，**不回填旧值**。
- `online` 的语义见 §7 备注：设备级在线由 `last_seen_at` / `offline_declared_at` 派生，
  `online` 字段本身不参与判定。
- 键盘计数建议走 §4.4；把 `keyboard_*` 直接塞进本接口也会被接受（它们已注册），
  但会绕过键盘通道的开关与窗口校验，**不推荐**。

错误：`401`、`403`、`409`、`413`、`422`、`429`、`503`。

### 4.3 设备离线声明 ✅

```
POST /api/v1/devices/{device_id}/offline
```

```json
{ "seq": 1100, "reason": "shutdown" }
```

- `reason` ∈ `shutdown | suspend | logout | network | manual`（默认 `shutdown`）。

响应 `200`：

```json
{ "ok": true, "device_id": "dev_1a2b3c4d", "status": "offline" }
```

之后第一次心跳或字段上报会自动恢复在线；离线声明不会删除已上报的字段值。

错误：`401`、`403`、`409`、`413`、`422`、`429`、`503`。

### 4.4 键盘统计（独立子通道，可关闭）✅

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

- schema `extra=forbid`：**不存在可承载字符的字段**，多一个键（例如 `text`）直接 `422`。
- 约束：`60 ≤ window_seconds ≤ 3600`；`last_1m ≤ last_5m ≤ last_15m ≤ total_in_window`；
  各计数上限见 `backend/app/ingest/schemas.py`。
- 默认关闭：`settings.keyboard.enabled=false` 时 `403 keyboard_disabled`；
  `window_seconds > 配置窗口 × 4` 时 `403 keyboard_window_invalid`。
  客户端应把这两种 403 当作「通道关闭，丢弃本条」，**不要**停掉心跳与字段上报。

响应 `201`：

```json
{
  "ok": true,
  "accepted_fields": [
    "keyboard_last_15m",
    "keyboard_last_1m",
    "keyboard_last_5m",
    "keyboard_last_activity_at",
    "keyboard_total_in_window"
  ],
  "received_at": 1765420012
}
```

- 本接口写入 5 个 `keyboard_*` 字段；其中 `keyboard_last_1m` 为 public，其余默认 private。
- 客户端本地算出的 `keyboard_active`（boolean）与 `keyboard_rate_kpm`（float）走
  §4.2 的普通 `fields` 通道，不走本接口（docs/11 §3.5）。

错误：`401`、`403`（含 `keyboard_disabled` / `keyboard_window_invalid`）、`409`、`413`、`422`、`429`、`503`。

### 4.5 旧版兼容（legacy）⬜ 未实现

```
GET /api/v1/set?secret=<SECRET>&status=<int>&app_name=<str>
```

- 规划：仅为兼容 MacroDroid 宏保留，**默认关闭**，需在 `settings` 中显式启用；
  使用专用 legacy Token（同样存哈希），日志中 `secret` 脱敏为 `***`。
- **当前代码没有该路由**，调用返回 `404 not_found`。过渡期请使用 §4.2。

### 4.6 校时 ✅

```
GET /api/v1/devices/{device_id}/server-time
Authorization: Bearer pst_<redacted>
X-Timestamp: 1765420000
X-Nonce: 0123456789abcdef
```

响应 `200`：

```json
{ "ok": true, "device_id": "dev_1a2b3c4d", "server_time": 1765420002 }
```

注意：这是 GET，但**仍然走设备鉴权与防重放**（缺 `X-Timestamp` / `X-Nonce` 一样 `401`）。

错误：`401`、`403`、`429`、`503`。

## 5. 公开查询接口（无需鉴权，只输出 Public 字段）

> 公开查询按客户端 IP 限流（默认 120 次/分钟）；响应带 `ETag` 与
> `Cache-Control: public, max-age=5`，支持 `If-None-Match` → `304`。

### 5.1 总体状态 ✅

```
GET /api/v1/public/presence
```

响应 `200`（合成数据示例）：

```json
{
  "profile": {
    "nickname": "示例昵称",
    "avatar_url": null,
    "avatar_text": "示",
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
      "id": "dev_1a2b3c4d",
      "display_name": "示例设备",
      "kind": "desktop",
      "platform": "windows",
      "online": true,
      "freshness": "fresh",
      "last_seen_at": 1765420011,
      "state": "active",
      "state_label": "正在使用",
      "fields": {
        "cpu_percent": 12.5,
        "foreground": { "category": "work", "display_name": "VS Code", "title": "项目文档" },
        "keyboard_active": true,
        "memory_percent": 61.2,
        "network_type": "wifi",
        "screen_locked": false,
        "uptime_seconds": 86412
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
  "ui": {
    "glass": false,
    "background_image": "",
    "custom_css": "",
    "custom_js": "",
    "footer_text": "",
    "pskreport": { "enabled": false, "title": "PSK Reporter", "note": "", "link": "" },
    "visitor_card": { "enabled": true, "probe_url": "" }
  },
  "updated_at": 1765420011
}
```

注意：

- 顶层**稳定键**为 `profile` / `presence` / `devices` / `timeline` / `theme` / `ui` / `updated_at`
  （隐私模式下为 `privacy_mode` / `theme` / `presence` / `devices` / `timeline` / `ui` / `updated_at`）。
  另有 `page`（公开页刷新/去抖配置），契约与取值见 [12-web-ui.md](12-web-ui.md)
  的「刷新速度与数据去抖」，本文档示例省略该键（见 §5.4）。
  另有 `page`（刷新节拍/去抖），见 §5.4。
- `ui` 是**所有者自填的展示配置**，由管理台「界面」页写入（`PUT /api/v1/admin/settings/ui`）：
  - `glass`：毛玻璃开关；`background_image`：http(s) 背景图（空=用 `theme.background_value`）；
  - `custom_css` / `custom_js`：**原样发布到公开页**的注入内容，各 ≤ 8000 字符；
    它们对所有访客可见，**不得放任何密钥**（写入侧有长度与控制字符校验）；
  - `footer_text`：页脚一行自定义文字（≤ 120 字，空=默认 `© 年份 昵称`）；
  - `pskreport`：PSK Reporter 展示位（`enabled` / `title` / `note` / `link`），关闭时前端不渲染；
  - `visitor_card`：访客 IP 卡（`enabled` / `probe_url` 可选的外部回显服务）。
  > 键名用 `link` 而不是 `url`：公开 payload 有一条「不得出现 `url` 键」的隐私不变量测试
  > （防止误传浏览器 URL），因此所有者填写的公开外链统一叫 `link`。
- `fields` 中**仅包含 `privacy = public` 的字段**；公开页不会出现 `memory_used_mb`、
  `keyboard_last_5m`、`keyboard_last_15m`、`last_user_input_at`、`keyboard_rate_kpm` 等 Private 字段。
- `state_label` 由服务端按 `settings.status_labels["device.<state>"]` 生成，前端**不硬编码状态文案**。
- `presence.tone` ∈ `ok` / `warn` / `busy` / `none`，仅用于配色；
  `presence.level` ∈ `likely_active` / `recently_active` / `no_clear_activity` / `unknown` / `private`。
- `theme` 是白名单导出（`accent`、`accent2`、`background`、`background_value`、`overlay`、
  `card_opacity`），值在写入时已过 CSS 注入校验；访客只能在内置预设里选。
- `foreground.display_name` 与 `foreground.title` 受 `public_options` 开关控制
  （`show_app_name` / `show_window_title`，默认均为 `true`）。
- `freshness`：`fresh` / `stale` / `unknown`，由 `ttl_seconds` 判定；超过
  `stale_multiplier × ttl` 后字段不再输出，显示未知，**绝不用旧值冒充新值**。
- `timeline`：**阶段 3 恒为 `null`**（返回 `null` 而不是 `[]`，避免把「还没做」表达成「没有活动」）。
- 隐私模式开启时响应退化为（**不含 `profile` 与任何设备数据**）：

```json
{
  "privacy_mode": true,
  "theme": {
    "accent": "#7c9cff",
    "accent2": "#a78bfa",
    "background": "gradient",
    "background_value": "linear-gradient(135deg, #0b0d12 0%, #141a2e 45%, #1c1430 100%)",
    "overlay": 0.55,
    "card_opacity": 0.58
  },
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

错误：`429 rate_limited`（带 `Retry-After`）、`500 internal_error`。无需鉴权，但**不是**免限流。

### 5.2 设备列表（公开）✅

```
GET /api/v1/public/devices
```

响应 `200`（同样支持 `ETag` / `304`）：

```json
{
  "devices": [ { "...": "同 5.1 的设备对象" } ],
  "privacy_mode": false,
  "updated_at": 1765420011
}
```

- 仅返回 `visible_public = true` 的设备及其 Public 字段；隐私模式下 `devices` 为 `[]`。
- `privacy_mode` 是布尔值，便于轮询方区分「没有设备」与「隐私模式」。

错误：`429`、`500`。

### 5.2b 版本回报 `GET /api/v1/public/version` ✅

部署后一条 curl 就能确认线上跑的是哪一版、哪个提交：

```json
{
  "ok": true,
  "name": "presence",
  "version": "0.2.0",
  "api": "v1",
  "commit": "53c209a",
  "built_at": "2026-12-12T09:00:00Z"
}
```

- `version` 来自 `app/__init__.py::__version__`（唯一真源，`/openapi.json` 的 `info.version` 同源）；
- `commit` / `built_at` 由镜像构建期注入（`PRESENCE_BUILD_COMMIT` / `PRESENCE_BUILD_TIME`，
  离线部署包会把 `BUILD_INFO` 追加进 `.env`）；源码直跑时为 `null`，**不编造**；
- `/healthz`、`/readyz` 也各带一个 `version` 字段（只含语义版本，不含 commit）。

### 5.2c 访客自述 `GET /api/v1/public/whoami` ✅

公开页「访客 IP 卡」用：只返回**请求者自己**的连入信息。

```json
{
  "ok": true,
  "ip": "203.0.113.9",
  "device": { "type": "mobile", "os": "iOS", "browser": "Safari" },
  "probe_url": ""
}
```

- `ip` 取值顺序：`CF-Connecting-IP` → `X-Forwarded-For` 首段 → 直连地址；非法/取不到为 `null`；
- `device.type` ∈ `desktop` / `mobile` / `tablet` / `bot` / `unknown`，`os` / `browser` 为粗粒度分类；
  只做「你用什么设备在看」的展示，**不采集**版本号、语言、屏幕尺寸，也不落库；
- **不做地理/运营商解析**（`agent.md` §6.1 红线）；
- `probe_url` 是所有者可选配置的外部回显服务（如 `https://api.ip.sb/ip`），由**前端自行请求**，
  后端不替访客访问第三方；为空则只显示服务端看到的 IP。

### 5.3 实时订阅（SSE）⬜ 未实现

```
GET /api/v1/public/stream
Accept: text/event-stream
```

- 目标形态（阶段 4）：事件 `presence` / `device` / `ping` / `privacy`，设备事件节流 ≤ 1 次/5 秒。
- **当前代码没有该路由**，调用返回 `404`；公开页目前用轮询（`GET /public/presence`）。

### 5.4 展示节拍（`page`）不在本规格展开

- 公开响应含 `page` 块（`poll_seconds` / `debounce_enabled` / `debounce_seconds` /
  `debounce_threshold_percent`），隐私模式下同样下发。
- 其来源是设置组 `public_page`（`PUT /api/v1/admin/settings/public_page`），
  字段契约、默认值与前端去抖规则见 [12-web-ui.md](12-web-ui.md)「刷新速度与数据去抖」
  与 [13-admin-console.md](13-admin-console.md) §2.2。
- 本文档 §5.1 示例为突出隐私白名单而省略该键；实际响应**始终包含** `page`。

## 6. 管理接口（需管理员鉴权）

> 表内路径省略 `/api/v1` 前缀；完整路径为 `/api/v1/admin/...`。
> 阶段 3 已实现子集见下表 ✅ 列；❌ 为阶段 4+ 范围（见 docs/13 §6）。
> 管理接口当前**没有单独的限流**（依赖反代 / Cloudflare Access），也不返回 `403` 或 `409`：
> Token 错误统一 `401 admin_unauthorized`。

| 方法 | 路径 | 说明 | 阶段 3 |
|---|---|---|---|
| GET | `/admin/session` | 会话/能力探测 | ✅ |
| GET | `/admin/devices` | 设备列表（含 Token 前缀，不含明文/哈希） | ✅ |
| POST | `/admin/devices` | 创建设备，返回一次性明文 Token | ✅ |
| PATCH | `/admin/devices/{id}` | 修改展示名、排序、启用/公开开关 | ✅ |
| DELETE | `/admin/devices/{id}` | 删除设备（级联数据） | ❌ |
| GET | `/admin/devices/{id}/tokens` | Token 列表（前缀/时间，不含明文） | ✅ |
| POST | `/admin/devices/{id}/tokens` | 生成新 Token（旧 Token 继续有效） | ✅ |
| POST | `/admin/tokens/{token_id}/revoke` | 撤销 Token（幂等） | ✅ |
| GET | `/admin/fields` | 字段 registry（含 `hidden` 停用字段） | ✅ |
| POST | `/admin/fields` | 新增自定义字段 | ❌ |
| PATCH | `/admin/fields/{key}` | 改标签/隐私/ttl/最小间隔（不能改 key 与类型） | ✅ |
| DELETE | `/admin/fields/{key}` | 删除自定义字段（内置字段返回 400） | ✅ |
| GET | `/admin/settings` | 读取全部可热更新设置（与默认值合并） | ✅ |
| PUT | `/admin/settings/{key}` | 更新设置（严格 schema 校验） | ✅ |
| GET | `/admin/presence` | 当前手动/自动状态与隐私模式 | ✅ |
| PUT | `/admin/presence/manual` | 设置手动覆盖 | ✅ |
| DELETE | `/admin/presence/manual` | 取消手动覆盖 | ✅ |
| POST | `/admin/controls/privacy-mode` | 开启/关闭隐私模式 | ✅ |
| POST | `/admin/controls/pause-reporting` | 一键停止/恢复所有上报 | ✅ |
| POST | `/admin/controls/hide-all` | 一键隐藏所有设备 | ❌ |
| POST | `/admin/session` | 密码登录换取会话 Token | ❌ 阶段 4 |
| GET | `/admin/audit` | 审计日志 | ❌ |
| POST | `/admin/data/export` | 导出数据 | ❌ |
| POST | `/admin/data/purge` | 清空历史 | ❌ |

管理接口通用错误：`401 admin_unauthorized`、`503 unavailable`（未配置管理员 Token）、
`400 invalid_request`、`404 not_found`、`413 payload_too_large`、`422 invalid_payload`、
`500 internal_error`。

### 6.1 管理会话与能力探测 ✅（阶段 4 登录目标 ⬜）

```
GET /api/v1/admin/session
Authorization: Bearer <admin token>
```

响应 `200`：

```json
{
  "ok": true,
  "stage": 3,
  "server_time": 1765420011,
  "device_count": 2,
  "privacy_mode": false,
  "capabilities": [
    "devices",
    "tokens",
    "settings",
    "presence",
    "controls",
    "manual",
    "public_options"
  ]
}
```

- 管理台用它同时做两件事：校验 Token；探测服务端能力（缺哪个能力就隐藏对应面板）。
- 错误：`401`、`503`。

阶段 4 目标形态（**未实现**）：

```
POST /api/v1/admin/session
{ "password": "******" }
→ { "token": "pad_...", "expires_at": 1765463211 }
```

有效期默认 12 小时，密码错误限流；路由与请求头形状保持不变，只替换 Token 来源。

### 6.2 设备管理 ✅

#### GET `/admin/devices`

响应 `200`：

```json
{
  "devices": [
    {
      "id": "dev_1a2b3c4d",
      "slug": "example-device",
      "display_name": "示例设备",
      "kind": "desktop",
      "platform": "windows",
      "enabled": true,
      "visible_public": true,
      "sort_order": 0,
      "created_at": 1765420000,
      "last_seen_at": 1765420011,
      "tokens": [
        {
          "id": "tok_example0000",
          "prefix": "pst_AbCd",
          "created_at": 1765420000,
          "revoked_at": null,
          "expires_at": null,
          "last_used_at": 1765420011
        }
      ]
    }
  ]
}
```

- 列表**绝不返回** Token 明文或哈希，只有 8 位前缀与时间字段。
- 按 `sort_order`、`id` 排序。

错误：`401`、`503`。

#### POST `/admin/devices`（201）

请求（`extra=forbid`）：

```json
{
  "slug": "example-device",
  "display_name": "示例设备",
  "kind": "desktop",
  "platform": "windows",
  "sort_order": 0
}
```

| 字段 | 约束 |
|---|---|
| `slug` | `^[a-z0-9][a-z0-9-]*$`，1–64 字符，全局唯一 |
| `display_name` | 1–80 字符 |
| `kind` | `phone / desktop / laptop / other / watch`（默认 `other`） |
| `platform` | `windows / linux / android / ios / macos / legacy / other`（默认 `other`） |
| `sort_order` | 0–10000（默认 0） |

响应 `201`：`{"device": { ...同列表对象... }, "token": "pst_<仅此一次可见>"}`。

- `device.id` 由服务端生成（`dev_` + 8 位十六进制）；同时自动签发一个 Token。
- `slug` 重复 → `400 invalid_request`（`slug 已存在`）。
- 错误：`400`、`401`、`413`、`422`、`503`。

#### PATCH `/admin/devices/{device_id}`

请求（全部可选，`extra=forbid`）：

```json
{ "display_name": "示例设备（改名）", "enabled": true, "visible_public": false, "sort_order": 2 }
```

- 允许修改：`display_name`（1–80）、`enabled`、`visible_public`、`sort_order`（0–10000）。
- **不允许**改 `slug` / `kind` / `platform`（传了 → `422`）。

响应 `200`：`{"device": { ... }}`（结构同列表对象）。

错误：`401`、`404 not_found`（设备不存在）、`413`、`422`、`503`。

### 6.3 Token 管理 ✅

#### GET `/admin/devices/{device_id}/tokens`

响应 `200`：

```json
{
  "tokens": [
    {
      "id": "tok_example0000",
      "prefix": "pst_AbCd",
      "created_at": 1765420000,
      "revoked_at": null,
      "expires_at": null,
      "last_used_at": 1765420011
    }
  ]
}
```

错误：`401`、`404`（设备不存在）、`503`。

#### POST `/admin/devices/{device_id}/tokens`（201）

无请求体。响应 `201`：

```json
{
  "token": "pst_<仅此一次可见>",
  "token_id": "tok_example0001",
  "prefix": "pst_EfGh",
  "created_at": 1765420011
}
```

- 生成新 Token，旧 Token **保持有效**直到被撤销（便于轮换）。
- 错误：`401`、`404`、`503`。

#### POST `/admin/tokens/{token_id}/revoke`

无请求体。响应 `200`：

```json
{ "ok": true, "token_id": "tok_example0001", "revoked_at": 1765420012 }
```

- 幂等：已撤销的 Token 再次撤销不改变 `revoked_at`，仍返回 `200`。
- 撤销后该 Token 的所有上报立即 `401 token_revoked`。
- 错误：`401`、`404`（Token 不存在）、`503`。

### 6.4 字段 registry 管理 ✅

#### GET `/admin/fields`

响应 `200`：

```json
{
  "fields": [
    {
      "key": "battery_percent",
      "label": "电量",
      "value_type": "percentage",
      "unit": "%",
      "icon": "battery",
      "privacy": "public",
      "enum_values": null,
      "ttl_seconds": 300,
      "min_interval_seconds": 60,
      "builtin": true
    }
  ]
}
```

- 列出**全部可接收键**（含 `privacy=hidden` 的停用字段与自定义字段），按 `key` 排序。
- 这是客户端获取字段 registry 的**唯一入口**（不提供公开 registry）。
- 完整 22 个内置键见 §7。
- 错误：`401`、`503`。

#### PATCH `/admin/fields/{key}`

请求（全部可选，`extra=forbid`）：

```json
{ "label": "电源模式", "privacy": "private", "ttl_seconds": 600, "min_interval_seconds": 30 }
```

| 字段 | 约束 |
|---|---|
| `label` | 1–64 字符 |
| `privacy` | `public / private / hidden`（`hidden` = 停用，上报被拒收） |
| `ttl_seconds` | 5–86400 |
| `min_interval_seconds` | 1–3600 |

- **不允许**改 `key` / `value_type` / `enum_values`（传了 → `422`）。
- `key` 非法（不匹配 `[A-Za-z][A-Za-z0-9_]{0,47}`）→ `400`；不存在 → `404`。

响应 `200`：`{"ok": true, "field": { ...更新后的字段对象... }}`。

错误：`400`、`401`、`404`、`413`、`422`、`503`。

#### DELETE `/admin/fields/{key}`

- 只允许删除**自定义字段**（`builtin=false`）；内置字段返回
  `400 invalid_request`（`内置字段不支持删除，请改为停用（privacy=hidden）`）。
- 删除时一并清除 `device_fields` 中该键的历史取值。

响应 `200`：

```json
{ "ok": true, "key": "room_temp", "removed_values": 3 }
```

错误：`400`、`401`、`404`、`503`。

### 6.5 设置 ✅

#### GET `/admin/settings`

响应 `200`：`{"settings": { ...全部设置组... }}`

- 返回**代码默认值与数据库覆盖合并后**的完整设置。
- 设置组：`profile`、`theme`、`ui`、`public_page`、`status_labels`、`thresholds`、`retention`、
  `keyboard`、`public_options`、`heartbeat`（默认值见 `backend/app/db/seed.py::DEFAULT_SETTINGS`）。
  `public_page` 的字段语义见 §5.4 与 [13-admin-console.md](13-admin-console.md) §2.2。
  - `ui`（公开页外观）：`glass` / `background_image` / `custom_css` / `custom_js` / `footer_text` /
    `pskreport{enabled,title,note,link}` / `visitor_card{enabled,probe_url}`；
    字符串上限：`custom_css`、`custom_js` ≤ 8000 字符（允许换行），`footer_text` ≤ 120，
    外链字段必须是 http(s)；整组请求体 ≤ 32 KB，未知子键一律 422。
  - `public_page`（刷新节拍）：`poll_seconds` / `debounce_enabled` / `debounce_seconds` /
    `debounce_threshold_percent`。
- 错误：`401`、`503`。

#### PUT `/admin/settings/{key}`

请求：

```json
{ "value": { "seconds": 45 } }
```

- `value` 必须是对象；未知子键 → `422`；未知设置组 → `404`。
- **部分更新语义**：只提交要改的键；未提交的键在读取时**回落到代码默认值**（不是保留上一次的
  自定义值）。要保留旧值请把整组一起提交。
- 类型/范围：布尔严格 `true/false`；整数 0–10,000,000；浮点 0–1；
  字符串做长度校验（一般 ≤400 字符，可空字段 ≤200；超长直接 `422`，不静默截断），拒绝控制字符；
  `value` JSON 超过 8192 字节 → `422`。
- `theme` 额外校验：`accent`/`accent2` 必须十六进制颜色；`background` ∈ `gradient/color/image/none`；
  `background_value` 只允许受控渐变、十六进制/rgb/hsl 颜色或 http(s) 图片地址。
- `profile.avatar_url` 必须是 http(s) URL。

响应 `200`：`{"ok": true, "key": "heartbeat", "value": {"seconds": 45}}`。

错误：`401`、`404`、`413`、`422`、`503`。

### 6.6 状态查询与手动覆盖 ✅

#### GET `/admin/presence`

响应 `200`：

```json
{
  "manual": { "status": "busy", "note": "示例备注", "until": 1765420611 },
  "auto_status": "likely_active",
  "auto_computed_at": 1765420011,
  "privacy_mode": false
}
```

- 无手动覆盖时 `manual` 为 `null`；无状态行时 `auto_status="unknown"`、`auto_computed_at=0`。
- 错误：`401`、`503`。

#### PUT `/admin/presence/manual`

请求（`extra=forbid`）：

```json
{ "status": "busy", "note": "示例备注", "until": 1765420611 }
```

| 字段 | 约束 |
|---|---|
| `status` | `available / busy / resting / later / do_not_disturb`（必填） |
| `note` | 可选，≤80 字符，拒绝控制字符 |
| `until` | 可选，Unix 秒（≥0）；过期后自动回落到自动状态 |

响应 `200`：`{"ok": true}`。

错误：`401`、`413`、`422`、`503`。

#### DELETE `/admin/presence/manual`

响应 `200`：`{"ok": true}`（清除 `manual_status` / `manual_note` / `manual_until`）。

错误：`401`、`503`。

### 6.7 一键控制 ✅

#### POST `/admin/controls/privacy-mode`

```json
{ "enabled": true }
```

响应 `200`：

```json
{ "ok": true, "privacy_mode": true }
```

- 开启后公开查询退化为 §5.1 的隐私模式结构（不含任何设备数据与个人资料）。

错误：`401`、`413`、`422`、`503`。

#### POST `/admin/controls/pause-reporting`

```json
{ "enabled": true }
```

响应 `200`：

```json
{ "ok": true, "paused": true, "devices": 2 }
```

- 语义是**暂停**：`enabled=true` → 把所有设备 `enabled` 置 `false`，上报立即 `403 device_disabled`；
  `enabled=false` → 恢复上报。
- **注意**：恢复会把**所有**设备置为 `enabled=true`，包括此前被单独停用的设备。
  若需要精细控制，请用 `PATCH /admin/devices/{id}` 逐个恢复。
- 错误：`401`、`413`、`422`、`503`。

### 6.8 未实现的管理接口 ⬜

以下接口只在文档中规划，当前**没有路由**（调用返回 `404`）：`DELETE /admin/devices/{id}`、
`POST /admin/fields`、`POST /admin/controls/hide-all`、`GET /admin/audit`、
`POST /admin/data/export`、`POST /admin/data/purge`、`POST /admin/session`（密码登录）。

## 7. 字段 registry（22 个内置键）

### 7.1 获取方式

- 唯一入口：`GET /api/v1/admin/fields`（管理员 Bearer），响应结构见 §6.4。
- 权威定义：`backend/app/db/seed.py::BUILTIN_FIELDS`（**唯一事实来源**，本表按其顺序与取值生成）。
- 取值范围：`backend/app/ingest/values.py::RANGES` 与各类型的解析规则。
- 枚举：`backend/app/db/seed.py::FIELD_ENUMS`。
- 不存在公开的字段注册表接口（registry 含隐私级别与停用字段，不对外暴露）。

### 7.2 完整字段表（22 个）

| # | key | 名称 | 类型 | 隐私 | ttl | 最小间隔 | 取值约束 |
|---|---|---|---|---|---|---|---|
| 1 | `online` | 在线 | boolean | public | 180 | 15 | 严格布尔；设备级在线实际由 `last_seen_at` 派生（见 7.4） |
| 2 | `cpu_percent` | CPU | percentage | public | 120 | 15 | 0–100，单位 `%` |
| 3 | `memory_percent` | 内存 | percentage | public | 120 | 15 | 0–100，单位 `%` |
| 4 | `memory_used_mb` | 已用内存 | integer | private | 120 | 30 | 0–10,000,000 的整数，单位 `MB` |
| 5 | `disk_percent` | 磁盘 | percentage | private | 300 | 60 | 0–100，单位 `%` |
| 6 | `battery_percent` | 电量 | percentage | public | 300 | 60 | 0–100，单位 `%` |
| 7 | `charging` | 充电中 | boolean | public | 300 | 60 | 严格布尔 |
| 8 | `power_mode` | 电源模式 | enum | public | 300 | 60 | `performance` / `balanced` / `power-saver`；拿不到用 `null` |
| 9 | `screen_locked` | 屏幕锁定 | boolean | public | 120 | 15 | 严格布尔 |
| 10 | `screen_on` | 屏幕点亮 | boolean | public | 120 | 15 | 严格布尔 |
| 11 | `foreground` | 前台应用 | structured | public | 120 | 15 | 仅 `category`（`work/chat/entertainment/browse/other`）、`display_name`（≤40，拒绝 `\ / : * ? " < > \|`）、`title`（≤40，拒绝 `\ /`、URL、控制字符） |
| 12 | `network_type` | 网络类型 | enum | public | 300 | 60 | `wifi` / `wired` / `mobile` / `none` / `unknown` |
| 13 | `last_user_input_at` | 最近输入时间 | timestamp | private | 120 | 15 | 整数时间戳；`0 ≤ v ≤ 服务端时间+300` |
| 14 | `uptime_seconds` | 运行时长 | duration | public | 300 | 60 | 0–4,000,000,000 的整数，单位 `s` |
| 15 | `keyboard_total_in_window` | 键盘计数（窗口内） | integer | private | 120 | 30 | 0–10,000,000 的整数 |
| 16 | `keyboard_last_1m` | 键盘（1 分钟） | integer | public | 120 | 15 | 0–100,000 的整数 |
| 17 | `keyboard_last_5m` | 键盘（5 分钟） | integer | private | 120 | 15 | 0–500,000 的整数 |
| 18 | `keyboard_last_15m` | 键盘（15 分钟） | integer | private | 120 | 15 | 0–1,500,000 的整数 |
| 19 | `keyboard_last_activity_at` | 键盘最近活动 | timestamp | private | 120 | 15 | 整数时间戳；`0 ≤ v ≤ 服务端时间+300` |
| 20 | `keyboard_active` | 键盘活跃 | boolean | public | 120 | 15 | 严格布尔（客户端本地按阈值判定） |
| 21 | `keyboard_rate_kpm` | 键盘速率 | float | private | 120 | 15 | 0–100,000，单位 `次/分` |
| 22 | `keyboard_avg_kpm` | 平均敲击速度 | float | private | 120 | 60 | 0–100,000，单位 `次/分`；客户端**每 60 秒采样一次**再结算 |

### 7.3 类型语义

| `value_type` | 接受的值 | 说明 |
|---|---|---|
| `boolean` | `true` / `false` | 字符串 `"true"` 会被 `422` 拒绝 |
| `percentage` / `float` | 整数或浮点数（`bool` 不算数字） | 受 §7.2 范围约束 |
| `integer` / `duration` | 整数（浮点、`bool` 一律拒绝） | 受范围约束 |
| `timestamp` | Unix 秒整数 | 不能为负，不能超过服务端时间 +300 秒 |
| `enum` | 枚举内的字符串 | 不在枚举内 → `422` |
| `structured` | 仅 `foreground` 对象 | 多余子键 → `422` |
| `string`（仅自定义字段） | ≤64 字符、无控制字符 | 内置字段当前没有 string 类型 |

`null`（任意类型）→ `quality=unavailable`，公开页不输出该字段，**不回填旧值**。

### 7.4 备注与已知不一致

- **`online`**：registry 注册为 public（ttl 180s），Linux 客户端目前会按「本机是否有 up 的网卡」上报它；
  但服务端设备级 `online` 由 `last_seen_at` / `offline_declared_at` 派生
  （`backend/app/analysis/engine.py::is_offline`），`online` 字段值不参与活动判定。
  若客户端上报了该字段，它也可能出现在公开 `fields` 里，与设备级 `online` 并存。
  后续建议统一为「客户端不上报 `online`」；本轮只记录，不改服务端。
- **Android 预留字段**：`screen_unlocked`、`battery_health` 出现在 `docs/14` 的规划里，
  **但未在 `BUILTIN_FIELDS` 注册**；上报会进 `rejected_fields`。实现 Android 前需先在服务端注册。
- **`quality=approximate`**：`docs/14` 提到 Android 的「近似」质量，但服务端 `quality`
  只有 `ok` / `unavailable`；近似只能是客户端本地日志概念。
- **键盘计数键**：`keyboard_*` 已注册，因此通过 `/fields` 直接上报也会被接受（绕过键盘通道开关）。
  约定仍走 §4.4；`keyboard_active` / `keyboard_rate_kpm` 按 docs/11 §3.5 走 `/fields`。
- **`gpu_percent`** 已于上一轮移除：不在 registry、不在 seed；启动时会把库里残留的内置
  `gpu_percent` 字段连同取值清理掉。

## 8. 健康检查 ✅

```
GET /healthz   → 200 {"status": "ok"}                 （存活，不查库）
GET /readyz    → 200 {"status": "ok", "db": "ok"}     （就绪，执行 SELECT 1）
```

- `/readyz` 存储不可用时返回 `503`，响应体为 `{"status": "unavailable", "db": "error"}`
  （**注意**：这是健康检查专用结构，不是 §1 的统一错误结构）。
- 部署上仅在容器网络内可达，OpenResty 不对外暴露这两个路径。
- 其他方法/未知路径：`405 method_not_allowed` / `404 not_found`（统一错误结构）。

## 9. 限流策略（默认值，可配）✅

进程内滑动窗口（无 Redis，单进程有效）；超限返回 `429`，响应头带 `Retry-After`（秒）。
错误体**不含** `retry_after` 字段，客户端应读响应头。

| 范围 | 默认限制 | 环境变量 |
|---|---|---|
| 设备上报（按 `device_id`） | 60 次/分钟 | `PRESENCE_INGEST_RATE_TIMES` / `_SECONDS` |
| 公开查询（按客户端 IP） | 120 次/分钟 | `PRESENCE_PUBLIC_RATE_TIMES` / `_SECONDS` |
| 管理接口 | **未限流** | —（依赖反代 / Cloudflare Access） |

- 限流在鉴权**之前**执行；被限流的请求不会写库。
- 没有「突发 20」的令牌桶设计，实现是纯滑动窗口；如需突发额度需另行提出（改实现要先经所有者确认）。

## 10. 版本策略

- 路径版本 `/api/v1`；破坏性变更才升 `v2`。
- 新增字段/端点/响应键为向后兼容；客户端须忽略未知响应字段。
- 旧客户端通过 `client_version` 上报；`426 Upgrade Required` 目前**未实现**（仅保留策略）。
- 客户端接入契约见 [clients/README.md](clients/README.md)。

## 11. 待确认决策

- P1：公开 SSE 是否需要限制并发连接数（建议每 IP ≤ 5）？
- P2：管理员认证用单密码还是 OIDC/Cloudflare Access？（建议 MVP 用单密码 + Cloudflare Access 叠加保护）
- P3：`legacy /set` 在 MVP 是否必须做？（建议做，且默认关闭）
- D11 复述：是否启用 HMAC 签名（建议 MVP 不启用，后续增强；当前未实现）。
- P4：`pause-reporting` 恢复时是否应保留此前单独停用的设备状态？（当前实现会全部启用，见 §6.7）

## 12. 变更记录

| 日期 | 变更 | 原因 |
|---|---|---|
| 2026-12-11 | §2 增补管理接口临时鉴权方案（`PRESENCE_ADMIN_TOKEN`，阶段 4 换会话登录） | 实现与 §6.1 密码登录的差异，PROGRESS B1 |
| 2026-12-11 | §4.1 补充 `server_time` 的校时语义 | 与 `record_heartbeat` 实际返回对齐 |
| 2026-12-11 | §4.2 示例移除嵌套 `keyboard`，补充 `null`（unavailable）语义 | `online` 由心跳推导；键盘走 §4.4 独立通道 |
| 2026-12-11 | §5.1 响应补 `state_label`、`presence.tone`、顶层 `theme`、`profile.avatar_text`；`timeline` 改为阶段 3 恒 `null` | 与 `build_public_payload` 对齐，PROGRESS B3 |
| 2026-12-11 | §5.2 补公开设备列表的实际响应结构 | 原文只有描述 |
| 2026-12-11 | §6 表格增加「阶段 3」列，标注已实现子集；§6.1 标注阶段 4 未实现 | 避免把规划接口当成可用接口 |
| 2026-12-11 | §8 限流改为实际实现（滑动窗口，无突发额度），补环境变量 | 与 `app/auth/ratelimit.py` 对齐 |
| 2026-12-11 | §1 错误示例改为中文且不回显字段原值 | 与 `app/errors.py`、docs/08 §4 对齐 |
| 2026-12-11 | `foreground.title`（清洗后 ≤40 字）纳入受控结构与 `public_options.show_window_title`；`show_app_name`/`show_window_title` 默认改 `true` | 所有者 2026-12-11 决定公开清洗后的窗口标题 |
| 2026-12-12 | **按实现全量复核并补全**：新增 §4.6 `server-time`、§6.1 `session`、§6.2–6.7 每个管理端点的请求/响应/错误码、§7 完整 22 字段表、§5.3/§6.8 未实现清单 | 原文缺端点细节与字段表；用代码与测试核对，避免规划当现状 |
| 2026-12-12 | §4.1 恢复 `next_heartbeat_seconds`（来自 `heartbeat.seconds`），纠正 12-11 的「已移除」记录 | 路由实际返回该键（`routes_ingest.py`），测试也断言 30 |
| 2026-12-12 | §4.4 明确键盘通道响应与两个 403 码；§4.2 说明 `keyboard_*` 直接上报也会被接受 | 与 `routes_ingest.py`、`schemas.py` 对齐 |
| 2026-12-12 | §5.1/§5.2 标注顶层稳定键；§5.4 指向 docs/12 的展示节拍 `page` 与设置组 `public_page` | 保持与公开响应一致，同时不在本规格重复前端去抖细节 |
| 2026-12-12 | §7.4 记录 `online`、Android `screen_unlocked`/`battery_health`、`quality=approximate` 等未注册/未实现不一致 | 只记录不修改服务端，交主代理决定 |
| 2026-12-12 | §2 修正设备上报鉴权顺序与 `server-time` 也需防重放头；§9 管理接口未限流 | 与 `deps.py`、`replay.py` 对齐 |

### 7.5 在线状态文案规则（`status_rules`，2026-12-12 新增）

设备卡片上的「状态文字」可以被所有者自定义：按规则匹配某个数值字段，命中的第一条把文案替换掉。

```jsonc
// settings.status_rules（PUT /api/v1/admin/settings/status_rules，整组替换）
{
  "enabled": true,
  "rules": [
    { "field": "keyboard_avg_kpm", "op": ">=", "value": 120, "text": "奋笔疾书",  "tone": "ok"   },
    { "field": "keyboard_avg_kpm", "op": "<",  "value": 10,  "text": "干不动一点", "tone": "warn" }
  ]
}
```

| 约束 | 说明 |
|---|---|
| 条数 | ≤ 10，**按数组顺序匹配，首个命中生效** |
| `field` | `keyboard_avg_kpm`、`keyboard_rate_kpm`、`keyboard_last_1m`、`cpu_percent`、`memory_percent`、`battery_percent`、`disk_percent`、`uptime_seconds` |
| `op` | `>`、`>=`、`<`、`<=`、`==`、`!=` |
| `value` | 数字，0–10,000,000 |
| `text` | 1–40 字符，不含控制字符 |
| `tone` | `ok` / `warn` / `busy` / `none`（仅用于配色提示） |

语义与边界：

- **只替换文案**：设备对象的 `state` 仍由活动判定算出（决定配色与语义），规则只改 `state_label`；
- **只用新鲜证据**：字段超过 TTL（或 quality 不是 `ok`）时不参与匹配，避免用过期值编故事；
- **可以使用 private 字段**：规则在服务端用原始值判定，不受公开字段白名单限制
  （例如 `keyboard_avg_kpm` 是 private，但公开页仍会显示它触发的「奋笔疾书」）；
- 没有任何规则命中时回退到 `status_labels["device.<state>"]`。
