# 07 — 活动分析

## 1. 核心原则

1. **设备在线 ≠ 本人在用**。在线只是一个必要条件之一。
2. **只输出粗粒度结论**，不宣称"正在看屏幕"或"看到了消息"。
3. **证据不足时诚实输出 Unknown**，而不是猜测。
4. **分析只在服务端进行**，各平台结论一致。

## 2. 设备层状态

每台设备独立计算，取值：

| 状态 | 含义 | 公开文案（默认，可改） |
|---|---|---|
| `active` | 近期有键盘/输入活动，且屏幕未锁定 | 正在使用 |
| `recently_active` | 最近有过输入，但现在没有明显操作 | 最近使用过 |
| `idle` | 在线、未锁定，但长时间无输入 | 在线但无明显操作 |
| `locked` | 屏幕锁定 | 已锁定 |
| `offline` | 心跳超时或已声明离线 | 离线 |
| `unknown` | 关键数据过期或不可用 | 无法判断 |

## 3. 判定输入

| 输入 | 来源 | 过期处理 |
|---|---|---|
| `online` / 心跳新鲜度 | heartbeat / fields | 超过 `offline_after` 视为 offline |
| `screen_locked` | 客户端 | 超过 `ttl` 视为 unknown |
| `last_user_input_at` | 客户端（系统输入时间） | 不做过期，但参与计算时距离越远权重越低 |
| `keyboard.last_1m / 5m / 15m` | 键盘统计（HTTP 推送） | 键盘模块关闭时视为不可用，**不影响其他判断** |
| `keyboard_active` | 键盘统计（累计计数，`docs/11` 方式 B） | 客户端本地已按阈值判定；超过 `ttl` 视为不可用 |
| `keyboard_rate_kpm` | 键盘统计（同上，`private`） | 只用来看趋势/排错，**不参与**判定，也不对外展示 |
| `foreground` 存在性 | 客户端 | 为 `null`（隐藏应用）时不作为证据 |
| `screen_on`（手机） | 客户端 | 同上 |

## 4. 设备层判定规则（伪代码）

```text
function device_state(d, now, T):
    # T 为阈值配置，见第 6 节

    if d.offline_declared or (now - d.last_seen > T.offline_after):
        return OFFLINE

    if d.freshness_of(core_fields) == UNKNOWN:      # 核心字段全部过期
        return UNKNOWN

    if d.screen_locked == true:
        return LOCKED

    kb1 = d.keyboard.last_1m   if fresh else null
    kb5 = d.keyboard.last_5m   if fresh else null
    kb_active = d.keyboard_active if fresh else null     # docs/11 方式 B（本地判定）
    last_input = d.last_user_input_at if fresh else null

    if kb1 is not null and kb1 >= T.active_kb_1m:
        return ACTIVE
    if kb_active == true:
        return ACTIVE
    if last_input and (now - last_input) <= T.active_input_window:
        return ACTIVE

    if kb5 is not null and kb5 >= T.recent_kb_5m:
        return RECENTLY_ACTIVE
    if last_input and (now - last_input) <= T.recent_input_window:
        return RECENTLY_ACTIVE

    return IDLE
```

**关键分支说明**：

- `ACTIVE` 需要"键盘有量"或"最近输入"二者之一；仅"屏幕亮 + 前台存在"**不足以**判为 active。
- `keyboard_active` 是客户端用累计计数在本地算出的布尔值（`docs/11` 方式 B）：服务端把它当作与
  `keyboard.last_1m` 达到阈值**同级**的证据，两者任一成立即为 `ACTIVE`；阈值只在客户端维护一份，
  服务端不重复解释，避免两处阈值漂移。
- 键盘模块未启用时，只依赖 `last_user_input_at`，这是有意的降级，文案上不会因此误报。
- 手机没有键盘统计，手机的 `active` 判定依赖 `screen_on` 与前台变化的组合（见第 5 节）。

## 5. 手机层判定（MVP 简化版）

| 条件 | 状态 |
|---|---|
| 离线 | offline |
| 屏幕亮 且 前台分类在最近 `T.phone_active_window` 内发生变化 | active |
| 屏幕亮 但前台长时间未变 | idle |
| 屏幕灭 且 最近 `T.phone_recent_window` 内有屏幕亮起 | recently_active |
| 屏幕灭 且 无近期亮起 | idle |
| 字段过期 | unknown |

