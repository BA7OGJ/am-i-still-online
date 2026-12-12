# UI 说明（公开页 + 管理台）

> 面向「我要继续改界面」的人。看完这一份就能定位到该改哪个文件、改完怎么验证、不会碰到后端。
> 最近更新：2026-12-12 · 与 `frontend/` 实际代码同步

---

## 1. 一句话结构

**两个独立前端，同一套设计令牌，互不引用。**

| 应用 | 入口 | 访问路径 | 面向 |
|---|---|---|---|
| 公开页 | `frontend/index.html` → `src/main.tsx` | `/` | 访客（无鉴权） |
| 管理台 | `frontend/admin.html` → `src/admin/main.tsx` | `/admin.html` | 只有你（管理员 Token） |

它们：

- **共用**：`src/styles/tokens.css`（颜色/圆角/动效变量）、构建工具链、`dist/` 输出目录；
- **不共用**：组件、样式表、API 客户端、类型定义 —— 改公开页不会影响管理台，反之亦然；
- **只通过 HTTP 解耦**：公开页只读 `/api/v1/public/*`，管理台只写 `/api/v1/admin/*`。
  前端不知道后端是什么框架，后端也不知道前端是什么框架。

---

## 2. 技术栈（刻意保持最小）

| 关注点 | 选择 | 为什么 |
|---|---|---|
| 框架 | Preact 10 + `preact/hooks` | 体积小（共享 chunk 约 14 kB），心智与 React 一致 |
| 语言 | TypeScript（`strict`） | 类型即契约，改接口时 `tsc` 会报错 |
| 样式 | 手写 CSS + CSS 变量 | 无 Tailwind/无 CSS-in-JS，改样式不需要理解任何构建魔法 |
| 路由 | 无（`useState` 切 tab） | 只有 1–4 个视图，引入 router 是负担 |
| 状态 | 组件内 `useState` + 显式 `reload()` | 没有全局 store，数据流一眼看得完 |
| 请求 | 原生 `fetch` 封装 | 见 `api/client.ts`（公开页）与 `src/admin/api.ts`（管理台） |
| 图标 | emoji / 纯文本 | 不引图标库 |

> 没有任何 UI 组件库。加一个按钮就是 `<button class="adm-btn">`，样式在 `admin.css` 里。

---

## 3. 目录与职责

```
frontend/
├── index.html                 # 公开页入口（单页，无第三方脚本）
├── admin.html                 # 管理台入口（noindex）
├── vite.config.ts             # 双入口 + /api 代理 + watcher 忽略临时文件
├── src/
│   ├── main.tsx               # 公开页挂载
│   ├── App.tsx                # 公开页外壳：轮询、隐私模式、主题注入、错误横幅
│   ├── api/
│   │   ├── client.ts          # 公开接口（ETag/304、超时、错误归一）
│   │   └── types.ts           # 公开接口类型（白名单字段）
│   ├── components/            # Hero / ContactHint / DeviceCard / StatusBanner /
│   │                          # ThemePanel / Timeline / FreshnessBadge / PrivacyNotice
│   ├── hooks/usePresence.ts   # 15s 轮询 + 页面隐藏暂停 + 断网降噪
│   ├── lib/format.ts          # 展示格式化（时间、电量、键盘等级、前台结构解析）
│   ├── lib/theme.ts           # 服务端 theme → CSS 变量；访客预设白名单
│   ├── styles/
│   │   ├── tokens.css         # ★ 设计令牌（改配色先看这里）
│   │   └── global.css         # 公开页布局与组件样式
│   └── admin/                 # ★ 管理台，完全独立
│       ├── main.tsx           # 挂载 + 引入 tokens.css 与 admin.css
│       ├── App.tsx            # 登录门禁 + 顶部 tab（总览/设备/键值/设置）
│       ├── api.ts             # 管理接口客户端 + 全部类型（唯一改 URL 的地方）
│       ├── session.ts         # Token 存 sessionStorage（关标签即失效）
│       ├── views/
│       │   ├── Dashboard.tsx  # 状态总览、隐私模式、一键停止、手动状态
│       │   ├── Devices.tsx    # 设备增改、公开/启用、排序、Token 签发与撤销
│       │   ├── FieldsView.tsx # 键值管理（字段可接收性、三档隐私、ttl、最小间隔）
│       │   └── SettingsView.tsx # 资料 / 主题 / 公开开关 / 键盘 / 阈值（只读）
│       └── styles/admin.css   # 管理台专用样式（只 import tokens）
├── components/Footer.tsx       # 单行页脚（隐私说明默认收起）
│   ├── PskReport.tsx          # PSK Reporter 预留展示位
│   └── VisitorCard.tsx        # 访客 IP 卡（/whoami）
├── lib/{ui,inject,visitor}.ts  # 外观变量 / CSS·JS 注入 / 访客识别
└── tests/                     # vitest：16 个文件 133 例（公开页 + 管理台）
```

---

