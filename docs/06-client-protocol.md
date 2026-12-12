# 06 — 客户端协议与本地行为

> 三端（Windows / Linux / 未来 Android）的**统一接入契约**（鉴权头、`seq` 幂等、四个上报端点、
> 字段 registry、`null` 语义、错误码与退避）见 [clients/README.md](clients/README.md)。
> 本文件只描述客户端的本地行为：采集、脱敏、队列、调度与配置，不再单独定义协议。
> Android 专属契约见 [clients/android.md](clients/android.md)。

## 1. 客户端职责边界

客户端**只做三件事**：采集、脱敏聚合、可靠上报。

- 不做状态判断（判断在服务端 `analysis` 模块完成，保证各平台结论一致）。
- 不做公开过滤（公开过滤在服务端完成）。
- 不保存除本地队列外的任何历史。

## 2. 客户端核心（client-core）

跨平台共享模块：

| 模块 | 职责 |
|---|---|
| `config` | 读取 YAML 配置，校验，支持热重载 |
| `collectors/` | 采集接口定义（平台适配器实现它） |
| `sanitizer` | 前台应用映射、标题/路径/URL 过滤、长度截断 |
| `aggregator` | 键盘计数窗口、CPU/内存平滑、字段节流 |
| `queue` | 本地 SQLite 待发送队列 |
| `uploader` | HTTPS 发送、重试、退避、时钟校正 |
| `scheduler` | 心跳、采集、上报的节拍 |
| `status` | 本地状态查看接口（仅 127.0.0.1） |
| `logging` | 结构化日志，脱敏 |

## 3. 采集适配器接口

每个采集项实现同一接口，平台差异只在实现内：

```python
class Collector(Protocol):
    key: str                         # 对应服务端字段键
    interval_seconds: int            # 采集间隔
    def collect(self) -> CollectResult: ...

@dataclass
class CollectResult:
    value: Any | None                # None 表示不可用
    quality: Literal["ok", "unavailable", "permission_denied", "error"]
    reason: str | None               # 不可用原因（仅用于本地日志）
```

**规则**：不可用时 `value = None`，`quality` 如实标注。**禁止**在失败时返回上一次的值冒充新值。

## 4. 本地脱敏规则

| 原始数据 | 处理 |
|---|---|
| 前台窗口标题 | **默认不读**（`show_window_title: false` 时连 `GetWindowTextW` 都不调用）。打开后必须经 `sanitize_window_title`：命中敏感词 / 含路径分隔符或 URL / 无可展示字符 → 整条丢弃；去扩展名与「文档 - 应用名」后缀；截断 40 字符。清洗结果作为 `foreground.title` 上报（所有者 2026-12-11 决定） |
| 进程完整路径 | **丢弃**，仅保留可执行文件名 |
| 进程名 | 经 `app_map` 映射为 `display_name` + `category`；未映射的按 `default_category` 归类，`display_name` 为"其他应用"（可配置是否显示原名，默认否） |
| 浏览器 URL | 不采集 |
| 命令行参数 | 不采集 |
| Wi-Fi SSID/BSSID | 不采集，仅输出 `wifi`/`mobile`/`none` |
| 键盘 | 只读取外部统计软件输出的计数（见 11） |

应用映射示例（用户配置）：

```yaml
app_map:
  Code.exe:          { display: "VS Code",  category: work }
  WindowsTerminal.exe: { display: "Terminal", category: work }
  msedge.exe:        { display: "Browser",  category: browse }
  chrome.exe:        { display: "Browser",  category: browse }
  WeChat.exe:        { display: "微信",     category: chat }
  steam.exe:         { display: "游戏",     category: entertainment }
hidden_apps:
  - "ShellExperienceHost.exe"
  - "SearchHost.exe"
default_category: other
show_unmapped_name: false
```

`hidden_apps` 命中时，前台字段视为 `foreground = null`（表示"无可展示前台"），不是"未知"。

## 5. 上报流程

