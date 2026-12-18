# 13 — 管理后台

## 1. 定位

仅所有者使用的配置界面。所有业务规则都由服务端保证，后台只是操作入口。后台的每一个写操作都要：

1. 通过管理员鉴权；
2. 经过服务端 schema 校验；
3. 写入审计日志；
4. 必要时通过 SSE 推送给公开页。

## 1.1 阶段 3 实况（2026-12-12）

已交付一个**独立的管理台静态页** `frontend/admin.html`（Preact，与公开页完全解耦，
只通过 `/api/v1/admin/*` 通信）。本期实现的能力：

| 已实现 | 依赖接口 |
|---|---|
| 管理员 Token 登录（Bearer；会话只存 `sessionStorage`，关标签即失效） | `GET /api/v1/admin/session` |
| 状态总览（自动判定 / 手动状态 / 隐私模式 / 设备数 / 服务端阶段） | `/session`、`/presence` |
| 隐私模式开关、一键停止与恢复上报 | `POST /controls/privacy-mode`、`/controls/pause-reporting` |
| 手动状态覆盖（状态 + 备注 + 清除） | `PUT/DELETE /presence/manual` |
| 设备新建、改名、排序、启用/停用、公开/隐藏 | `GET/POST/PATCH /devices` |
| Token 签发（明文只返回一次）与撤销、最近使用时间 | `/devices/{id}/tokens`、`/tokens/{id}/revoke` |
| 资料 / 主题 / 公开内容开关 / 键盘通道设置 | `PUT /settings/{key}` |
| **键值管理**：字段列表、三档隐私（公开/仅存储/停用）、ttl 与最小间隔、自定义字段删除 | `GET/PATCH/DELETE /admin/fields` |
| **界面在线编辑**：资料、配色、公开开关、刷新速度与去抖，带预览 | `PUT /settings/{key}` |
| 阈值只读展示 | `GET /settings` |

**仍未实现（属阶段 4+）**：自定义字段**新增**（`POST /admin/fields`，当前只能停用/删除）、
应用白名单编辑、审计日志、数据导出与清空、状态文案编辑、阈值在线编辑、SSE 实时推送、
设备删除（`DELETE /admin/devices/{id}`）。

界面定制（配色、布局、新增面板）见根目录 [`docs/19-ui-guide.md`](../docs/19-ui-guide.md)。

## 2. 功能模块

| 模块 | 功能 | 对应接口（见 05 第 6 节） |
|---|---|---|
| 仪表盘 | 设备在线情况、最近上报、队列异常、当前总体状态 | `GET /admin/devices`、`GET /admin/presence` |
| 设备管理 | 新建、改名、排序、启用/停用、公开/隐藏、删除 | `/admin/devices` |
| Token 管理 | 生成、显示前缀、撤销、查看最近使用时间 | `/admin/devices/{id}/tokens`、revoke |
| 字段管理 | 列表、新增自定义字段、修改展示属性、隐私级别、TTL | `/admin/fields` |
| 采集开关 | 按设备、按模块开关（仅影响客户端配置下发与服务端接受范围） | `/admin/settings`（`modules`） |
| 字段公开权限 | 逐字段切换 public/private/hidden，预览公开页效果 | `PATCH /admin/fields/{key}` |
| 前台应用白名单 | 新增/删除 `hidden_apps`，查看未映射应用（仅计数，不显示名） | `/admin/settings`（`foreground`） |
| 应用名称映射 | `process → display/category` 编辑 | 同上 |
| 键盘统计设置 | 开关、统计窗口、是否公开等级 | `/admin/settings`（`keyboard`） |
| 状态判断阈值 | 第 07 文档第 6 节的所有阈值，附带"如何影响判定"说明 | `/admin/settings`（`thresholds`） |
| 自动状态规则 | 启用/停用某条判定规则，调整文案 | `/admin/settings`（`status_labels`） |
| 页面主题 | 强调色、明暗、卡片透明度、头像 | `/admin/settings`（`theme`） |
| 活动记录保留 | 保留小时数（1–720） | `/admin/settings`（`retention`） |
| 数据导出 | JSON / CSV，选择范围，不含 Token 哈希 | `POST /admin/data/export` |
| 数据清空 | 选择范围，输入 `PURGE` 确认 | `POST /admin/data/purge` |
| 手动状态覆盖 | 选择状态 + 备注 + 过期时间 | `PUT /admin/presence/manual` |
| 一键控制 | 停止上报 / 隐藏所有设备 / 隐私模式 | `/admin/controls/*` |
| 审计日志 | 查看管理操作历史 | `GET /admin/audit` |

## 2.1 键值管理（阶段 3 追加，2026-12-12）

管理台新增「键值」页，对应 `GET/PATCH/DELETE /api/v1/admin/fields`：

