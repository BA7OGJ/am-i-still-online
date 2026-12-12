# presence-client-core

Presence 客户端的**共享核心**：Windows 与 Linux 两个采集端都依赖它，
它自己不含任何平台相关代码（不 import `win32`、不读 `/proc`、不碰 X11）。

```text
采集端（platform）        本包（core）                     服务端
─────────────────   ───────────────────────────   ──────────────
Win32 / X11 / psutil  →  config → sanitizer → queue → uploader  →  POST /api/v1/devices/{id}/*
键盘统计软件 ──HTTP──→  keyboard_ingest（本地回环接收端）
键盘统计软件 ──文件──→  keyboard_counter（累计计数 → 布尔值 + 速率）
```

## 职责

| 模块 | 做什么 | 不做什么 |
|---|---|---|
| `config.py` | YAML 严格校验、未知键直接报错、环境变量展开、Token 不许出现在配置里 | 不决定采集什么 |
| `sanitizer.py` | 进程名 → 分类 + 展示名；窗口标题清洗（黑名单/去路径/截断） | 不上传原始数据 |
| `queue.py` | SQLite 持久队列、`seq` 单调递增、溢出时先丢最旧心跳 | 不重试（重试由 `client.py` 编排） |
| `uploader.py` | 防重放头（`X-Timestamp`/`X-Nonce`）、状态码分类、时钟校正 | 不做业务判定 |
| `keyboard_ingest.py` | 本地回环 HTTP 接收端，只接受 `kbd-count/v1` 的数字计数 | 不接收任何字符 |
| `keyboard_counter.py` | 累计敲击总数 → 滑动窗口次数 → `active` 布尔 + `rate_per_minute` 浮点 | 不接触键名/字符/序列；不猜（基线不足即 unknown） |
| `client.py` | 采集→聚合→入队→补传主循环、暂停/退避策略 | 不做状态推断（服务端负责） |
| `models.py` | `Collector` 协议与 `CollectResult` | — |
| `logging.py` | 日志脱敏（`pst_*`、`Bearer *`） | — |

当前基线：**110 passed**、`ruff` 全绿。

## 硬约束（改代码前必读）

1. **不上传内容**：键盘只收计数；标题必须过 `sanitize_window_title`；路径永不出进程。
2. **Token 不落配置**：`config.py` 发现配置里有 Token 会直接抛 `ConfigError`。
3. **鉴权头不进 URL**：一律 `Authorization: Bearer`。
4. **队列不丢离线事件**：溢出只丢最旧心跳（`test_offline_item_is_never_dropped_first`）。
5. **新增配置键必须同时改 `_TOP_LEVEL_KEYS`**，否则老配置会被判为未知键。
   这是刻意的：宁可启动失败，也不要静默忽略写错的配置。
6. **累计计数只取总量**：`keyboard_counter` 的输入只有「当日累计敲击总数」这一个整数；
   外部数据文件里的逐键次数（`keyPressCounts`）与分应用统计（`appStats`）必须在
   `json` 的 `object_pairs_hook` 阶段丢弃，不得进入变量、队列或日志。

## 安装与测试

```powershell
# 被平台端引用（推荐做法：装进同一个虚拟环境）
python -m pip install -e "presence/clients/core[dev]"

# 直接跑测试（不需要安装，仓库根目录即可）
cd presence/clients/core
..\.venv\Scripts\python -m pytest
..\..\backend\.venv\Scripts\python -m ruff check .
```

当前基线：**110 passed**、`ruff` 全绿。

## 被谁使用

| 使用方 | 引用方式 |
|---|---|
| `clients/windows` | `pyproject.toml` 的 `pythonpath = ["../core"]`（开发）；实机安装用 `pip install -e ../core` |
| `clients/linux` | 同上（该端目前暂缓，见 `docs/10`） |

> 平台端**不要**复制本包代码；需要平台差异就新增采集器，改核心接口要同时跑三端测试。

## 版本

版本号只在 `presence_client_core/__init__.py` 的 `__version__` 里维护，
`pyproject.toml` 通过 `[tool.setuptools.dynamic]` 读取，避免两处不一致。

历史改动（含 0.1.1 的队列关闭修复与仓库化整理）见 [CHANGELOG.md](CHANGELOG.md)。
