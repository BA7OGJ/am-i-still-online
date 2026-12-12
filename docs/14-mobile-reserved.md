# 14 — 手机端（预留与 Android 方案）

## 1. 现状结论

MVP **不实现**手机客户端，但**必须预留**：设备类型、字段定义、上报接口、公开展示卡片。这样在阶段 4 实现 Android 时无需改动服务端协议。

## 2. 平台能力评估

| 能力 | Android | iOS | 说明 |
|---|---|---|---|
| 电量百分比 / 充电状态 | ✅ `BatteryManager`，无需特殊权限 | ✅ `UIDevice`，需开启电池监控 | |
| 电池健康 | ⚠️ 部分机型 `BATTERY_HEALTH`，多数无法获取 | ❌ 应用层不可得 | 标记 unavailable |
| 网络类型（Wi-Fi/移动/无） | ✅ `ConnectivityManager`，需 `ACCESS_NETWORK_STATE` | ✅ `NWPathMonitor` | **不读 SSID** |
| 屏幕点亮 | ✅ `PowerManager.isInteractive` | ❌ 应用层不可得 | |
| 屏幕解锁 | ⚠️ `KeyguardManager`，受限 | ❌ | 可选，默认关闭 |
| 前台应用 | ⚠️ `UsageStatsManager`，需用户手动授权"使用情况访问" | ❌ 无公开 API | iOS 基本不可行 |
| 最近用户活动时间 | ⚠️ 可由 UsageStats 事件推导，精度有限 | ❌ | 视为弱证据 |
| 通知/短信/通讯录/通话 | — | — | **明确禁止采集**（见 08） |
| 精确位置 | — | — | **明确禁止采集** |

结论：Android 可实现大部分字段；iOS 只能提供电量、网络、在线状态等有限字段，前台应用与屏幕状态需标注不可用。

## 3. 预留的协议要素

> **现行契约（2026-12-12）**：三端统一接入契约以 [clients/README.md](clients/README.md) 为准，
> Android 的字段子集、必报/可选与降级规则见 [clients/android.md](clients/android.md)。
> 下表是早期规划，其中 `battery_health` / `screen_unlocked` **尚未在服务端
> `BUILTIN_FIELDS` 注册**（上报会进 `rejected_fields`），`quality=approximate` 服务端也不支持；
> 实现前需先在服务端注册，不要照抄本表。

### 3.1 设备类型

- `kind = phone`，`platform ∈ {android, ios}`。
- 手机设备与电脑设备使用同一上报接口，区别只在字段集合。

### 3.2 手机专属字段（服务端定义）

| 字段键 | 类型 | 隐私 | 说明 |
|---|---|---|---|
| `battery_percent` | percentage | public | 0–100 |
| `charging` | boolean | public | |
| `battery_health` | enum | private | `good/fair/poor/unknown`，多数设备为 unknown |
| `network_type` | enum | public | `wifi / wired / mobile / none / unknown`（与电脑共用） |
| `screen_on` | boolean | public | |
| `screen_unlocked` | boolean | private | 可选，默认关闭 |
| `foreground` | structured | public | 同电脑，经过 app_map 映射 |
| `last_user_input_at` | timestamp | private | Android 为推导值，标注 `quality=approximate` |

### 3.3 上报示例（Android）

```json
POST /api/v1/devices/dev_phone/fields
{
  "seq": 88,
  "observed_at": 1765420100,
  "fields": {
    "online": true,
    "battery_percent": 72,
    "charging": false,
    "network_type": "mobile",
    "screen_on": true,
    "foreground": { "category": "chat", "display_name": "微信" }
  }
}
```

> `online` 虽在 registry 中注册，但设备级在线由 `last_seen_at` / `offline_declared_at` 派生，
> 字段值不参与判定；手机端**不建议**上报 `online`（见 [clients/android.md](clients/android.md) §5.3）。

## 4. Android 客户端方案（阶段 4 实施）

### 4.1 技术栈

- Kotlin + Jetpack（WorkManager 负责周期上报，DataStore 保存配置，Keystore 保存 Token）。
- 不使用 Google Play 服务，便于侧载与自部署。