```
采集 ──▶ 脱敏聚合 ──▶ 写入本地 queue（事务）
                          │
             uploader 按 seq 顺序取出
                          │
             POST /fields（带 X-Timestamp / X-Nonce）
                          │
          ┌───────────────┼────────────────┐
        2xx/201          409(重复)        5xx / 网络错误
          │               │                 │
     删除队列项        删除队列项       指数退避，保留队列项
```

### 5.1 序号 seq

- 客户端持久化一个单调递增的 `seq`（存本地 SQLite），重启后从 `max(已发送) + 1` 继续。
- 服务端以 `(device_id, seq)` 去重：相同 seq 再次到达返回 `409`，客户端视为成功。

### 5.2 合并与节流

- 同一采集周期内所有字段合并为一条 `fields` 请求，减少请求数。
- 值未变化的字段仍需周期性上报（用于刷新 `observed_at`），但上报间隔不低于 `min_interval_seconds`。
- 每个字段的 `min_interval_seconds` 由服务端字段定义下发，客户端不得自行缩短。

## 6. 离线与补传

| 场景 | 行为 |
|---|---|
| 服务端不可达 | 数据写入 queue，最多保留 `max_queue_items`（默认 2880，约 24 小时的 30 秒心跳量） |
| 队列溢出 | 丢弃最旧的**心跳**与**同字段的重复上报**，保留最新值；**不丢离线事件** |
| 网络恢复 | 按 seq 顺序补传，但最多补传最近 `max_backfill` 条（默认 200）；更旧的直接丢弃，只发送当前快照 |
| 补传时的时间 | 每条携带原始 `observed_at`，服务端据此计算新鲜度；`received_at` 为服务端时间 |

**关键决策**：补传的目的是"让状态尽快恢复正确"，而不是"完整还原历史"。因此补传到服务端后，服务端只用**最新 observed_at** 更新当前值，历史时间轴则按事件生成。

## 7. 时钟

- 客户端每次心跳响应中读取 `server_time`，计算偏移 `offset = server_time - local_time`。
- 当偏移 > 60 秒时，客户端在上报的 `observed_at` 中加上 `offset` 修正。
- 若偏移 > 120 秒，本地日志报警，并且**暂停上报**直到时钟同步（避免被服务端判为重放而拒绝）。

## 8. 重试与退避

| 错误 | 策略 |
|---|---|
| 网络超时 / 连接失败 | 指数退避：5s → 10s → 30s → 60s → 300s（上限） |
| 401 | 停止上报，提示 Token 失效，等待用户更新配置 |
| 403（设备停用） | 暂停上报，每 10 分钟探测一次 |
| 422 | 记录错误字段，丢弃该条（说明客户端 bug），不无限重试 |
| 429 | 读取 `Retry-After` 等待 |
| 503 | 同网络错误处理 |

## 8.1 内网明文部署（`allow_private_http`）

自部署在内网（如 `http://10.2.3.27:8081/api/v1`）通常没有 TLS 证书，而客户端默认
**只允许 `127.0.0.1` / `localhost` 使用 http**。要接入这类实例，需在 `server` 段显式打开开关：

```yaml
server:
  base_url: http://10.2.3.27:8081/api/v1
  allow_private_http: true      # 默认 false
```

- 只对**私有网段**生效：`10/8`、`172.16/12`、`192.168/16`、`100.64/10`（Tailscale 等）、
  IPv6 ULA `fc00::/7`，以及 `.local` / `.lan` / `.home` / `.internal` / `.intranet` 后缀；
- 公网 IP 与普通域名**即使打开该开关也仍然拒绝**——明文只在确实关在局域网里时放行；
- `presence-client init` 对应参数：`--allow-private-http`；
- 能上证书就上证书：这个开关服务的是内网自测与无域名部署，不是给公网用的。

## 9. 本地配置（YAML）示例