## 4. 设计令牌（改配色/圆角只改这一个文件）

`src/styles/tokens.css`：

| 变量 | 用途 | 当前值 |
|---|---|---|
| `--accent` / `--accent-2` | 强调色（进度条、按钮、描边） | `#6ea8fe` / `#8b8cf0` |
| `--text` / `--text-dim` / `--text-faint` | 三级文字 | `#e7e9ee` / `#949aa5` / `#626873` |
| `--bg-color` | 页面底色 | `#0a0b0d` |
| `--surface` / `--surface-2` | 卡片 / 次级块 | `#101216` / `#0d0f12` |
| `--border` / `--border-strong` | 1px 描边两级 | `#1d2026` / `#2b2f36` |
| `--state-active/recent/idle/locked/offline/unknown` | 六种状态色 | 见文件 |
| `--radius-card` / `--radius-pill` | 卡片与胶囊圆角 | `10px` / `999px` |
| `--duration` | 过渡时长 | `0.15s` |

**设计规则（当前「极简深色」方向的约束，改版时请遵守或整体推翻）：**

1. **默认**不用光晕、外发光、毛玻璃、渐变光斑 —— 结构靠「平面色 + 1px 描边 + 字重」表达；
   例外：管理台「界面」页把 `ui.glass` 打开时，卡片改用 `backdrop-filter: blur(14px)` + 半透明底
   （≤18px，且 `prefers-reduced-motion` 下不额外动画）；`ui.background_image` 可替换页面背景图。
2. 数字一律 `font-variant-numeric: tabular-nums`（时间、百分比不跳动）；
3. 状态色只做小面积点缀（一个 8px 圆点、一行标签文字），不做整块背景；
4. 动效只保留必要过渡，且 `prefers-reduced-motion` 下全部关闭；
5. 卡片不堆阴影，层级差用 `--surface` / `--surface-2` 两级即可。

**注意**：服务端 `settings.theme` 会下发 `accent/accent2/overlay/card_opacity` 覆盖同名变量。
如果你在 tokens.css 改了默认值但页面没变，去管理台「设置 → 主题」把服务端值改成一致，或改成 `none` 背景。

---

## 5. 定制指南（按“我想改什么”索引）

### 5.1 换配色 / 换圆角 / 换个强调色

改 `tokens.css` → 保存 → 浏览器自动热更新。若涉及服务端主题，去管理台同步一份。

### 5.2 改卡片密度、字号、间距

改 `global.css`（公开页）或 `admin/styles/admin.css`（管理台）。
两边的 `.card` / `.adm-card` 是**各自独立**的定义，互不影响。

### 5.3 公开页新增一个展示字段（例：磁盘占用）

1. 后端：`app/privacy/serializer.py` 白名单（字段本身已在 `field_definitions` 里）；
2. `src/api/types.ts`：如需结构化解析，加类型；
3. `src/lib/format.ts`：加格式化函数；
4. `src/components/DeviceCard.tsx`：渲染它（用 `.pill` 或 `.meter`）。

字段是 `public` 才会出现在 `/public/presence` 里 —— 前端**不能**渲染服务端没下发的数据。

### 5.4 管理台新增一个面板

1. `src/admin/api.ts`：在 `AdminApi` 接口 + `createApi()` 里加方法（**只有这里拼 URL**）；
2. 新建 `src/admin/views/Xxx.tsx`：`props = { api, onChanged }`，内部自己 `reload()`；
   最简参照是 `src/admin/views/FieldsView.tsx`（键值管理）：一个表格 + 行内的 `patch`/`delete`，
   没有本地缓存也没有全局 store，照抄结构即可；
3. `src/admin/App.tsx`：在 `TABS` 里加一项（当前 4 项：**总览 / 设备 / 键值 / 设置**），
   并在底部渲染分支里挂上。

`FieldsView.tsx` 管的是「服务端到底能接收哪些字段」，可直接当模板：

- 列全部字段的**可接收性**：`public`（公开页可见）/ `private`（只存储）/ `hidden`（停用，上报被拒收、历史值保留）；
- 每行可改新鲜度 `ttl_seconds` 与采样**最小间隔** `min_interval_seconds`；
- **内置字段只能停用**（`builtin=true`，显示 `.adm-tag` 而不是删除按钮），**自定义字段可删除**
  （同时清掉它已上报的取值，`removed_values` 会回显条数）。

样式用 `admin.css` 里已有的 `.adm-card / .adm-row / .adm-input / .adm-btn / .adm-hint`，
表格用 `.adm-table`，一般不需要写新 CSS。

### 5.5 改文案（不碰代码）

所有面向访客的文案都在服务端 `settings.status_labels` 里，管理台暂未开放编辑，
但可以直接 `PUT /api/v1/admin/settings/status_labels` 覆盖（键名见 `app/db/seed.py`）。
这样改文案不需要重新构建前端。

### 5.6 加一个访客可选主题

