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
| A. 本地 HTTP 推送 | 外部软件 POST 到 `127.0.0.1:17891/counts` | ★★★ 外部软件支持 HTTP 时首选 |
| B. 本地文件 | 外部软件每 N 秒覆盖写入 JSON 文件，客户端轮询读取 | ★★★ **已实现**（KeyStats），见第 3 节 |
| C. stdin 管道 | 外部软件作为子进程，逐行输出 JSON | ★★ 需要其支持管道 |
| D. 命名管道（Windows）/ Unix socket（Linux） | 本地进程间通信 | ★ 实现复杂 |

**当前实现（Windows）**：**B + A 都在**，由配置 `keyboard.source` 选择：

| `keyboard.source` | 行为 |
|---|---|
| `http`（默认） | 只启动本地回环接收端（第 2 节 A） |
| `keystats` | 只轮询 KeyStats 数据文件（第 3 节 B） |
| `both` | 两者都开 |

两种来源都必须同时满足 `modules.keyboard: true` 与 `keyboard.enabled: true` 才生效。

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

## 3.5 方式 B：KeyStats 累计计数（Windows，已实现）

### 数据来源（两种发行版都支持，按 `source_path` 自动识别）

KeyStats 有两种数据形态，客户端都能只读接入；把 `source_path` 指到**文件或 `Data` 目录**均可。

| 形态 | 数据位置 | 只读的列/键 |
|---|---|---|
| **SQLite**（v1.0.2 安装包，实机确认） | `<安装目录>\Data\key-stats.db`（WAL 模式） | `minute_buckets.total_count`（当日求和） |
| JSON（demo 源码版本） | `%LOCALAPPDATA%\KeyStats\daily_stats.json` | `date` + `keyPresses` |

SQLite 版表结构（v1.0.2）：`minute_buckets(bucket_start_utc, keymap_version, counts BLOB,
total_count, updated_at_utc)` 与 `rollup_10m(...)`。**逐键次数存在 `counts` BLOB 里**，
本项目只执行一条 SQL：

```sql
SELECT COALESCE(SUM(total_count), 0) FROM minute_buckets WHERE bucket_start_utc >= <今天0点>
```

`counts` 永远不出现在 SQL 或 Python 变量里；连接用 `mode=ro` 只读打开（WAL 只读连接由 SQLite
支持），不写、不 checkpoint、不改对方数据文件。JSON 版则用 `object_pairs_hook` 在解析阶段丢弃
`keyPressCounts` / `appStats`，只留 `date` 与 `keyPresses`。

> **注意**：两种形态都只提供「累计总量」，没有事件流，所以「一分钟内敲了几下」要靠采样差值算
> （见下一节）。KeyStats 自身写库有节奏（实测有输入时几秒到一分钟内落盘），因此**展示会略有延迟**，
> 且一次落盘可能包含多秒的敲击——速率会按实际窗口折算，不夸大不缩小。

### 从「累计总量」到「一分钟内次数」

只有累计值，没有事件流，因此用**采样差值**：

```text
每 collect_interval_seconds（默认 10–15 秒）读一次 (now, 累计值)
保留最近若干样本 ──▶ 取「不晚于 now - 窗口」的最后一个样本作参考
窗口内次数 = 当前累计 - 参考累计
速率 kpm   = 窗口内次数 × 60 / (now - 参考样本时刻)
active     = 速率 kpm >= 阈值（默认 50）
```

为了不撒谎，以下情况**一律返回不可用（unknown）**，绝不用 0 或旧值填充：

| 情况 | 判定 | 原因 |
|---|---|---|
| 窗口还没跑满（启动后不足一个窗口） | unknown | 没有可比基线 |
| 累计计数回退（跨天重置 / KeyStats 重启） | unknown，重建基线 | 差值会变负，不能当"没敲" |
| 文件不存在 / 非法 JSON / 非 UTF-8 / 超过 4 MB | unknown | 读取失败不猜 |
| `date` 不是今天 | unknown | 昨天的总数不能当今天用 |
| 相邻样本间隔 > 2 × 窗口 | unknown | 中间漏采，差值不再代表这一窗口 |