```yaml
server:
  base_url: "https://status.example.com/api/v1"
  device_id: "dev_win01"
  token_file: "%APPDATA%/presence/token.dat"   # 不写在配置文件里
  verify_tls: true

heartbeat_seconds: 30
collect_interval_seconds: 15
log_level: info                                 # debug/info/warning/warn/error

modules:
  cpu: true
  memory: true
  disk: false
  gpu: false            # 保留项：服务端已移除该字段、客户端无采集器，开启也不上报
  foreground: true
  screen_lock: true
  network: true
  last_input: true
  uptime: true
  keyboard: false       # 默认关闭，需显式启用

queue:
  path: "%LOCALAPPDATA%/presence/queue.db"
  max_items: 2880
  max_backfill: 200

keyboard:               # 与 modules.keyboard 同时为 true 才生效
  enabled: false
  source: http              # http | keystats | both（keystats = 只读 KeyStats 累计计数文件）
  source_path: '%LOCALAPPDATA%\KeyStats\daily_stats.json'
  active_threshold_per_minute: 50   # 1–100000
  active_window_seconds: 60         # 60–3600（窗口太短会让阈值失去意义）
  sample_seconds: 60                # 30–600，平均敲击速度的采样周期（config-gui 可改）
  listen_host: "127.0.0.1"   # 只允许回环
  listen_port: 17891
  window_seconds: 900
  max_per_second: 5
  max_age_seconds: 120

app_map: { ... }        # 见第 4 节
hidden_apps: [ ... ]
default_category: other
show_unmapped_name: false
```

> 配置是**严格校验**的：出现未知键直接报 `ConfigError`（避免拼错后静默失效），
> `keyboard.listen_host` 只允许 `127.0.0.1`，
> `app_map.*.display` 含路径/URL 字符会被拒绝。
> 写了 Token 明文同样报错 —— Token 只能走 `token_file` 或系统凭据库。

Token 不写入配置文件，而是放在系统凭据存储（Windows：Credential Manager；Linux：Secret Service / 0600 权限文件）。这是"Token 不得写死在客户端源码中"的落实。

## 10. 本地状态查看

- 客户端内置 `127.0.0.1:17890` 只读页面（或 CLI `presence-client status`）。
- 显示：各模块最近采集结果与 quality、队列长度、最近成功上报时间、当前 seq。
- 不显示 Token，不显示窗口标题原文（本地也不保存）。

## 11. 开机自启与进程模型

| 平台 | 方式 |
|---|---|
| Windows | 托盘程序 + 启动文件夹快捷方式（可选）或任务计划程序（用户登录时） |
| Linux | `systemd --user` 服务，`Restart=on-failure` |

## 12. 版本与兼容

- 客户端在 `client_version` 中上报版本。
- 协议变化时通过新字段向后兼容；破坏性变化才升 `/api/v2`。

## 13. 待确认决策

- C1：`max_backfill` 默认 200 是否合适？
- C2：Windows 托盘是否需要"暂停上报 N 分钟"的快捷操作？（建议需要，与"一键停止"互补）
- C3：本地状态页是否必须做，还是 CLI 即可？（建议 CLI 为 MVP，网页版后续）

## 变更记录

| 日期 | 说明 |
|---|---|
| 2026-12-11 | §4 前台标题从「丢弃」改为「默认不读 + 清洗后可选上报」（show_window_title，默认 false） |
| 2026-12-12 | 服务端移除 `gpu_percent` 字段（`backend/app/db/seed.py` 不再内置，启动时清理已删除的内置字段）；客户端 `modules.gpu` 改为保留项（无采集器，开启不上报）。§9 示例注释同步。 |
| 2026-12-12 | §9 键盘配置新增 `source` / `source_path` / `active_threshold_per_minute` / `active_window_seconds` 四个键（docs/11 §3.5 方式 B：只读 KeyStats 累计计数，本地算布尔值与速率）；生效条件仍为 `modules.keyboard` 与 `keyboard.enabled` 同时为 true。 |