- 列出服务端可接收的全部字段（`key` / 名称 / 类型 / 私密级别 / 新鲜度 ttl 与最小间隔）；
- 隐私三档：**公开**（进公开页）、**仅存储**（落库但不对外）、**停用**（上报直接拒收，值保留，可恢复）；
- 内置字段只允许停用不允许删除——内置表由代码维护，删了下次启动会被重新种回来；
- 自定义字段可以删除，删除时一并清掉 `device_fields` 里的历史取值，并回报删除条数；
- 服务端不再注册 `gpu_percent`：两个客户端都没有 GPU 采集器，留着只会让人以为"可以上报"。

## 2.2 界面在线编辑（阶段 3 追加，2026-12-12）

管理台新增「界面」页，把展示相关设置集中在一页，**改完即时生效**（无需重启、无需重新部署）：

| 分组 | 可改内容 | 保存方式 |
|---|---|---|
| `profile` | 昵称、头像文字、签名 | `PUT /admin/settings/profile` |
| `theme` | 主色、辅色、背景类型与取值、遮罩浓度、卡片不透明度 | `PUT /admin/settings/theme` |
| `public_options` | 公开应用名 / 窗口标题 / 时间轴 / 键盘等级 | `PUT /admin/settings/public_options` |
| `public_page` | 刷新间隔（3–300 秒）、去抖开关、稳定时长、抖动阈值 | `PUT /admin/settings/public_page` |

- 服务端设置是**整组替换**语义，页面每次提交都带上整组字段；文本框在失焦时提交。
- 右侧预览只反映配色与文案；真实卡片还受公开开关与字段新鲜度影响。
- 数值输入会夹在允许范围内；空值/非数字不提交，避免"改了没反应"。

## 3. 界面结构

```
/admin
├── 登录
├── 仪表盘
├── 设备
│   └── 设备详情（Token / 字段覆盖 / 模块开关）
├── 字段
├── 状态与规则（阈值、文案、手动覆盖）
├── 应用映射（白名单、名称映射）
├── 键盘统计
├── 外观（主题）
├── 数据（保留、导出、清空）
├── 一键控制（醒目、带确认）
└── 审计
```

- 一键控制放在独立页面并使用红色警示样式，每个操作需二次确认。
- 手动状态覆盖在仪表盘顶部提供快捷入口，一次点击即可设置"暂时忙碌"等。

## 4. YAML / JSON 批量管理

### 4.1 目标

支持导出当前配置为 YAML，编辑后导入。覆盖：设备（不含 Token）、字段定义、应用映射、阈值、文案、主题、保留策略。

**不包含**：Token、管理员密码、客户端本地路径（这些只能通过界面或本地命令设置）。

### 4.2 文件结构

```yaml
# config/presence.yaml
version: 1

profile:
  nickname: "森林"
  bio: "现在可能在忙，发消息我会尽快看"
  avatar_url: "/static/avatar.png"

devices:
  - slug: windows-desktop
    display_name: "Windows 主机"
    kind: desktop
    platform: windows
    sort_order: 1
    visible_public: true
    enabled: true

  - slug: linux-workstation
    display_name: "Linux 工作站"
    kind: desktop
    platform: linux
    sort_order: 2
    visible_public: true
    enabled: true

  - slug: phone
    display_name: "手机"
    kind: phone
    platform: android
    sort_order: 0
    visible_public: true
    enabled: false          # 尚未启用

fields:
  - key: cpu_percent
    label: "CPU"
    value_type: percentage
    privacy: private
    ttl_seconds: 120
    min_interval_seconds: 15
  - key: foreground
    label: "当前应用"
    value_type: structured
    privacy: public
    ttl_seconds: 300

foreground:
  default_category: other
  show_unmapped_name: false
  hidden_apps:
    - ShellExperienceHost.exe
    - SearchHost.exe
  app_map:
    Code.exe:            { display: "VS Code",  category: work }
    WindowsTerminal.exe: { display: "Terminal", category: work }
    msedge.exe:          { display: "Browser",  category: browse }
    WeChat.exe:          { display: "微信",     category: chat }

thresholds:
  offline_after_seconds: 180
  phone_offline_after_seconds: 1800
  active_kb_1m: 5
  recent_kb_5m: 10
  active_input_window_seconds: 120
  recent_input_window_seconds: 900

status_labels:
  likely_active:      "很可能正在使用设备"
  recently_active:    "近期使用过设备"
  no_clear_activity:  "目前没有明显活动"
  unknown:            "暂时无法判断"

theme:
  accent: "#7c9cff"
  mode: dark
  card_alpha: 0.6

retention:
  activity_hours: 24

public_options:
  show_timeline: true
  show_app_name: false
  show_keyboard_level: true
```

### 4.3 导入流程

```text
上传 YAML
  → 解析（safe_load，禁止自定义标签）
  → schema 校验（Pydantic）
  → 生成差异预览（新增 / 修改 / 删除 / 无变化）
  → 管理员确认
  → 事务写入 + 审计
  → 如涉及公开内容，通过 SSE 推送
```