同一轮采集里两个字段共用一次采样与一次判定（同一 `now` 幂等），不会把同一次增长重复计入。

### 输出到服务端（只有两个值）

| 字段键 | 类型 | 隐私 | TTL | 含义 |
|---|---|---|---|---|
| `keyboard_active` | boolean | **public** | 120s | 窗口内累计敲击是否达到阈值（默认 60 秒 ≥ 50 次） |
| `keyboard_rate_kpm` | float | private | 120s | 每分钟敲击速率（两位小数） |

- 这两个值走普通的 `POST /devices/{id}/fields`（与 CPU/内存同一条通道），**不新增接口**；
  服务端字段定义在 `backend/app/db/seed.py`，取值范围在 `app/ingest/values.py::RANGES`。
- `keyboard_rate_kpm` 按「新增字段默认 private」只存储、不对外输出；想让公开页看到速率，
  去管理台「键值」页把隐私改成 `public`（不建议：速率比布尔值更接近原始行为）。
- 服务端活动判定把 `keyboard_active=true` 当作与 `keyboard_last_1m` 达阈值**同级**的 ACTIVE 证据
  （`backend/app/analysis/engine.py`，见 `07` §4）。
- 公开页仍只展示**等级**：有 `keyboard_last_1m` 时按次数分档，没有次数但有 `keyboard_active`
  时按布尔值兜底（`frontend/src/lib/format.ts::keyboardLevel`）。

### 配置项（`docs/06` 客户端配置 / `config.example.yaml`）

```yaml
modules:
  keyboard: true          # 开关一：模块
keyboard:
  enabled: true           # 开关二：通道（两个必须同时为 true）
  source: keystats        # http | keystats | both
  # SQLite 版（v1.0.2 安装包）指到 .db 或其 Data 目录；JSON 版指到 daily_stats.json。
  source_path: 'I:\KeyStats-V1.0.2-full-win-x64\Data\key-stats.db'
  active_threshold_per_minute: 50   # 1–100000
  active_window_seconds: 60         # 60–3600
```

Windows 端提供**图形配置界面**（不需要手改 YAML）：

```powershell
presence-client config-gui            # 打开配置窗口（tkinter，标准库）
presence-client config-gui --config <path>   # 指定配置文件
```

界面只改 `keyboard` 段的上述键与 `modules.keyboard`（一个「启用键盘接入」复选框同时写两处），
其余配置原样保留；保存为「临时文件 + `os.replace`」原子写入，坏 YAML 不会被覆盖，
路径里出现 `pst_`（Token 前缀）会直接拒绝。**注意**：保存是重新序列化整份 YAML，
只有文件开头的注释块会被保留（那里写着「Token 不进本文件」），段内注释不保留；
没有改动时不会重写文件。

### 未覆盖 / 需要所有者做的

- ⏸ **实机**：KeyStats 真实运行时，公开页在连续敲击后 1 分钟内变为「活跃」；
  停手 1 分钟后回落（阈值默认 50 次/分，可按需调）。
- ⏸ **实机**：跨天（0 点）后第一分钟内显示 unknown（等待新基线），而不是报 0。
- KeyStats 未运行时文件是上一状态：日期仍是今天且总数不再增长 → 速率趋近 0，会被判为「不活跃」，
  这是"我们唯一能看到的事实"，不是伪造；如果需要"来源进程活着"的更强语义，
  应在下一轮加「KeyStats 进程存在性」检查。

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

方式 A（HTTP 推送）：

- [x] ✅ 自动化：客户端收到含字符串字段的 JSON 时整包拒绝。
- [x] ✅ 自动化：服务端收到额外字段时返回 422，且不写库。
- [x] ✅ 自动化：键盘关闭后，端口不监听。
- [ ] ⏸ 实机：外部软件停止后 2 分钟，字段显示 unavailable/unknown。
- [x] ✅ 自动化：上报 payload 中无任何字符或序列信息（schema 无承载字段）。

