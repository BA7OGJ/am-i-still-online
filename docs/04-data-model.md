# 04 — 数据模型

## 1. 设计原则

1. **最新值 + 有限历史**：当前状态存一行，历史只保留用于时间轴的事件。
2. **字段元模型受控**：字段类型来自代码内置枚举，不允许任意结构。
3. **每条数据带时间**：`observed_at`（设备采集时间）与 `received_at`（服务端接收时间）分开记录，用于新鲜度与补传去重。
4. **不存原始敏感数据**：窗口标题、URL、路径、SSID 不入库。

## 2. 表结构

### 2.1 `devices` — 设备

| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 设备 ID，形如 `dev_xxxx`（服务端生成） |
| slug | TEXT UNIQUE | 人类可读别名，如 `windows-desktop` |
| display_name | TEXT | 公开展示名，如"Windows 主机" |
| kind | TEXT | `phone` / `desktop` / `laptop` / `other` / `watch`（`watch` 属 2.0 预留） |
| platform | TEXT | `windows` / `linux` / `android` / `ios` / `macos` / `legacy` / `other` |
| enabled | BOOL | 是否接收上报（一键停止用） |
| visible_public | BOOL | 是否在公开页显示（一键隐藏用） |
| sort_order | INT | 展示顺序 |
| created_at | INT | Unix 秒 |
| last_seen_at | INT NULL | 最后一次收到心跳/上报 |
| offline_declared_at | INT NULL | 客户端**主动声明离线**的时间；收到心跳/上报后清空 |

> `offline_declared_at` 用于区分「客户端主动说我要下线了」与「心跳超时被判离线」：
> 前者在公开页可直接显示离线，后者要等 `offline_after_seconds`（手机是 `phone_offline_after_seconds`）阈值。
> 两者都只影响状态结论，**不额外暴露任何设备细节**（见 PROGRESS 偏差 B2）。

### 2.2 `device_tokens` — 设备 Token

| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | |
| device_id | TEXT FK | |
| token_hash | TEXT | **只存 SHA-256 哈希**，明文只在创建时显示一次 |
| prefix | TEXT | Token 前 8 位，用于管理界面识别 |
| created_at | INT | |
| expires_at | INT NULL | 可选过期 |
| revoked_at | INT NULL | 撤销时间 |
| last_used_at | INT NULL | |

### 2.3 `field_definitions` — 字段定义（元模型）

| 字段 | 类型 | 说明 |
|---|---|---|
| key | TEXT PK | 字段键，如 `cpu_percent` |
| label | TEXT | 展示名称 |
| value_type | TEXT | `boolean` / `integer` / `float` / `string` / `enum` / `timestamp` / `percentage` / `duration` / `structured` |
| unit | TEXT NULL | `%` / `s` / `MB` 等 |
| icon | TEXT NULL | 图标键（前端映射） |
| privacy | TEXT | `public` / `private` / `hidden` |
| enum_values | JSON NULL | 仅 enum 类型使用 |
| ttl_seconds | INT | 数据过期时间 |
| min_interval_seconds | INT | 客户端采集最小间隔 |
| format_rule | TEXT NULL | 预定义格式化规则键，如 `percent_0dp` |
| builtin | BOOL | 内置字段不可删除，仅可改显示属性 |

> JSON 类型**不作为通用字段类型开放**（见 D9）。如确需结构化值，仅允许预定义的 `structured` 子类（如 `foreground_app`），由代码校验结构。

### 2.4 `device_fields` — 设备当前值（最新值表）

| 字段 | 类型 | 说明 |
|---|---|---|
| device_id | TEXT | 复合主键之一 |
| field_key | TEXT | 复合主键之一 |
| value_text | TEXT NULL | 统一以文本存，按 `value_type` 解析 |
| value_num | REAL NULL | 数值类型快速查询 |
| observed_at | INT | 设备采集时间 |
| received_at | INT | 服务端接收时间 |
| quality | TEXT | `ok` / `unavailable` |

> `quality = unavailable` 表示"无法获取"，公开页显示"未知"，**不得回填旧值伪装成新值**。
> 实现阶段只写 `ok` 与 `unavailable` 两种；原草案中的 `stale_source` 未使用 —— 
> 「过期」由 `observed_at + ttl` 在读取时判定，不落库（避免存储与判定两套状态打架）。

### 2.5 `presence_state` — 人的总体状态（单行表）

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INT PK = 1 | 永远一行 |
| manual_status | TEXT NULL | 手动覆盖：`available` / `busy` / `resting` / `later` / `do_not_disturb` |
| manual_note | TEXT NULL | 手动备注（≤ 80 字，纯文本） |
| manual_until | INT NULL | 手动状态过期时间，NULL 表示直到取消 |
| auto_status | TEXT | 最近一次自动计算结果 |
| auto_computed_at | INT | |
| privacy_mode | BOOL | 隐私模式（开启后公开页显示统一提示） |

