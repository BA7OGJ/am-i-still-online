# Personal Presence Dashboard — 实施文档总览

> 状态：**草案 v0.1**，供你逐篇审阅、调整和细分。
> 每篇文档末尾都有「待确认决策」，你的答复直接回写到对应文档即可。

## 文档索引

| 编号 | 文档 | 内容 | 阶段 | 状态 |
|---|---|---|---|---|
| 00 | [00-README.md](00-README.md) | 本总览：目标、范围、里程碑、决策清单 | — | 草案 |
| 01 | [01-reference-study.md](01-reference-study.md) | Sleepy 参考分析：可复用与需替换的设计 | 1 | 草案 |
| 02 | [02-tech-selection.md](02-tech-selection.md) | 技术选型与语言理由 | 1 | 草案 |
| 03 | [03-architecture.md](03-architecture.md) | 系统架构、数据流、隐私流水线 | 2 | 草案 |
| 04 | [04-data-model.md](04-data-model.md) | 数据库结构、字段元模型、保留策略 | 2 | 草案 |
| 05 | [05-api-spec.md](05-api-spec.md) | REST 接口契约、22 字段表与实现状态（SSE 为规划） | 2 | 已对齐实现（阶段 3） |
| 06 | [06-client-protocol.md](06-client-protocol.md) | 客户端上报协议、防重放、补传队列 | 2 | 草案 |
| 07 | [07-activity-analysis.md](07-activity-analysis.md) | 活动状态机与判定规则 | 2 | 草案 |
| 08 | [08-privacy-security.md](08-privacy-security.md) | 隐私边界、公开过滤、威胁模型 | 2 | 草案 |
| 09 | [09-windows-client.md](09-windows-client.md) | Windows 客户端设计 | 3 | 草案 |
| 10 | [10-linux-client.md](10-linux-client.md) | Linux 客户端与窗口适配器 | 3 | 草案 |
| 11 | [11-keyboard-stats.md](11-keyboard-stats.md) | 键盘统计接入协议 | 3 | 草案 |
| 12 | [12-web-ui.md](12-web-ui.md) | Status 页面设计 | 3–4 | 草案 |
| 13 | [13-admin-console.md](13-admin-console.md) | 管理后台与 YAML 批量配置 | 4 | 草案 |
| 14 | [14-mobile-reserved.md](14-mobile-reserved.md) | 手机端接口预留与 Android 方案 | 3–4 | 草案 |
| 15 | [15-deployment.md](15-deployment.md) | Docker Compose、OpenResty、Cloudflare Tunnel | 5 | 草案 |
| 16 | [16-operations.md](16-operations.md) | 安装、升级、卸载、备份、故障排查 | 5 | 草案 |
| 17 | [17-testing.md](17-testing.md) | 测试矩阵与验收标准 | 5 | 草案 |
| 18 | [18-linux-client-development.md](18-linux-client-development.md) | Linux 实机开发与调试指南 | 3 | 已过期（范围已收缩，见 `clients/linux/HANDOFF.md`） |
| 19 | [19-ui-guide.md](19-ui-guide.md) | 前端技术栈、设计令牌、主题与定制指南（原根目录 `UI.md`） | 3–4 | 现行 |
| 20 | [20-acceptance-stage3.md](20-acceptance-stage3.md) | 阶段 3 验收清单（原根目录 `ACCEPTANCE-stage3.md`） | 3 | 已验收 |

> 仓库目录结构以 [`../README.md`](../README.md) 的「仓库目录结构」为准；本文档内所有路径都是**仓库相对路径**
> （`clients/core/`、`clients/linux/`、`clients/windows/`）；本地工作副本与仓库同名同层，不再有映射差异。

### 实现状态与接入契约（2026-12-12 起）

| 文档 | 内容 | 状态 |
|---|---|---|
| [api/README.md](api/README.md) | **API 文档入口**：端点清单 + 实现状态矩阵 + 阅读顺序（规格仍以 `05` 为准） | 现行 |
| [clients/README.md](clients/README.md) | **客户端接入契约（唯一权威）**：鉴权头、`seq` 幂等、四端点、字段 registry、`null` 语义、错误码与退避 | 现行 |
| [clients/android.md](clients/android.md) | Android 接入契约：平台标识、字段子集、队列要求、隐私红线、验收清单 | 已实现（见 clients/android/README.md） |

**推荐阅读顺序**：

1. 先读 `05` §1–§3（通用约定、鉴权、防重放）——这是所有接口的共同前提；
2. 写客户端再读 [clients/README.md](clients/README.md)（唯一权威接入契约）与
   [06](06-client-protocol.md)（本地队列、脱敏、补传）；
3. 写 Android 读 [clients/android.md](clients/android.md)，目录约定见
   [`clients/android/README.md`](../clients/android/README.md)；
4. 写服务端/测试读 `05` §4–§7 与 `backend/tests/test_client_contract.py`；
5. 写管理端读 `05` §6 与 [13](13-admin-console.md)；
6. 查「哪些接口真的能用」直接看 [api/README.md](api/README.md) 的状态矩阵。

## 项目一句话定位

一个**由设备所有者自主控制**的个人状态页：朋友打开公开页面，能大致判断你现在是否在用手机/电脑、是否适合联系。它不是监控系统，不记录输入内容，不暴露隐私细节。

