# 客户端接入契约（Windows / Linux / Android）

> 本文件是**所有设备接入口的唯一权威契约**。Windows 客户端（`clients/windows/`）、
> Linux 客户端（`clients/linux/`）与未来 Android 客户端（`clients/android/`）都按本文件接入；
> 各端的实现差异只允许出现在「采集什么」（字段子集）与「怎么调度」，**不允许**在
> 鉴权头、`seq` 语义、上报端点、字段注册表、`null` 语义上各自发明一套。
>
> 实现事实来源（按优先级）：`backend/app/api/routes_ingest.py`、`backend/app/api/deps.py`、
> `backend/app/ingest/schemas.py`、`backend/app/auth/replay.py`、`backend/app/db/seed.py`。
> 本文件与代码冲突时以代码为准，并回头修正本文件与 [05-api-spec.md](../05-api-spec.md)。

## 1. 适用范围与阅读顺序

| 读者 | 先读 | 再读 |
|---|---|---|
| 新写一个客户端 | 本文件 §2–§9 | [06-client-protocol.md](../06-client-protocol.md)（本地队列与调度细节） |
| 改服务端上报逻辑 | 本文件 §4–§7 | [05-api-spec.md](../05-api-spec.md) §4、`backend/tests/test_client_contract.py` |
| 实现 Android | [android.md](android.md) | 本文件 §2–§9、[14-mobile-reserved.md](../14-mobile-reserved.md) |
| 审查隐私 | 本文件 §10 | [08-privacy-security.md](../08-privacy-security.md) |

一句话：**客户端只做「采集 → 本地脱敏聚合 → 按契约上报」，不做状态判定、不做公开过滤。**

## 2. 设备注册与平台标识

### 2.1 平台取值（服务端权威枚举）

`POST /api/v1/admin/devices` 的 `platform` 字段是 `Literal`，**精确取值**为：

```
windows | linux | android | ios | macos | legacy | other
```

（`backend/app/api/routes_admin.py::DeviceCreate.platform`。默认值 `other`。）

同接口的 `kind` 取值为：`phone | desktop | laptop | other | watch`（默认 `other`）。

- Windows 客户端：`kind: "desktop" | "laptop"`，`platform: "windows"`。
- Linux 客户端：`kind: "desktop" | "laptop"`，`platform: "linux"`。
- Android 客户端：`kind: "phone"`，`platform: "android"`。
- **`wearos` 目前不在枚举内**：`agent.md` 阶段 6 的 Wear OS 目标需要先扩展
  `DeviceCreate.platform`（属后端变更，不在本轮范围）。当前传 `wearos` 会得到 `422`。
- `legacy` 只给旧版 MacroDroid 宏保留（`GET /api/v1/set` **当前未实现**，见 §13）。

### 2.2 注册流程（只有管理员能做）

设备由管理员在管理台或管理 API 创建，客户端不自行注册：

```http
POST /api/v1/admin/devices
Authorization: Bearer <admin token>
Content-Type: application/json

{ "slug": "example-desktop", "display_name": "示例设备", "kind": "desktop", "platform": "windows" }
```

响应 `201`（Token 明文**只在此刻返回一次**）：

```json
{
  "device": {
    "id": "dev_1a2b3c4d",
    "slug": "example-desktop",
    "display_name": "示例设备",
    "kind": "desktop",
    "platform": "windows",
    "enabled": true,
    "visible_public": true,
    "sort_order": 0,
    "created_at": 1765420000,
    "last_seen_at": null,
    "tokens": [
      { "id": "tok_example0000", "prefix": "pst_AbCd", "created_at": 1765420000,
        "revoked_at": null, "expires_at": null, "last_used_at": null }
    ]
  },
  "token": "pst_<仅此一次可见的明文>"
}
```

约定：

- `device_id` 形如 `dev_` + 8 位十六进制，由服务端生成；客户端只使用、不构造。
- `slug` 为小写字母/数字/连字符（`^[a-z0-9][a-z0-9-]*$`，1–64 字符），全局唯一；重复返回 `400`。
- 一个设备可持有多个 Token（轮换用），旧 Token 在撤销前**仍然有效**。
- 设备停用（`enabled=false`，含「一键停止上报」）后，上报返回 `403 device_disabled`；
  重新启用后客户端应能自行恢复（按 §9 退避探测）。

