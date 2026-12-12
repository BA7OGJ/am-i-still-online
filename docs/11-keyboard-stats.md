# 11 — 键盘活动统计接入

## 1. 目标与边界

**目标**：把你现有的"键盘敲击计数"软件的**聚合数字**接入本系统，用于活动判定。

**硬性边界**（不可协商）：

| 允许 | 禁止 |
|---|---|
| 时间窗口内的敲击**次数** | 任何字符、按键码、按键名 |
| 最近一次敲击的**时间戳** | 按键序列、时间间隔序列 |
| 窗口长度配置 | 单次按键事件 |
| | 能还原输入内容的任何数据 |

本项目**不实现键盘钩子**。键盘计数由你的外部软件完成，本项目只做"接收、聚合、丢弃原始细节"。

## 2. 接入方式（按优先级推荐）

| 方式 | 说明 | 推荐度 |
|---|---|---|
| A. 本地 HTTP 推送 | 外部软件 POST 到 `127.0.0.1:17891/counts` | ★★★ 最推荐 |
| B. 本地文件 | 外部软件每 N 秒覆盖写入 JSON 文件，客户端轮询读取 | ★★ 通用 |
| C. stdin 管道 | 外部软件作为子进程，逐行输出 JSON | ★★ 需要其支持管道 |
| D. 命名管道（Windows）/ Unix socket（Linux） | 本地进程间通信 | ★ 实现复杂 |

**默认**：A。若外部软件不支持 HTTP，则 B。

## 3. 外部软件输出格式（约定）

外部软件**只需输出以下 JSON**（每次覆盖或每次 POST）：

```json
{
  "schema": "kbd-count/v1",
  "ts": 1765419999,
  "total_in_window": 3120,
  "window_seconds": 900,
  "last_1m": 41,
  "last_5m": 210,
  "last_15m": 690,
  "last_activity_at": 1765419995
}
```

字段规则：

| 字段 | 类型 | 约束 |
|---|---|---|
| `schema` | 字符串 | 必须为 `kbd-count/v1` |
| `ts` | 整数 | 外部软件生成时间（Unix 秒） |
| `total_in_window` | 整数 | ≥ 0，窗口内总次数 |
| `window_seconds` | 整数 | 统计周期，建议 60–3600 |
| `last_1m` / `last_5m` / `last_15m` | 整数 | ≥ 0 |
| `last_activity_at` | 整数或 null | 最近一次敲击时间，无则 null |

**不允许出现的字段**：任何字符串字段（除 `schema`）、任何数组、任何嵌套对象。客户端会整包拒绝未知键。

## 4. 客户端处理流程

```text
外部软件 ──▶ 本地接收（HTTP/文件）
              │
              ├─ 严格校验（schema、类型、范围、禁止未知键）
              ├─ 校验失败 → 丢弃，记录"keyboard_input_rejected"（不记内容）
              ├─ 校验通过 → 更新内存中的最新计数（只保留最后一份）
              │
              └─ 聚合上报周期（默认 30 秒）→ 构造 keyboard 子通道 payload
                     │
                     └─ POST /devices/{id}/keyboard（见 05 第 4.4 节）
```

- **只保留最新一份计数**，不在客户端积累时间序列。
- 上报频率与心跳对齐，不额外增加请求。
- 键盘模块关闭时，本地接收端口不监听，外部软件的请求直接连接失败。

## 5. 本地接收端实现要点

- 仅监听 `127.0.0.1`，拒绝 `0.0.0.0` 绑定。
- 仅接受 `POST /counts`，`Content-Type: application/json`，体积 ≤ 1 KB。
- 可选共享密钥头 `X-Local-Key`（防止同机其他程序伪造），密钥存于客户端配置。
- 频率限制：每秒 ≤ 5 次，超出则丢弃。
- 不写日志原始 body，只记录"接收/拒绝"与计数。

## 6. 服务端处理

- `POST /api/v1/devices/{id}/keyboard` 使用独立 schema：

```python
class KeyboardCount(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seq: int = Field(ge=0)
    window_seconds: int = Field(ge=60, le=3600)
    total_in_window: int = Field(ge=0, le=10_000_000)
    last_1m: int = Field(ge=0, le=100_000)
    last_5m: int = Field(ge=0, le=500_000)
    last_15m: int = Field(ge=0, le=1_500_000)
    last_activity_at: int | None = None
```

- 任何额外字段 → 422；任何字符串字段（除 schema 外不存在）→ 422。
- 合理性校验：`last_1m ≤ last_5m ≤ last_15m`，违反则 422（说明外部软件有误）。
- 存储：只更新 `device_fields` 中 `keyboard_*` 字段，**不保存历史计数序列**。

## 7. 字段定义（服务端）

| 字段键 | 类型 | 隐私 | TTL |
|---|---|---|---|
| `keyboard_total_in_window` | integer | private | 120s |
| `keyboard_last_1m` | integer | public | 120s |
| `keyboard_last_5m` | integer | private | 120s |
| `keyboard_last_15m` | integer | private | 120s |
| `keyboard_last_activity_at` | timestamp | private | 120s |

公开页只展示 `keyboard_last_1m` 的**等级**（如"活跃/一般/很少"），而不是精确数字（见 12 第 3 节）。

## 8. 关闭与不可用

| 状态 | 表现 |
|---|---|
| 键盘模块关闭（配置） | 不监听端口；服务端对应字段不再更新；活动判定降级（见 07） |
| 外部软件未运行 | 客户端收不到计数，`quality=unavailable`；页面不显示键盘指标 |
| 外部软件输出非法 | 丢弃并计数，`quality=error`；不影响其他字段 |

**保证**：键盘不可用时，其他所有功能照常运行。

## 9. 外部软件接入示例

Python 示例（外部统计脚本侧）：

```python
import json, time, urllib.request

def push(counts: dict):
    req = urllib.request.Request(
        "http://127.0.0.1:17891/counts",
        data=json.dumps(counts).encode(),
        headers={"Content-Type": "application/json", "X-Local-Key": "<本地密钥>"},
        method="POST",
    )
    urllib.request.urlopen(req, timeout=2)
```

> 注意：示例仅演示格式。你的统计软件若已经能输出计数，只需把它的输出转换成上述 JSON 即可；**不要让统计软件把按键本身交给本项目**。

## 10. 验收标准

- [ ] 客户端收到含字符串字段的 JSON 时整包拒绝。
- [ ] 服务端收到额外字段时返回 422，且不写库。
- [ ] 键盘关闭后，端口不监听，服务端字段不更新，页面无键盘指标。
- [ ] 外部软件停止后 2 分钟，字段显示 unavailable/unknown。
- [ ] 抓包检查：上报 payload 中无任何字符或序列信息。

## 11. 待确认决策

- K1：你的键盘统计软件是什么？输出形式是 HTTP、文件、还是 stdout？（**决定接入方式，请务必告知**）
- K2：统计周期默认 15 分钟是否合适？
- K3：公开页是否显示"键盘活跃等级"（如"活跃/一般/很少"）？（建议：显示等级，不显示数字）