## 我的总体见解（请重点审阅）

### 1. 最大的设计风险不是技术，是"误导"

状态页最怕的是**语义撒谎**：手机没电、客户端被杀、宏失效，页面却一直显示"在线"。因此我把"新鲜度（freshness）"放在一等公民位置：

- 每个字段、每台设备、每个总体状态都带 `updated_at`。
- 超过阈值自动降级为 `Stale`，超过更长阈值变为 `Unknown`。
- 页面必须能说出"这个信息是 N 分钟前的"。

这一点直接继承自参考项目分析中的第 7 号问题。

### 2. 设备在线 ≠ 本人在用

"Windows 开机"和"我在用电脑"是两回事。活动判定必须综合屏幕、前台、键盘、最近输入时间，并且**只输出"很可能/近期/没有明显活动/无法判断"这类粗粒度结论**，文案上绝不写"正在看屏幕"。

### 3. 键盘统计是最敏感的数据，接入方式要收窄

- 只接受**聚合计数 + 时间戳**，协议上没有字段能承载字符。
- 外部统计软件通过 **本地回环 HTTP** 或 **本地 stdin 管道** 推送，由客户端做二次聚合后才上传。
- 服务端拒绝任何未声明的字段（严格 schema，`extra=forbid`）。这样即使统计软件出错，也无法把按键内容带上来。

### 4. 公开/私有过滤必须在服务端做，不能只靠前端

前端隐藏不是隐私。公开 API 的序列化器必须是**白名单**式（只输出明确标记为 Public 的字段），而不是黑名单式（隐藏已知的敏感字段）。新增字段默认是 Private。

### 5. 不要过早做"可配置一切"

第 5 节要求的"字段元模型"容易变成过度设计。我的建议：**字段定义存数据库，但核心字段（状态、电量、CPU、前台应用等）由代码内置枚举，自定义字段只能选择预定义类型，不允许任意 JSON 结构**。这样可控、可测试，也能防止注入。

### 6. 客户端必须"先本地、后上传"

采集、缓存、补传三层分离。服务端不可用时客户端写入本地 SQLite 队列，恢复后按时间顺序补传，且服务端按 `(device_id, seq)` 去重。这样断网不会造成状态跳变或数据丢失。

### 7. 手机端暂缓，但接口先定

Android 能力最强但权限复杂（UsageStats、无障碍服务都敏感），iOS 几乎无法读前台应用。MVP 只预留 `mobile` 设备类型与字段定义，不做客户端。

### 8. 语言与依赖保持收敛

- 服务端 Python 3.12 + FastAPI + SQLAlchemy，单进程 + SQLite WAL；PostgreSQL 作为可选后端。
- 前端 TypeScript + Vite + Preact，纯静态构建。
- 客户端 Python（psutil 为主），Windows 打包用 PyInstaller，Linux 用 systemd 用户服务。
- 不引入 Redis、消息队列、微服务。

## 里程碑

| 里程碑 | 范围 | 验收 |
|---|---|---|
| **M0 文档** | 本套文档定稿 | 你确认所有"待确认决策" |
| **M1 服务端骨架** | 数据模型、设备注册、Token、上报、公开查询 | pytest 通过；API 契约测试通过 |
| **M2 公开页 MVP** | 状态卡片、手机/电脑卡片、联系提示 | 手动打开页面，数据随上报变化 |
| **M3 Windows 客户端** | 采集、缓存、补传、托盘 | 断网 10 分钟后恢复，数据完整补传 |
| **M4 Linux 客户端** | X11 + GNOME 适配器，其他适配器标记不可用 | Debian/Ubuntu 实机验证 |
| **M5 键盘统计** | 本地接入协议 + 聚合上传 | 验证服务端拒绝任何字符类字段 |
| **M6 实时与活动分析** | SSE、活动状态机、时间轴 | 多访客同时在线，状态变化 ≤10 秒推送 |
| **M7 管理后台** | 设备/Token/字段/规则管理 | 管理员可完成全部配置，无需改代码 |
| **M8 部署** | Docker Compose、OpenResty 站点、Cloudflare Tunnel | 公网 HTTPS 可访问，健康检查通过 |

## 待确认决策（汇总）

| # | 决策 | 我的建议 | 你的答复 |
|---|---|---|---|
| D1 | Windows 客户端语言 | Python + PyInstaller（MVP），后续评估 Rust | |
| D2 | 键盘统计软件的输出形式 | 待你提供（HTTP / 文件 / stdout / 命名管道） | |
| D3 | Linux 桌面环境与显示协议 | 待你提供（GNOME/KDE，X11/Wayland） | |
| D4 | 数据库 | MVP 用 SQLite，接口按 PostgreSQL 兼容设计 | |
| D5 | 实时方式 | SSE（单向足够） | |
| D6 | 是否保留旧 `GET /set` 兼容 MacroDroid | 保留，标记为 legacy | |
| D7 | 公开页是否显示前台应用名 | 默认显示"分类名"（如"工作/通信"），应用名可选开启 | |
| D8 | 活动时间轴保留时长 | 默认 24 小时，可配置 | |
| D9 | 自定义字段范围 | 仅预定义类型 + 显示属性可改，不允许任意结构 | |
| D10 | 部署域名与子路径 | 独立子域名，例如 `status.你的域名` | |

