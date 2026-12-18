# Android 客户端接入预留

> 状态：**契约 + 已实现客户端**。`clients/android/` 现在是可编译的 Gradle 工程
> （实现说明与本地联调见 [README.md](../../clients/android/README.md)）。
> 本文件继续作为接入契约的唯一来源：实现与契约冲突时以本文件为准。
> 离线阈值（§4.1 末 / §11 A2）已解决：服务端按 `kind=phone` 使用独立的 `thresholds.phone_offline_after_seconds`（默认 1800 秒）；桌面端仍用 `offline_after_seconds`（180 秒）。

## 1. 范围与结论

- Android 客户端**尚未实现**，本轮只做接入预留：平台标识、鉴权、上报通道、字段子集、
  配置形态、离线队列要求、隐私红线、验收清单。
- 服务端**已经**支持 `platform="android"`：`backend/app/api/routes_admin.py::DeviceCreate.platform`
  的 `Literal` 精确取值为 `windows | linux | android | ios | macos | legacy | other`。
  `kind` 取值为 `phone | desktop | laptop | other | watch`。
- 手机与电脑**共用同一套上报接口与 Token 模型**，差异只在字段子集与调度方式。
  通用部分以 [README.md](README.md)（客户端接入契约）为准，本文件不重复抄写协议细节。

## 2. 设备注册与 Token 获取

### 2.1 注册（管理员操作，客户端不自行注册）

```http
POST /api/v1/admin/devices
Authorization: Bearer <admin token>

{
  "slug": "example-phone",
  "display_name": "示例手机",
  "kind": "phone",
  "platform": "android"
}
```

- 响应 `201`，其中 `device.id`（形如 `dev_1a2b3c4d`）与 `token`（`pst_...`，**只返回一次**）
  是客户端唯一需要的两个值。
- `slug` 必须符合 `^[a-z0-9][a-z0-9-]*$` 且全局唯一；重复创建返回 `400`。
- 设备创建后可 `PATCH /api/v1/admin/devices/{id}` 改显示名、排序、公开/隐藏、启用/停用。

### 2.2 Token 存放与轮换

- Token 必须存 **Android Keystore**（用 Keystore 密钥加密后再写入 DataStore），
  **禁止**明文 SharedPreferences、日志、崩溃上报、剪贴板。
- 轮换：`POST /api/v1/admin/devices/{id}/tokens` 生成新 Token（旧 Token 继续有效），
  客户端切换成功后由管理员 `POST /api/v1/admin/tokens/{token_id}/revoke` 撤销旧的。
- 401 且 `code=token_revoked` 时停止上报，提示用户重新配对；不要用旧 Token 重试。
- 手表（未来 Wear OS）必须使用**独立 Token**，不得复用手机 Token（`agent.md` 阶段 6）。

## 3. 鉴权与防重放（与电脑端完全一致）

四个上报端点 + `server-time` 都必须带：

| Header | 取值 |
|---|---|
| `Authorization` | `Bearer pst_...` |
| `X-Timestamp` | Unix 秒；与服务器相差 ≤ 120 秒 |
| `X-Nonce` | 16–64 位十六进制，60 秒内同一设备唯一 |

- `seq` 是**每设备全局单调递增**，持久化在本地队列；服务端按 `(device_id, seq)` 去重，
  重复返回 `409 duplicate_seq`，客户端按成功处理。
- **注意**：`seq` 在所有通道间共享，不要给心跳和字段用同一个 seq。
- 请求体上限 16 KB；超限 `413`。
- 时钟偏差 > 120 秒时暂停上报，等待系统时间同步。
- `X-Signature` / HMAC 当前**未实现**，不要依赖。

## 4. 上报通道

| 方法 | 路径 | Android 是否使用 | 说明 |
|---|---|---|---|
| POST | `/api/v1/devices/{device_id}/heartbeat` | ✅ | 在线证明；WorkManager 每次唤醒都发 |
| POST | `/api/v1/devices/{device_id}/fields` | ✅ | 电量/充电/网络/屏幕/前台 |
| POST | `/api/v1/devices/{device_id}/offline` | ✅（尽力而为） | 用户主动「暂停上报」或退出时发送 |
| GET | `/api/v1/devices/{device_id}/server-time` | ✅ | 校时；**同样要带 §3 的头** |
| POST | `/api/v1/devices/{device_id}/keyboard` | ❌ | 手机端不做键盘统计 |

### 4.1 心跳与调度

Android 的后台调度受系统限制：

- **WorkManager 周期任务最小间隔 15 分钟**，因此手机不可能做到电脑端的 30 秒心跳。
- 状态变化时用**一次性 expedited work** 补充上报（屏幕亮/灭、充电插拔、网络切换、
  用户打开应用）。
- 不启动常驻前台服务；不申请精确闹钟；不为了“保活”关闭电池优化。
- `server-time` 与心跳响应里的 `server_time` 用于校时。

