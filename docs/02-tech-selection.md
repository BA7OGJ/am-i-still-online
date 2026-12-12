# 02 — 技术选型

## 1. 选型总表

| 模块 | 选择 | 备选 | 选择理由 |
|---|---|---|---|
| 服务端语言 | **Python 3.12** | Node.js、Go | 与采集侧共享数据模型；psutil/Windows API/X11 生态成熟 |
| Web 框架 | **FastAPI** | Flask、Litestar | 自带 Pydantic 校验与 OpenAPI；原生 async，SSE 友好 |
| ORM | **SQLAlchemy 2.x** | 原生 SQL、SQLModel | 同时支持 SQLite 与 PostgreSQL |
| 迁移 | **Alembic** | 手写 SQL | 标准工具，版本可追溯 |
| 数据库 | **SQLite (WAL)** 默认；**PostgreSQL** 可选 | MySQL | 单人规模 SQLite 足够；保留 PG 路径 |
| 实时推送 | **SSE** | WebSocket | 单向推送足够，穿透 Cloudflare/OpenResty 更简单 |
| 前端语言 | **TypeScript** | JavaScript | 类型安全，与 API 契约生成类型 |
| 前端框架 | **Preact + Vite** | React、Vue、Svelte | 体积小（~4KB），语法与 React 一致，足够本页面 |
| 样式 | **原生 CSS + CSS 变量** | Tailwind | 避免构建复杂度；主题可通过变量切换 |
| 管理后台 | 同前端工程独立路由 | 独立项目 | 共享类型与组件 |
| Windows 客户端 | **Python + psutil + ctypes（Win32 API）+ pystray**，PyInstaller 打包 | Rust (windows-rs) | MVP 开发快；后续可迁移 |
| Linux 客户端 | **Python + psutil + python-xlib / pydbus** | Rust | 与服务端同语言，共享协议代码 |
| 客户端本地缓存 | **SQLite** | JSON 文件 | 断点补传需要可靠队列 |
| 配置格式 | **YAML**（人写）+ **JSON**（API） | TOML | YAML 注释友好，适合批量管理 |
| 容器 | Docker Compose | Kubernetes | 单机部署，简单可靠 |
| 反向代理 | **OpenResty 独立站点配置** | Caddy | 复用现有基础设施，不修改全局配置 |
| 测试 | pytest、httpx、Vitest、Playwright | — | 覆盖后端、前端、端到端 |

## 2. 语言分工

- **Python**：服务端、Windows 客户端、Linux 客户端、键盘接入适配、测试、运维脚本。
- **TypeScript**：Status 公开页、管理后台。
- **Kotlin**：Android 客户端（阶段 4 之后）。
- **Swift**：iOS/macOS（远期，暂不规划）。
- **PowerShell/Bash**：仅用于部署与安装脚本，不承载业务逻辑。

## 3. 关于 Rust 的说明

Rust 在客户端资源占用与分发体积上有优势，但：
- 开发与调试成本高，MVP 周期会明显拉长；
- Linux 桌面适配（DBus、Wayland 协议）生态虽好，但 Python 原型验证更快。

**建议**：MVP 全部 Python；若 Windows 客户端 CPU/内存占用不可接受，再把采集核心用 Rust 重写，协议层保持不变。

## 4. 依赖原则

- 服务端依赖控制在 10 个以内。
- 锁定主版本（`pyproject.toml` + `uv.lock`）。
- 不引入 Redis、消息队列、ORM 之外的重型框架。

## 5. 待确认决策

- T1：是否接受 Python 作为 Windows 客户端 MVP 语言？
- T2：是否接受 SQLite 作为默认数据库，PostgreSQL 仅作为可选？
- T3：前端是否接受 Preact（而非 React）？