> 手机端"屏幕亮 + 前台变化"是一个较弱的证据，因此在总体结论中**权重低于电脑的键盘活动**。

## 6. 阈值配置（可热更新，存 `settings.thresholds`）

```yaml
thresholds:
  offline_after_seconds: 180          # 心跳超过 3 分钟视为离线
  field_default_ttl_seconds: 120      # 字段默认过期时间
  active_kb_1m: 5                     # 最近 1 分钟键盘 ≥ 5 次视为活动中
  recent_kb_5m: 10                    # 最近 5 分钟键盘 ≥ 10 次视为最近活动
  active_input_window_seconds: 120    # 最近输入在 2 分钟内视为活动中
  recent_input_window_seconds: 900    # 最近输入在 15 分钟内视为最近使用过
  phone_active_window_seconds: 300
  phone_recent_window_seconds: 900
  phone_offline_after_seconds: 1800  # 手机离线阈值（15 分钟一次心跳 ×2，2026-12-18 新增）
```

> 数值为初始建议，需要你实际使用一周后按体感调整。文档中不把它们当作"正确答案"。

## 7. 总体状态（聚合所有设备）

总体结论有四档，文案可在后台自定义：

| 级别 | 默认文案 | 触发条件（按优先级） |
|---|---|---|
| `likely_active` | 很可能正在使用设备 | 任一**电脑**为 active，或手机为 active |
| `recently_active` | 近期使用过设备 | 无 active，但有 recently_active |
| `no_clear_activity` | 目前没有明显活动 | 所有设备为 idle/locked/offline，且至少一台在线 |
| `unknown` | 暂时无法判断 | 所有设备为 unknown，或无任何设备数据 |

**手动覆盖优先**：`presence_state.manual_status` 存在且未过期时，总体结论直接使用手动状态，自动结论仅保留在后台显示。

## 8. 联系提示（contact_hint）

由总体级别与设备细节共同生成：

| 条件 | 提示 |
|---|---|
| 手动状态存在 | 使用手动文案（如"暂时忙碌"） |
| 手机 active | 现在可能在用手机，可以尝试联系 |
| 电脑 active | 电脑正在使用，可能会看到消息 |
| 仅 recently_active | 最近有活动，但目前没有明显操作 |
| 全部 offline/idle/locked | 目前设备均没有活动 |
| 全部 unknown | 状态暂时无法更新 |

文案**不得出现"一定能看到"或"正在看屏幕"**等断言。

## 9. 时间轴事件生成

服务端在状态变化时生成事件，而不是记录每次上报：

| 变化 | 事件 |
|---|---|
| 设备 offline → online | "{设备} 上线" |
| 设备 → active（从非 active） | "{设备} 开始活动" |
| 电脑前台分类变化 | "前台切换至{分类}类应用"（分类，不是应用名） |
| 键盘活动从无到有 | "键盘活动增加"（不含数量） |
| 屏幕锁定/解锁 | "{设备} 已锁定 / 已解锁" |
| 设备 → idle | "{设备} 进入空闲" |
| 手动状态变化 | "状态更新为：{文案}" |

- 事件去抖：同一设备同一类事件 60 秒内只记一次。
- 事件保留由 `retention.activity_hours` 控制。

## 10. 误判与边界

| 场景 | 可能结果 | 缓解 |
|---|---|---|
| 电脑挂机播放视频 | 可能显示 active 或 idle | 前台分类为"娱乐"时降级文案，但不改状态；后续可加规则 |
| 键盘统计软件误计数 | 误报 active | 阈值可调；键盘模块可一键关闭 |
| 手机息屏但仍在后台下载 | 显示 recently_active | 这是设计内的弱证据，文档明确告知 |
| 客户端崩溃未发离线 | 心跳超时后自动 offline | `offline_after` 兜底 |
| 时钟漂移 | 误判过期 | 客户端时钟校正（见 06 第 7 节） |

## 11. 待确认决策

- AN1：电脑播放视频（娱乐类前台）是否应降低"active"判定？（建议：MVP 不做，只在文案上区分）
- AN2：手机端是否在 MVP 就纳入总体判定？（建议：纳入，但权重低于电脑）
- AN3：阈值初始值是否采用第 6 节的建议值？