### 2.6 `activity_events` — 活动时间轴（有限保留）

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK AUTOINCREMENT | |
| device_id | TEXT | |
| event_type | TEXT | `device_online` / `device_offline` / `foreground_category_changed` / `keyboard_active` / `screen_locked` / `screen_unlocked` / `network_changed` / `manual_status_changed` |
| category | TEXT NULL | 应用分类（不存应用名原文，除非用户开启） |
| label | TEXT NULL | 公开可展示的短文本，服务端生成，已过滤 |
| occurred_at | INT | |

索引：`(occurred_at)`、`(device_id, occurred_at)`。

> 活动事件由服务端**根据状态变化生成**，而不是直接记录客户端的每次上报，避免历史膨胀与细节泄露。

### 2.7 `ingest_log` — 去重与防重放（短期保留）

| 字段 | 类型 | 说明 |
|---|---|---|
| device_id | TEXT | |
| seq | INT | 客户端递增序号 |
| nonce | TEXT | 请求随机数 |
| received_at | INT | |

主键 `(device_id, seq)`，保留 1 小时后清理。

### 2.8 `settings` — 键值配置

存放页面主题、状态文案、阈值等可热更新配置，值为 JSON（服务端校验后写入）。

| key | 示例 |
|---|---|
| `profile` | `{"nickname":"森林","avatar_url":null,"avatar_text":"森","bio":"现在可能在忙…"}` |
| `theme` | `{"accent":"#7c9cff","accent2":"#a78bfa","background":"gradient","background_value":"linear-gradient(...)","overlay":0.55,"card_opacity":0.58}` |
| `status_labels` | 状态与联系提示文案映射（`device.*` / `presence.*` / `contact.*` / `manual.*`） |
| `thresholds` | 活动判定阈值（见 07） |
| `retention` | `{"activity_hours":24,"ingest_log_hours":1}` |
| `keyboard` | `{"enabled":true,"window_seconds":900}` |
| `public_options` | `{"show_app_name":false,"show_timeline":true,"show_keyboard_level":true}` |
| `heartbeat` | `{"seconds":30}` |

> 写入走 `PUT /admin/settings/{key}`，服务端按 `seed.py::DEFAULT_SETTINGS` 的键集合校验：
> **未知键拒绝、类型与范围逐项校验、`theme.background_value` 走 CSS 注入校验**。
> 完整基线样例见 `presence/（已删除的 config/presence.example.yaml）`。

### 2.9 `admin_users`（可选）

单管理员场景：管理员凭据来自环境变量 `ADMIN_PASSWORD_HASH`，**不建用户表**。如后续多管理员再加表。

## 3. 保留与清理策略

| 数据 | 默认保留 | 清理方式 |
|---|---|---|
| `activity_events` | 24 小时（可配 1–30 天） | 每 10 分钟定时删除过期行 |
| `ingest_log` | 1 小时 | 每 10 分钟 |
| `device_fields` | 永久（只有一行/字段/设备） | 不清理，设备删除时级联 |
| 已撤销 Token | 30 天后物理删除 | 每日 |
| 导出/清空 | 管理员操作 | 清空需二次确认并记审计日志 |

## 4. 迁移策略

- 使用 Alembic，`0001_initial` 创建上表。
- 每次结构变更新增 revision，不修改已发布的迁移。
- 启动时自动 `upgrade head`，可通过 `PRESENCE_AUTO_MIGRATE=false` 关闭（生产推荐手动执行）。
- 同一次启动还会执行**幂等 seeding**：写入缺失的内置字段定义与默认设置，**不覆盖所有者已修改的值**。

## 5. 待确认决策

- M1：`activity_events` 的 `label` 是否允许包含应用名？（建议默认仅分类，见 D7）
- M2：字段是否允许管理员新增"自定义 integer/string"字段？（建议允许，但 `value_type` 必须从枚举选）
- M3：是否需要审计日志表（记录 Token 撤销、清空数据等管理操作）？（建议需要，`admin_audit`）

## 6. 变更记录

| 日期 | 变更 | 原因 |
|---|---|---|
| 2026-12-11 | `devices` 新增 `offline_declared_at`；`kind` 补 `watch`、`platform` 补 `other` | 实现区分「主动声明离线」与「心跳超时」（PROGRESS B2）；对齐 `0001_initial` |
| 2026-12-11 | `field_definitions.value_type` 补 `structured`（`foreground` 使用） | 实现已有该类型，文档遗漏 |
| 2026-12-11 | `device_fields.quality` 只保留 `ok` / `unavailable`，移除未实现的 `stale_source` | 过期在读取时按 `observed_at + ttl` 判定，不落库 |
| 2026-12-11 | `settings` 表补 `profile`、`heartbeat`，并写明键集合校验与 `presence.example.yaml` 基线 | 与 `seed.py::DEFAULT_SETTINGS` 对齐 |