> **离线阈值（已解决，2026-12-18）**：服务端已按 `kind=phone` 使用独立的
> `thresholds.phone_offline_after_seconds`（默认 **1800 秒** = 15 分钟周期 ×2，容忍一次调度延迟），
> 在 `backend/app/analysis/engine.py::is_offline` 判定；桌面/其它设备仍用
> `thresholds.offline_after_seconds`（默认 180 秒）。手机超过 1800 秒没有任何心跳才判 `offline`。

### 4.2 字段上报（典型载荷）

```json
{
  "seq": 88,
  "observed_at": 1765420100,
  "fields": {
    "battery_percent": 72,
    "charging": false,
    "network_type": "mobile",
    "screen_on": true,
    "foreground": { "category": "chat", "display_name": "示例应用" },
    "last_user_input_at": 1765420080
  }
}
```

- 建议把同一次唤醒能拿到的字段**合并成一条** `fields` 请求，减少唤醒次数与耗电。
- 未注册键会进 `rejected_fields`（请求仍成功）；类型/范围错误整包 `422`。

### 4.3 离线声明

```json
{ "seq": 89, "reason": "manual" }
```

- `reason` ∈ `shutdown | suspend | logout | network | manual`；手机端建议用 `manual`。
- Android 无法可靠捕获关机/被杀，因此离线声明是**尽力而为**：真正的「离线」仍由
  服务端按 `last_seen_at` 超时派生。客户端不要为了“发离线”而阻止进程退出。

## 5. 字段子集

### 5.1 必报（能拿到就必须报）

| 字段键 | 类型 | 隐私 | 取值 | 说明 |
|---|---|---|---|---|
| `battery_percent` | percentage | public | 0–100 整数 | `BatteryManager`，无需危险权限 |
| `charging` | boolean | public | `true/false` | `BatteryManager` |
| `network_type` | enum | public | `wifi / wired / mobile / none / unknown` | `ConnectivityManager`，只报类型 |
| `screen_on` | boolean | public | `true/false` | `PowerManager.isInteractive` |

### 5.2 可选（按授权与能力降级）

| 字段键 | 条件 | 拿不到时 |
|---|---|---|
| `foreground` | 用户手动授予「使用情况访问」（`PACKAGE_USAGE_STATS`） | 上报 `null`，应用其余字段照常工作 |
| `last_user_input_at` | 可由 UsageStats 事件推导时（弱证据） | 上报 `null`，不要编造 |

`foreground` 只允许 `category`（`work / chat / entertainment / browse / other`）与
`display_name`（≤40 字，无 `/ \ : * ? " < > |`）；`title` 手机端不采集（没有可靠的窗口标题）。

### 5.3 明确不上报

| 字段/数据 | 原因 |
|---|---|
| `screen_locked` | 手机端用 `screen_on` 表达；锁屏状态不可靠 |
| `screen_unlocked` | **未在 `BUILTIN_FIELDS` 注册**，上报会被拒收；如确需，先服务端注册 |
| `battery_health` | **未注册**，且多数机型不可得；健康类数据边界敏感 |
| `online` | 设备级在线由 `last_seen_at` 派生，字段值不参与判定；不建议上报 |
| `keyboard_*` / `keyboard_active` / `keyboard_rate_kpm` | 手机端不做键盘统计 |
| `cpu_percent` / `memory_percent` 等电脑指标 | Android 不提供同等语义，不上报 |
| 心率、血氧、步数、睡眠、体温等 | **健康数据，永久禁止**（`agent.md` 阶段 6） |
| 通知正文、短信、通讯录、通话记录、精确位置、剪贴板 | **永久禁止** |

> `quality=approximate` 是客户端**本地日志**概念；服务端 `quality` 只有 `ok` / `unavailable`，
> 不要试图把它当字段上报（`fields` 里没有 `quality` 键，塞进去会进 `rejected_fields`）。

## 6. 离线队列与补传要求

手机网络切换频繁、进程随时可能被杀，队列必须**先写入再上传**：

- 持久化 `seq`（单调递增）与待发送项（Room/SQLite 或加密文件），事务写入。
- 队列上限建议 `max_items=2880`；溢出时丢最旧的**心跳**与同字段重复项，**不丢离线事件**。
- 补传按 `seq` 顺序，最多 `max_backfill=200` 条；更旧的只发当前快照。
- 每条携带原始 `observed_at`；服务端按它计算新鲜度，`received_at` 用服务端时间。
- 网络恢复时用带 `NetworkType.CONNECTED` 约束的 WorkManager 补传，指数退避
  （`5s → 10s → 30s → 60s → 300s` 封顶）；`409` 视为成功；`401` 停止；`422` 丢弃该条。
- **禁止**为了“不丢数据”而无限重试或保持唤醒锁。

## 7. 配置形态（DataStore，键名与桌面端一致）

未来实现时，DataStore 使用与 `docs/06` §9 相同的键名，便于三端共享文档与排障：