`src/lib/theme.ts` 里 `PRESETS` 是白名单数组，加一项即可；
**不要**允许访客输入任意 CSS/URL（服务端会拒，前端也不该提供入口）。

---

## 6. 运行、构建、部署

```powershell
cd presence\frontend
npm run dev          # 公开页 http://127.0.0.1:5173 ，管理台 /admin.html
npm test             # vitest（133 例，16 文件）
npm run typecheck    # tsc --noEmit
npm run build        # 产出 dist/index.html + dist/admin.html
```

**本机坑**：`cmd.exe` 的 PATH 里没有 `node`，`npm run xxx` 可能报 `'"node"' is not recognized`。绕过：

```powershell
node node_modules\vitest\vitest.mjs run
node node_modules\typescript\bin\tsc --noEmit
node node_modules\vite\bin\vite.js build
```

**生产（阶段 5）**：`dist/` 是纯静态产物，交给 OpenResty/Nginx：

| 请求 | 指向 |
|---|---|
| `/` | `dist/index.html` |
| `/admin` 或 `/admin.html` | `dist/admin.html` |
| `/api/*` | 反代到后端 `127.0.0.1:8000` |

管理台是**静态页 + Bearer Token**，所以部署时请额外加一层保护（IP 白名单 / Basic Auth / 独立子域），
不要把 `/admin.html` 和公开页放在同一层无差别对外。

---

## 7. 约定与已知边界

- **不引入 UI 组件库与 CSS 框架**：当前全部样式约 12 kB（构建后），加依赖会破坏「改一行就能看清」的优势；
- **Token 只进 `sessionStorage`**，不进 `localStorage`、不进 URL、不进日志；
- **不用 `innerHTML` / `dangerouslySetInnerHTML`**：Preact 默认转义，这是隐私页面的底线；
- 颜色/圆角/字号**只走 CSS 变量**，不要在组件里写死 `#fff`；
- `color-mix()` 需要较新浏览器（Chrome 111 / Safari 16.2+）；老浏览器会得到无色描边，不报错；
- Vite dev 会崩在「同目录临时文件」上（本机踩到过 `EBUSY`），`vite.config.ts` 已忽略 `*.tmpdir`；
- 管理台故意**不做**路由：刷新会回到「总览」，Token 仍在（sessionStorage 随标签页保持）。

---

## 8. 验证清单（改完 UI 自查）

- [ ] `node node_modules\typescript\bin\tsc --noEmit` 无输出
- [ ] `node node_modules\vitest\vitest.mjs run` 全绿
- [ ] `node node_modules\vite\bin\vite.js build` 两个 html 都在产物里
- [ ] 公开页：刷新后结论、设备卡、断网横幅正常；隐私模式仍会清空 DOM
- [ ] 管理台：Token 错误时提示「Token 不正确」；401 后自动退回登录
- [ ] 手机宽度（≤640px）下两页都不横向滚动

## 9. 外观配置与新增组件（2026-12-12，W14）

公开页的外观不再写死：服务端 `GET /api/v1/public/presence` 多了一个 `ui` 字段，
管理台「界面」页在线编辑（`PUT /api/v1/admin/settings/ui` 整组保存），下一次轮询生效。

| 新增/改动 | 位置 | 作用 |
|---|---|---|
| `lib/ui.ts` | 把 `ui` 归一成 CSS 变量（`--glass-blur`、`--card-alpha`、`--bg-image`）并切根类 `glass` / `has-bg-image` | 改外观只改这里 + `global.css` |
| `lib/inject.ts` | 自定义 CSS/JS 注入（`createElement` + `textContent`，内容变化才替换，空则移除） | 所有者脚本也算「展示配置」，失败不影响主体 |
| `lib/visitor.ts` | 设备类型文案、外部探测 IP 解析（纯文本或 `{ip}`） | 供访客卡使用 |
| `components/Footer.tsx` | 单行页脚：`© 年份 昵称`；`ui.footer_text` 可覆盖；隐私说明收进按钮 | 去掉了几段常驻文字 |
| `components/PskReport.tsx` | PSK Reporter 展示位（`PskReportItem` 五个字段全可选） | 无数据时显示「数据待接入」占位 |
| `components/VisitorCard.tsx` | 访客 IP / 设备类型 / 系统 / 浏览器；可选外部回显对比 | 只展示访客自己的信息，不落盘 |

**管理台**：`views/Heartbeat.tsx`（总览心电图，尊重 reduced-motion）、`validation.ts`（URL/字数校验），
`InterfaceView` 增加「外观 / 自定义代码 / PSK / 访客卡」四组，`SettingsView` 增加头像编辑与预览，
总览底部增加 `服务端 v… · commit` 版本行（取自 `/api/v1/public/version`）。

**改动前必读**：`ui.custom_css` / `ui.custom_js` 会**原样发布到公开页**，不得放任何密钥；
后端只做长度（8000）与控制字符校验，安全性由「管理 Token + 站点层保护」保证。