### 2.3 Token 的存放

| 平台 | 存放位置 | 禁止 |
|---|---|---|
| Windows | Credential Manager（目标名 `presence:<device_id>`） | 写入 `config.yaml`、源码、日志 |
| Linux | Secret Service / 权限 `0600` 的凭据文件 | 写入配置、`argv`、systemd unit 明文 |
| Android | Android Keystore（加密后存 DataStore） | 写入 SharedPreferences 明文、日志、崩溃上报 |

服务端只保存 Token 的 SHA-256 哈希与前 8 位前缀；错误响应不区分「不存在 / 已撤销 / 已过期」。
文档、示例、测试一律使用**合成 Token**（形如 `pst_<redacted>`），不得出现真实值。

## 3. 传输、鉴权头与防重放

### 3.1 公共请求头（四个上报端点 + `server-time` 全部必带）

| Header | 必填 | 取值/约束 |
|---|---|---|
| `Authorization` | 是 | `Bearer pst_...`（设备 Token，只能写自己的 `device_id`） |
| `X-Timestamp` | 是 | 客户端 Unix 秒（整数）；与服务端时间相差 **≤ 120 秒**，否则 `401 timestamp_out_of_window` |
| `X-Nonce` | 是 | **16–64 位十六进制**（`^[0-9a-fA-F]{16,64}$`），同一设备 60 秒内不得重复 |
| `Content-Type` | 是（有请求体时） | `application/json; charset=utf-8` |
| `User-Agent` | 建议 | `presence-client/<版本>`，便于运维识别，不得含主机名 |
| `X-Signature` | 否 | **当前服务端未实现 HMAC 校验**；发送会被忽略。属预留能力（docs/05 D11），不要依赖 |

响应头包含 `X-Request-Id`（与错误体 `error.request_id` 相同），报障时提供该值即可，**不要**提供 Token。

### 3.2 `seq` 幂等（三端同一语义）

- `seq` 是**每设备全局单调递增**的整数（`0 ≤ seq ≤ 2^62`），持久化在客户端本地队列。
- 服务端以 `(device_id, seq)` 为唯一键去重；重复到达返回 `409 duplicate_seq`，
  **客户端必须把它当作成功**（删除队列项），不得重试或告警。
- 同一设备的**所有通道共用一个 seq 序列**：心跳、字段、离线、键盘各自消耗新 seq，
  **不要**让两个请求复用同一个 seq（后到的会 409，等于丢数据）。
- 进程重启后从 `max(已发送 seq) + 1` 继续；不要从 0 重来（会与历史冲突）。
- 服务端重启不丢失去重记录（落库 `ingest_log`），所以「本地以为没发出去、实际已成功」的
  补传也会安全返回 409。

### 3.3 时钟

- 每次心跳/字段响应的 `server_time` 可用于校时：`offset = server_time - local_time`。
- `|offset| > 60` 秒时，客户端在后续 `observed_at` 上加偏移；`|offset| > 120` 秒时
  应**暂停上报**并等待系统时钟同步（否则会被防重放直接 `401`）。
  参考实现：`clients/core/presence_client_core/uploader.py::Clock`。

### 3.4 请求体上限

- 请求体上限 **16 KB**（`PRESENCE_MAX_BODY_BYTES`，默认 16384）。超限直接 `413 payload_too_large`，
  且**不会**进入业务处理。批量字段请合并、截断长文本，不要堆到上限边缘。

## 4. 四个上报端点

所有路径省略 Base URL（`https://<域名>/api/v1`）。响应均为 JSON；错误结构见 §8。

| 方法 | 路径 | 成功码 | 用途 |
|---|---|---|---|
| POST | `/devices/{device_id}/heartbeat` | 200 | 心跳/在线证明 |
| POST | `/devices/{device_id}/fields` | 201 | 批量字段（主通道） |
| POST | `/devices/{device_id}/offline` | 200 | 主动声明离线（关机/休眠/退出） |
| POST | `/devices/{device_id}/keyboard` | 201 | 键盘聚合计数（默认关闭的独立通道） |
| GET | `/devices/{device_id}/server-time` | 200 | 校时（同样要带 §3.1 头） |

### 4.1 心跳

```json
{ "seq": 1042, "observed_at": 1765420000, "client_version": "0.1.0" }
```