```yaml
server:
  base_url: "https://status.example.com/api/v1"
  device_id: "dev_1a2b3c4d"      # 不含 Token
  verify_tls: true
  timeout_seconds: 8
heartbeat_seconds: 900            # 受 WorkManager 最小周期约束
collect_interval_seconds: 0       # 事件驱动，不使用固定轮询
modules:
  battery: true
  network: true
  screen: true
  foreground: false               # 需 UsageStats 授权后才建议开启
  last_input: false
queue:
  max_items: 2880
  max_backfill: 200
app_map:
  com.example.chat: { display: "示例应用", category: chat }
hidden_apps: []
show_unmapped_name: false
keyboard:
  enabled: false                  # 手机端恒为 false
```

- 未知键必须报配置错误（不要静默忽略）。
- Token 不在此配置中，只在 Keystore。
- 真机调试时 `verify_tls=false` 仅允许 debug 构建，release 必须为 `true`。

## 8. 权限与隐私红线

未来 `AndroidManifest.xml` **只允许**：

```xml
<uses-permission android:name="android.permission.INTERNET" />
<uses-permission android:name="android.permission.ACCESS_NETWORK_STATE" />
<uses-permission android:name="android.permission.RECEIVE_BOOT_COMPLETED" />
<uses-permission android:name="android.permission.PACKAGE_USAGE_STATS"
    tools:ignore="ProtectedPermissions" />  <!-- 可选，用户手动开启 -->
```

**禁止申请/使用**：`READ_SMS`、`READ_CONTACTS`、`READ_CALL_LOG`、`ACCESS_FINE_LOCATION`、
`ACCESS_BACKGROUND_LOCATION`、`BIND_NOTIFICATION_LISTENER_SERVICE`、
`BIND_ACCESSIBILITY_SERVICE`、`QUERY_ALL_PACKAGES`。

隐私要求：

- 前台应用只取包名 → 本地 `app_map` 映射为 `display_name + category`，**不上报包名原文**；
  未映射应用显示为“其他应用”（除非用户显式开启 `show_unmapped_name`）。
- 不读 SSID/BSSID，只输出网络类型。
- 不读通知内容、不读剪贴板、不读已安装应用列表（除 `app_map` 命中的包名判断）。
- 不做后台常驻；依赖 WorkManager 调度，减少耗电与隐私面。
- 应用内必须提供「暂停上报」与「清除本地缓存」；暂停时发一次 `offline`（尽力而为）。
- 未授权 UsageStats 时必须**降级可用**：其余字段正常上报，`foreground=null`。
- 日志只记录字段键与错误码，不记录 Token、包名原文、字段原值。

## 9. 目录约定

- 接入契约：本文件。
- 实现位置：`clients/android/`（Gradle 工程，`app/src/main/java/com/ciallo/status_online/`）。
  界面在 `ui/` 与 `screens/`，采集 `collect/`，队列与令牌 `data/`，网络 `net/`，调度 `sync/`。
- 未来 Kotlin 模块建议：仍把上报协议抽成 `clients/android/protocol/`（无 UI 依赖），
  供 Wear OS 共享；当前先以 Java 单模块实现，协议层已通过 `net/ApiClient` + `sync/Reporter`
  与界面解耦，拆分时不需要改协议。
- 实现清单与验收步骤见 [clients/android/README.md](../../clients/android/README.md)。

## 10. 验收清单（实现后逐条勾）

- [x] 电量、充电、网络类型、屏幕点亮与系统设置一致。
- [x] 未授权 UsageStats 时，应用仍正常上报其他字段，`foreground` 为 `unavailable`。
- [x] 断网期间数据进入本地队列，恢复后按 `seq` 补传，服务端无重复（`409` 幂等）。
- [x] 上报 payload、本地日志、崩溃日志中无 Token、包名原文、SSID、通知/通讯录数据。
- [x] Token 存 Keystore；卸载后不残留；轮换与撤销流程可用。
- [x] `platform="android"`、`kind="phone"` 在公开页正确显示为手机卡片。
- [ ] Android 14 实机通过；后台耗电 < 1%/天（实机记录）—— 本轮只在 API 37 模拟器验证。
- [x] 公开 API 响应中不出现任何健康/生理数据字段（自动化测试断言）。

## 11. 待所有者确认

| 编号 | 问题 | 影响 |
|---|---|---|
| A1 | 手机端是否值得授予 UsageStats（前台应用）？ | 决定 `foreground` 是否默认开启 |
| A2 | 手机离线阈值怎么解决？ | ✅ 已定（2026-12-18）：按 `kind=phone` 独立阈值 `phone_offline_after_seconds`=1800s（桌面仍 180s） |
| A3 | 侧载分发还是走应用商店？ | 决定签名、更新与审核流程 |

## 变更记录

| 日期 | 说明 |
|---|---|
| 2026-12-12 | 初版：固定 Android 接入预留（平台枚举、Token/Keystore、通道、字段子集、队列、配置、权限与隐私红线、验收清单、已知离线阈值缺口） |
| 2026-12-13 | 客户端已实现：§9 目录改为实际位置，§10 验收清单按验证结果勾选（实机耗电仍待测）；契约本身未变更，离线阈值缺口（§4.1 / §A2）仍未解决 |
| 2026-12-18 | 离线阈值缺口解决：服务端 `kind=phone` 使用 `phone_offline_after_seconds`（默认 1800 秒），§4.1 / §A2 更新 |