方式 B（KeyStats 累计计数，本轮新增）：

- [x] ✅ 自动化：解析阶段丢弃 `keyPressCounts` / `appStats`，结果对象里只剩 `total` 与 `reason`
  （`clients/windows/tests/test_keyboard_collector.py::test_parse_result_carries_no_key_names`）。
- [x] ✅ 自动化：昨天 / 非法 JSON / 非 UTF-8 / 超 4 MB / 计数为负 → unavailable，不产生 0 值。
- [x] ✅ 自动化：窗口未跑满、计数回退、采样中断 → unavailable；窗口跑满后按差值给出布尔值与速率。
- [x] ✅ 自动化：缺任一开关（`modules.keyboard` / `keyboard.enabled`）或 `source: http` 时不产出这两个字段。
- [x] ✅ 自动化：服务端接收 `keyboard_active`（public，公开页可见）与 `keyboard_rate_kpm`
  （private，公开页不可见）；非数值 / 越界 → 422。
- [x] ✅ 自动化：活动判定把 `keyboard_active=true` 判为 ACTIVE，过期后不再作为证据。
- [ ] ⏸ 实机：连续敲击后 1 分钟内公开页显示「活跃」，停手 1 分钟后回落。
- [ ] ⏸ 实机：跨天后第一分钟显示未知（等新基线），不报 0。

## 11. 待确认决策

- K1：~~你的键盘统计软件是什么？输出形式是 HTTP、文件、还是 stdout？~~ → **已确定（2026-12-12）**：
  KeyStats。实测安装版 v1.0.2 用 **SQLite**（`<安装目录>\Data\key-stats.db`，WAL 模式），
  demo 源码版用 JSON（`%LOCALAPPDATA%\KeyStats\daily_stats.json`）；两种形态都按第 3.5 节
  的方式 B 接入，`source_path` 自动识别；方式 A（HTTP 推送）保留，`keyboard.source` 可切换。
- K2：统计周期默认 15 分钟是否合适？→ 方式 B 的判定窗口改为 **60 秒**（`active_window_seconds`），
  与「一分钟内 50 次」的默认阈值配套；HTTP 子通道的 `window_seconds` 仍是 900。
- K3：公开页是否显示"键盘活跃等级"（如"活跃/一般/很少"）？→ 已按建议实现：只显示等级，
  不显示次数；方式 B 只提供布尔值兜底（见第 3.5 节末）。

## 3.6 平均敲击速度（`keyboard_avg_kpm`，2026-12-12 新增）

所有者要求「上传平均敲击速度，由客户端**一分钟采样一次再计算**」，用于条件文案（例如
「奋笔疾书」/「干不动一点」，见 `docs/05` §7.5）。

- **采样周期**：`keyboard.sample_seconds`（默认 60，允许 30–600）。每满一个周期结算一次：
  `平均速度 = 周期内累计增量 × 60 / 实际跨度`，保留 1 位小数；
- **周期内不重算**：同一周期里多次采集返回**上一次结算的结果**（不是每 10 秒刷一个新数字），
  这样"一分钟一个点"的语义才成立，也不会撞服务端的 `min_interval_seconds = 60`；
- **不可用语义**：周期未满、累计计数回退、来源不可用、采样中断（跨度 > 2×周期）→ `unavailable`，
  **不用 0 冒充**；只有「整整一分钟没敲」才是真实的 `0.0`；
- **时间戳**：字段走普通 `POST /fields`，请求里的 `observed_at` 就是采样时刻；
  客户端本地还在 `status()["keyboard"]` 里记 `avg_kpm` / `avg_settled_at` 便于排错；
- 与既有 `keyboard_rate_kpm` 的区别：后者是**滑动窗口实时速率**（每轮采集都重算），
  前者是**一分钟粒度的平均值**（给条件文案用）。两者独立上报、互不影响。

> 服务端字段定义：`keyboard_avg_kpm`（float, private, ttl 120, min_interval 60）。
> `keyboard.sample_seconds` 取值 30–600，可在 `config-gui` 客户端配置窗口里直接改（v0.8 起）。