- `seq` 必填；`observed_at`、`client_version`（≤32 字符）可选。顶层多任何键 → `422`。
- 响应 `200`：

```json
{ "ok": true, "device_id": "dev_1a2b3c4d", "server_time": 1765420002, "next_heartbeat_seconds": 30 }
```

- `next_heartbeat_seconds` 来自服务端设置 `heartbeat.seconds`（默认 30），客户端可参考，
  但**不是强制值**；心跳会清空「主动离线」标记。
- 心跳不写入任何字段，只刷新 `last_seen_at`。

### 4.2 批量字段（主通道）

```json
{
  "seq": 1043,
  "observed_at": 1765420010,
  "fields": {
    "cpu_percent": 12.5,
    "memory_percent": 61.2,
    "screen_locked": false,
    "network_type": "wired",
    "uptime_seconds": 86412,
    "foreground": { "category": "work", "display_name": "示例应用" }
  }
}
```

响应 `201`：

```json
{
  "ok": true,
  "accepted_fields": ["cpu_percent", "memory_percent", "screen_locked", "network_type", "uptime_seconds", "foreground"],
  "rejected_fields": [],
  "received_at": 1765420011
}
```

规则（与 `backend/app/ingest/service.py` 一致）：

- `fields` 最多 64 个键；键名须匹配 `[A-Za-z][A-Za-z0-9_]*`（≤48 字符）。
- **未注册键或 `privacy=hidden` 键**：忽略并列入 `rejected_fields`，请求仍 `201`（兼容旧客户端）。
- **类型/范围/枚举错误**：整个请求 `422 invalid_payload`，**原子拒绝**，不写任何字段。
- `observed_at` 缺省用服务端时间；超前服务端 300 秒以上会被**钳制**为服务端时间（不报错）。
- 服务端会把每个字段的最新值落库，并刷新 `last_seen_at`、清除主动离线标记。
- 键盘计数建议走 §4.4；把 `keyboard_*` 直接塞进 `fields` 也会被接受（它们已在 registry 中），
  但会绕过 `keyboard` 通道的开关与窗口校验，**不建议**。

### 4.3 离线声明

```json
{ "seq": 1100, "reason": "shutdown" }
```

- `reason` ∈ `shutdown | suspend | logout | network | manual`（默认 `shutdown`）。
- 响应 `200`：`{ "ok": true, "device_id": "dev_1a2b3c4d", "status": "offline" }`。
- 之后的第一次心跳或字段上报会自动恢复在线；离线声明不会删除字段值。

### 4.4 键盘计数（独立子通道，需服务端显式启用）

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

- schema `extra=forbid`：**不存在任何可承载字符的字段**，多一个键（例如 `text`）即 `422`。
- 约束：`60 ≤ window_seconds ≤ 3600`；`last_1m ≤ last_5m ≤ last_15m ≤ total_in_window`；
  各计数上限见 `backend/app/ingest/schemas.py`。
- 默认关闭：`settings.keyboard.enabled=false` 时返回 `403 keyboard_disabled`；
  `window_seconds` 超过服务端配置的 4 倍返回 `403 keyboard_window_invalid`。
  客户端应把这两个 403 当作「该通道关闭，丢弃本条」，**不要**因此停掉心跳与字段上报。
- 响应 `201`：`{ "ok": true, "accepted_fields": [...5 个键盘键...], "received_at": ... }`。
- Android 客户端**不接**键盘通道（手机端不做键盘统计）。

### 4.5 校时

```http
GET /api/v1/devices/{device_id}/server-time
Authorization: Bearer pst_...
X-Timestamp: 1765420000
X-Nonce: 0123456789abcdef
```

响应 `200`：`{ "ok": true, "device_id": "dev_1a2b3c4d", "server_time": 1765420002 }`。

注意：这是 GET，但**仍然要做设备鉴权与防重放校验**（缺 `X-Timestamp`/`X-Nonce` 一样 `401`）。

## 5. 字段 registry 的获取方式

- 唯一入口：`GET /api/v1/admin/fields`（**管理员 Bearer**，不是设备 Token）。
- **没有公开的字段注册表接口**：registry 含 `privacy` 级别、`ttl`、`builtin` 等信息，
  公开会帮助枚举私有字段面，属于有意不提供。
- 响应结构（每个字段）：