- **必须先预览**，不允许直接覆盖。
- 删除操作需要在预览中显式勾选 `allow_delete: true`，默认不删。
- 导入失败整体回滚，不做部分写入。
- YAML 文件大小限制 256 KB，禁止锚点/别名膨胀（`yaml.safe_load` 后检查节点数）。

### 4.4 导出

- `GET /admin/config/export?format=yaml` 返回当前配置（脱敏）。
- 导出内容与导入格式一致，可直接做版本管理（建议放入 （已删除的 `config/`） 并提交到私有仓库）。

## 5. 安全要求

- 所有管理页面需要有效会话。
- 写操作使用 `POST/PUT/PATCH/DELETE`，并校验 `Origin` 头（CSRF 防护，若使用 Cookie）。
- 会话过期后前端自动跳转登录，不保留敏感数据在 localStorage。
- 后台与公开页分开打包，公开页 bundle 中不包含管理代码。
- 后台页面不允许通过 URL 参数直接执行危险操作（如 `?action=purge`）。

## 6. 实施顺序（阶段 4）

| 步骤 | 内容 |
|---|---|
| 1 | 登录 + 仪表盘（只读） |
| 2 | 设备与 Token 管理 |
| 3 | 手动状态覆盖 + 一键控制（高优先级，日常会用） |
| 4 | 字段与隐私级别管理 |
| 5 | 应用映射与阈值 |
| 6 | 主题与保留策略 |
| 7 | 导入/导出 YAML |
| 8 | 数据清空与审计视图 |

> 第 3 步前置是因为"手动状态"与"一键控制"是日常最需要的功能；批量 YAML 放最后，因为它依赖前面所有模块的校验逻辑。

## 7. 待确认决策

- A-1：管理后台是否与公开页同域（`/admin`），还是独立子域名？（建议：同域路径 + Cloudflare Access）
- A-2：YAML 导入是否允许删除设备？（建议：默认不允许，需显式开启）
- A-3：是否需要"只读演示模式"供你截图分享？（建议：需要，用示例数据）

## 变更记录

| 日期 | 说明 |
|---|---|
| 2026-12-12 | §1.1 记录阶段 3 已实现的管理台（独立 dmin.html）与依赖接口；未实现项（字段管理/导出/审计/文案与阈值编辑）显式标注；新增 GET /api/v1/admin/session 能力探测 |
| 2026-12-12 | 界面定制说明移到根目录 [docs/19-ui-guide.md](../docs/19-ui-guide.md)，本文只保留产品与接口视角 |


## 2.3 总览心跳指示（2026-12-12 追加，W14）

「总览」页顶部有一条**心电图样式**的心跳指示，用来直观看出设备是否还在按时上报：

- 数据只来自现有 `GET /api/v1/admin/devices`（`last_seen_at` / `online`），**不新增接口**；
- 轮询间隔 ≥ 10 秒、页面隐藏时暂停（避免把管理端限流打满）；
- 每次检测到「上次心跳时间前进」画一次 QRS 波形，静止时保持基线；同时显示
  `最后心跳 N 秒前` 与在线设备数；
- 尊重 `prefers-reduced-motion: reduce`：不播放滚动动画，只显示静态折线与文字；
- 组件纯展示、可注入时间序列，便于单测。

## 2.4 界面 / 资料 / 版本（2026-12-12 追加，W14）

- **界面页**（`InterfaceView`）在原有刷新节拍之外，新增上表 `ui` 分组的所有编辑项：
  毛玻璃开关、背景图（含预览与清空）、页脚文字、自定义 CSS/JS（带字数上限与警告）、
  PSK Reporter 展示位（开关/标题/说明/链接）、访客 IP 卡（开关/探测地址）。
- **头像可修改**：资料区支持昵称、简介、头像 URL、头像文字（1–2 字符），右侧实时预览；
  头像 URL 为空时回退文字头像。**本轮不做文件上传**（无上传接口）。
- **版本行**：总览底部显示 `服务端 v<version> · <commit 短哈希>`，来自
  `GET /api/v1/public/version`；取不到（源码直跑、无构建信息）时整行隐藏。

## 2.5 状态文案与主题编辑（2026-12-12 追加，W15）

- **「状态文案」tab**（`views/StatusRulesView.tsx`）：编辑 `settings.status_rules`——
  开关、规则列表（字段 / 条件 / 阈值 / 文案 ≤40 字 / 色调）、上移下移删除、最多 10 条、
  「恢复默认两条」（奋笔疾书 / 干不动一点）。整组 `PUT /settings/status_rules`。
  前端做与后端一致的前置校验（字段、运算符、色调白名单、阈值范围），422 时红字回显。
- **「界面 → 配色」与「设置 → 主题」共用 `admin/theme.ts`**：模式 radio（浅色/深色）+ 颜色选择器
  + 十六进制校验 + 两个快捷预设（蓝粉白 / 深夜）。保存走整组 `PUT /settings/theme`，
  **必须带 `mode`**，否则整组覆盖会把它写丢（本轮已修）。
- 管理台自身**仍是深色**：公开页的主题不影响管理台（两者不共用主题变量）。