### 4.2 工作方式

| 组件 | 职责 |
|---|---|
| `WorkManager` 周期任务 | 每 15 分钟（系统最小间隔）执行一次，配合 `setExpedited` 在状态变化时补充 |
| `BroadcastReceiver` | 监听 `ACTION_SCREEN_ON/OFF`、`ACTION_POWER_CONNECTED/DISCONNECTED`，触发即时上报 |
| `ConnectivityManager.NetworkCallback` | 网络类型变化时上报 |
| `UsageStatsManager` | 前台应用（用户需在设置中手动授予"使用情况访问"） |

> 注意：WorkManager 最小周期为 15 分钟，无法达到电脑端的 30 秒心跳。手机的"在线"判定因此需要更宽的阈值（见 07 第 5 节，`phone_recent_window_seconds`）。这是平台限制，不是设计失误，文档中需向用户说明。

### 4.3 权限清单（AndroidManifest）

```xml
<uses-permission android:name="android.permission.INTERNET" />
<uses-permission android:name="android.permission.ACCESS_NETWORK_STATE" />
<uses-permission android:name="android.permission.PACKAGE_USAGE_STATS"
    tools:ignore="ProtectedPermissions" />
<uses-permission android:name="android.permission.RECEIVE_BOOT_COMPLETED" />
```

**不申请**：`READ_SMS`、`READ_CONTACTS`、`READ_CALL_LOG`、`ACCESS_FINE_LOCATION`、`BIND_NOTIFICATION_LISTENER_SERVICE`、`BIND_ACCESSIBILITY_SERVICE`。

> `PACKAGE_USAGE_STATS` 是敏感权限，需要用户在系统设置中手动开启。应用内必须清楚说明用途，并提供"不授权也能工作，只是没有前台应用信息"的降级。

### 4.4 隐私要求

- 前台应用只取包名，经 `app_map` 映射后上报显示名与分类；**不上报包名原文**（除非用户在配置中开启）。
- 应用内提供"暂停上报"与"清除本地缓存"按钮。
- 不做后台常驻进程，依赖系统调度，减少耗电与隐私面。

## 5. iOS 方案（远期，暂不规划）

- 仅提供：电量、网络类型、在线状态（通过快捷指令或 Shortcuts 自动化定期 POST）。
- 快捷指令方案无需写 App，但不稳定，且无法读前台应用。
- 如需正式 App，需要 Apple 开发者账号与 TestFlight/侧载流程，成本较高，暂缓。

## 6. 替代方案：HTTP 快捷方式（过渡）

在 Android 客户端完成前，可用以下方式过渡：

| 方式 | 能力 | 备注 |
|---|---|---|
| **MacroDroid**（沿用参考项目的宏） | 前台应用、屏幕、电量 | 对接 `GET /api/v1/set` legacy 端点，需用 `device` 参数区分设备 |
| Tasker | 同上，更灵活 | 同样走 legacy 或新 POST 接口 |
| iOS 快捷指令 | 电量、网络 | 定时运行 |

> 过渡方案必须走新的 `POST /fields`（需要 Token 与时间戳），不建议长期使用 legacy `GET`，因为它把密钥放在 URL 中（见 05 第 4.5 节）。

## 7. 验收标准（阶段 4 手机端）

- [ ] 电量、充电、网络类型、屏幕状态正确上报，与系统设置一致。
- [ ] 未授权 UsageStats 时，应用仍正常上报其他字段，前台字段为 unavailable。
- [ ] 断网后数据进入本地队列，恢复后补传，服务端无重复。
- [ ] 应用日志与上报 payload 中无包名原文（除非开启）、无通知、无通讯录数据。
- [ ] 在 Android 14 实机通过；耗电统计中后台占用 < 1%/天。

## 8. 待确认决策

- P-1：你的手机是 Android 还是 iOS？（**决定阶段 4 的实现路径**）
- P-2：过渡期是否使用 MacroDroid？（若是，需要 legacy 端点）
- P-3：手机前台应用信息是否值得授予 UsageStats 权限？（隐私与价值的权衡，由你决定）