```json
{
  "key": "power_mode",
  "label": "电源模式",
  "value_type": "enum",
  "unit": null,
  "icon": "battery",
  "privacy": "public",
  "enum_values": ["performance", "balanced", "power-saver"],
  "ttl_seconds": 300,
  "min_interval_seconds": 60,
  "builtin": true
}
```

- `privacy`：`public`（可进公开页）/ `private`（只落库）/ `hidden`（停用，上报被拒收）。
- `ttl_seconds`：新鲜度窗口；`min_interval_seconds`：建议的最小上报间隔，客户端**不得自行缩短**。
- **设备 Token 不能读取 registry**：`/admin/fields` 只认管理员凭据。客户端在编译期按本契约
  固定自己会发的键集；registry 是给管理端/运维做核对、改隐私/ttl、停用字段用的。
  客户端应把 registry 当作**发现与校验**来源；内置字段的权威定义在
  `backend/app/db/seed.py::BUILTIN_FIELDS`（当前 **21 个键**，完整表见
  [05-api-spec.md §7](../05-api-spec.md#7-字段-registry21-个内置键)）。
- 新增字段属于服务端变更，必须先注册再让客户端上报，否则进 `rejected_fields`。
- 新增字段属于服务端变更，必须先注册再让客户端上报，否则进 `rejected_fields`。

## 6. `null` = unknown（数据真实性）

| 上报形态 | 服务端语义 | 公开页表现 |
|---|---|---|
| 键**不出现** | 本轮没采集（沿用旧值与旧新鲜度） | 按旧值/新鲜度显示，过期后消失 |
| 键出现且值为 `null` | `quality=unavailable`，**明确表示「取不到」** | 该字段不输出，显示未知；**不回填旧值** |
| 键出现但值类型/范围错误 | 整包 `422` | 不写入 |

- 客户端在「权限不足 / 系统 API 不可用 / 值不可信」时应上报 `null`，**禁止**用 0、`false`
  或上一次的值冒充新值（`agent.md` §6.3）。
- 瞬时错误（例如一次读取抛异常）建议**跳过该键**而不是 `null`：跳过不会覆盖服务端已有值，
  `null` 会把它标成不可用。
- `foreground = null` 在客户端语义上表示「没有可展示的前台」（如系统外壳进程命中
  `hidden_apps`）；服务端只记录 `unavailable`，这一区分仅存在于客户端/本地日志。

## 7. 三端字段子集

权威注册表见 [05-api-spec.md §7](../05-api-spec.md#7-字段-registry21-个内置键)。下表只表示
「各端**当前实现**采集哪些」；✅ = 正常上报，○ = 可选/按配置，— = 不上报。
Linux 客户端已把采集范围收缩为四项状态 `uptime_seconds` / `battery_percent` / `charging` /
`power_mode`，外加 `online`（见 `clients/linux/HANDOFF.md`）；CPU/内存/前台等不再采集。

| 字段键 | Windows | Linux | Android（预留） | 备注 |
|---|---|---|---|---|
| `cpu_percent` | ✅ | — | — | Linux 已收缩，不再采集 |
| `memory_percent` | ✅ | — | — | 同上 |
| `memory_used_mb` | ✅ | — | — | private |
| `disk_percent` | ○（默认关） | — | — | private |
| `battery_percent` | — | ✅ | ✅ | 手机必报 |
| `charging` | — | ✅ | ✅ | 手机必报 |
| `power_mode` | — | ✅ | — | Linux `power-profiles-daemon` |
| `screen_locked` | ✅ | — | — | Linux 已收缩；Android 用 `screen_on` 表达 |
| `screen_on` | — | — | ✅ | 手机必报 |
| `foreground` | ✅ | — | ○（需 UsageStats） | 未授权则 `null` |
| `network_type` | ✅ | — | ✅ | 只报类型，不读 SSID |
| `last_user_input_at` | ✅ | — | ○（弱证据） | private；拿不到就 `null` |
| `uptime_seconds` | ✅ | ✅ | — | |
| `online` | — | ✅（现状） | —（不建议） | 设备级在线由 `last_seen_at` 派生，字段值不参与判定；见 §12 |
| `keyboard_total_in_window` 等 4 个计数键 | ○（键盘通道开启时） | — | — | 走 §4.4 |
| `keyboard_active` | ○ | — | — | 走普通 `fields` 通道 |
| `keyboard_rate_kpm` | ○ | — | — | private |

Android 的完整字段子集、必报/可选与降级规则见 [android.md](android.md)。

## 8. 错误结构、错误码与退避

### 8.1 统一错误结构

```json
{ "error": { "code": "invalid_payload", "message": "字段 'cpu_percent' 超出范围", "request_id": "req_2f1c..." } }
```

`message` 为中文，只含字段键与原因，**不回显字段原值**。校验类错误的 `message` 形如
`字段 'fields.seq' 校验失败：Field required`。

### 8.2 状态码与客户端动作

| 码 | 典型 `code` | 含义 | 客户端动作 |
|---|---|---|---|
| 200/201 | — | 成功 | 删除队列项 |
| 304 | — | 公开查询 ETag 未变（客户端不用） | — |
| 400 | `invalid_request` | 参数/结构错误（如 slug 重复、内置字段删除） | 管理端展示，不重试 |
| 401 | `invalid_token` / `token_revoked` / `token_expired` / `missing_timestamp` / `invalid_timestamp` / `timestamp_out_of_window` / `missing_nonce` / `invalid_nonce` / `nonce_replayed` / `admin_unauthorized` | 鉴权或防重放失败 | **停止上报**，提示更新 Token / 校时；不要盲目重试 |
| 403 | `device_disabled` / `device_mismatch` / `keyboard_disabled` / `keyboard_window_invalid` / `forbidden` | 设备停用、Token 与路径设备不符、通道关闭 | 设备级 403：暂停并每 10 分钟探测；通道级 403：只丢弃该条 |
| 404 | `not_found` | 资源不存在（设备/Token/字段/设置键/路由） | 管理端展示；客户端检查 `device_id` |
| 409 | `duplicate_seq` | `seq` 已处理（幂等成功） | **按成功处理**，删除队列项 |
| 413 | `payload_too_large` | 请求体 > 16 KB | 拆分/截断后重发；不要原样重试 |
| 422 | `invalid_payload` | 字段类型/范围/枚举错误，或 schema 多余键（整包拒绝） | 丢弃该条并记录（客户端 bug），不无限重试 |
| 429 | `rate_limited` | 限流（响应头 `Retry-After`，秒） | 等待 `Retry-After` 后重试 |
| 500 | `internal_error` | 未预期错误 | 按网络错误指数退避 |
| 503 | `unavailable` | 存储故障或管理接口未启用 | 指数退避重试 |

### 8.3 退避建议（与 `clients/core/presence_client_core/client.py` 一致）

- 网络错误 / 5xx / 503：指数退避 `5s → 10s → 30s → 60s → 300s`（封顶），**保留队列项**。
- 401：立即停止上报（`auth_failed`），等待人工更新 Token；不要用旧 Token 刷。
- 设备级 403：暂停 600 秒后探测一次（可能恢复启用）。
- 422/400/404/413：视为本端 bug，丢弃该条并计数（可上报本地状态页），不要重试。
- 429：以响应头 `Retry-After` 为准；服务端错误体目前不带 `retry_after` 字段。
- 时钟偏差 > 120 秒：暂停上报，等待校时（见 §3.3）。

## 9. 本地配置形态（三端同名字段）

三端配置文件/设置项使用**同一组键名**，值来源与调度不同：

```yaml
server:
  base_url: "https://status.example.com/api/v1"
  device_id: "dev_1a2b3c4d"     # 不含 Token
  verify_tls: true
  timeout_seconds: 8
heartbeat_seconds: 30
collect_interval_seconds: 10
modules:
  cpu: true
  memory: true
  foreground: true
  screen_lock: true
  network: true
  last_input: true
  uptime: true
  battery: true                 # Linux/Android
  mode: true                    # Linux 电源模式
  keyboard: false
queue:
  max_items: 2880
  max_backfill: 200
app_map: {}                     # 进程/包名 → display/category
hidden_apps: []
show_unmapped_name: false
show_window_title: false
```

- 配置是**严格校验**的：未知键直接报错，避免拼错后静默失效。
- Token **永远不写入配置文件**；只放系统凭据库 / Keystore。
- Token、`base_url` 中的用户名密码、真实主机名不得出现在日志与文档示例中。
- Android 用 DataStore 保存同名字段，用 WorkManager 调度（系统最小周期 15 分钟），
  不启动常驻后台进程；详见 [android.md](android.md)。

## 10. 隐私红线（不可协商）

| 绝对不上报 | 说明 |
|---|---|
| 任何字符、按键名、按键序列、单次按键事件 | 键盘只允许聚合计数（§4.4）与 `keyboard_active`/`keyboard_rate_kpm` |
| Wi-Fi SSID / BSSID / 密码 | 只报 `wifi / wired / mobile / none / unknown` |
| 完整文件路径、浏览器 URL、命令行参数 | `foreground.display_name` 只允许应用名（≤40 字），服务端会拒绝 `/ \ : * ? " < > \|` |
| 未清洗的窗口标题 | 仅在本地清洗后上报 `foreground.title`（≤40 字，无路径/URL/控制字符） |
| 精确位置 / GPS / IP 地理解析 | — |
| 短信、通知正文、通讯录、通话记录 | — |
| 健康与生理数据（心率、血氧、步数、睡眠…） | `agent.md` 阶段 6 明确禁止 |
| Token 明文 | 只存哈希；客户端只存系统凭据库 |
| 私有应用列表 | `app_map` 只做映射，不上报未映射包名（除非 `show_unmapped_name` 显式开启） |

补充：

- 本地脱敏（`clients/core/presence_client_core/sanitizer.py`）与服务端二次校验**同时**存在；
  不能因为服务端会校验就省掉本地清洗。
- `privacy=private` 的字段仍会落库，只是不对外输出；不要把「私有」误解为「不采集」。
- 文档、工单、测试数据只用**合成数据**（示例设备名、示例 Token 占位符），不得复制真实环境值。

## 11. 字段/接口变更流程

1. 服务端先改 `backend/app/db/seed.py::BUILTIN_FIELDS`（或走自定义字段流程）并补测试。
2. 同步 [05-api-spec.md §7](../05-api-spec.md#7-字段-registry21-个内置键) 的字段表。
3. 更新本文件 §7 的三端子集与 `backend/tests/test_client_contract.py` 的载荷。
4. 客户端升级后，旧版本仍应能用「未注册键进 `rejected_fields`、不报错」的规则继续工作。
5. 破坏性变更才升 `/api/v2`；新增端点/字段一律向后兼容。

## 12. 已知不一致（记录在案，未擅自修改服务端）

| 现象 | 事实 | 影响 |
|---|---|---|
| 文档曾写「`online` 不由客户端上报」 | registry 有 `online`（public），Linux 客户端目前会发 `online` | 设备级 `online` 由 `last_seen_at`/`offline_declared_at` 派生，字段值不参与判定；建议后续统一为「不上报」 |
| Android 预留文档提到 `screen_unlocked` / `battery_health` | 二者**未**在 `BUILTIN_FIELDS` 注册 | 上报会进 `rejected_fields`；Android 实现前需先注册 |
| `docs/14` 提到 Android 的 `quality=approximate` | 服务端 `quality` 只有 `ok` / `unavailable` | 客户端本地可标注近似，但不能作为上报字段 |
| `keyboard_*` 计数键 | 通过 `/fields` 直接上报也会被接受（已注册） | 会绕过通道开关；约定仍走 §4.4 |

> 以上需要服务端改动的事项由主代理/所有者统一处理；本文件只记录，不影响当前契约。

## 13. 明确未实现 / 预留

| 能力 | 状态 |
|---|---|
| Android 客户端 | 未实现；接入契约见 [android.md](android.md) |
| iOS / macOS / Wear OS 客户端 | 未实现（`platform` 枚举有 `ios`/`macos`，无 `wearos`） |
| SSE 实时订阅 `GET /api/v1/public/stream` | **未实现**（docs/05 §5.3 为目标形态；公开页当前轮询） |
| `X-Signature` HMAC | 未实现（预留） |
| `GET /api/v1/set` legacy | 未实现（文档保留为阶段 4 目标） |
| `DELETE /api/v1/admin/devices/{id}` | 未实现（文档保留） |

## 变更记录

| 日期 | 说明 |
|---|---|
| 2026-12-12 | 初版：把 Windows/Linux/Android 三端接入收敛为单一权威契约；补平台枚举、`seq` 全局序列、四端点、registry、`null` 语义、错误码与隐私红线 |
