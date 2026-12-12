# 变更记录 — presence-client-core

版本号只在 `presence_client_core/__init__.py` 的 `__version__` 维护，`pyproject.toml` 动态读取。

## [0.1.3] — 2026-12-12

### 新增

- **键盘累计计数换算（`keyboard_counter.py`）**：把外部软件（KeyStats）发布的**当日累计敲击总次数**
  按采样差值换算成滑动窗口内的次数，输出**两个值**：
  `active`（窗口内是否达到阈值，默认 60 秒 ≥ 50 次）与 `rate_per_minute`（每分钟速率，两位小数）。
  - 输入只有整数与时间戳，输出只有布尔值与浮点数：**没有可承载按键名/字符/序列的字段**；
  - 窗口未跑满、累计计数回退（跨天/外部软件重启）、采样中断 → `available=False`，
    由调用方上报 unknown，**不用 0 或旧值冒充**；
  - 同一 `now` 重复调用幂等（多个采集器共用一次采样，不会重复计入）。
- **配置新键**（`KeyboardConfig`）：`source`（`http|keystats|both`）、`source_path`、
  `active_threshold_per_minute`（默认 50）、`active_window_seconds`（默认 60，最小 60）；
  并新增 `uses_local_receiver` / `uses_counter_file` 两个派生属性。

### 变更

- `client.build_keyboard_receiver()` 与 `PresenceClient` 仅在 `keyboard.source` **含 http** 时
  才创建/启用本地回环接收端（`source: keystats` 时不再占用 17891 端口）。
  默认值仍是 `http`，老配置行为不变。

### 兼容性

- 新增配置键都有默认值，**老配置无需修改**；`KeyboardConfig` 新增字段排在原有字段之前，
  以关键字参数构造的调用方不受影响。
- 测试基线：**110 passed**（0.1.2 为 82），`ruff` 全绿。

## [0.1.2] — 2026-12-12

### 修复

- **环境变量展开跨平台不一致**：`os.path.expandvars` 在 Windows 只认 `%VAR%`、在 POSIX 只认 `$VAR`，
  导致 Windows 生成的配置（`%APPDATA%\presence\queue.db`）拷到 Linux 后变成字面量路径。
  现在 `_expand` 自己补全两种语法：`%VAR%`、`$VAR`、`${VAR}` 在任一平台都能展开。
  移植自 Linux 线提交 `81a0b36`，并在本包补齐反向用例（在 Windows 上验证 `$VAR`）。

## [0.1.1] — 2026-12-12

### 修复

- **队列关闭后读取状态会崩**
  `PresenceClient.shutdown()` 关闭 SQLite 连接之后，`status()` 仍去执行 `SELECT COUNT(*)`，
  抛 `sqlite3.ProgrammingError: Cannot operate on a closed database`。
  典型触发路径：托盘菜单取状态、「退出前打印状态」。
  现在 `UploadQueue` 记录关闭瞬间的条数快照，`size()` 在关闭后返回快照而不是抛错；
  写入类方法（`enqueue` / `pending` / `ack` / `next_seq`）改为抛明确的 `QueueClosedError`；
  `close()` 变为幂等。
  测试：`tests/test_queue.py::test_size_after_close_returns_snapshot`、
  `tests/test_queue.py::test_writes_after_close_raise_clear_error`。

### 整理（仓库化）

- `pyproject.toml` 移除**未被使用**的 `psutil` 依赖（core 源码零引用；两个平台端各自声明自己的 `psutil`）。
- `dev` extra 补 `ruff==0.17.7`，与 `clients/windows`、`clients/linux` 保持一致。
- 版本改为 `dynamic = ["version"]`，从 `presence_client_core.__version__` 读取，消除两处手写重复。
- 补 `readme` / `license` / `classifiers` / `keywords` 元数据。
- 清理测试与构建残留：`.pytest-tmp/`（154 个 `case-*/queue.db`）、`.pytest_cache/`、`.ruff_cache/`、
  `*.egg-info/`、`__pycache__/`。
- 新增 `README.md` 与这份 `CHANGELOG.md`。

### 兼容性

- 对外 API **无破坏性变更**；`QueueClosedError` 是新增异常类型（继承 `RuntimeError`）。
- 版本升到 0.1.1 仅表示这次行为修复；平台端（windows / linux）无需改代码。

## [0.1.0] — 2026-12-11

- 首个可用版本：配置严格校验、本地脱敏（进程名映射 + 窗口标题清洗）、SQLite 持久队列、
  防重放上报（`X-Timestamp` / `X-Nonce` / `seq`）、本地回环键盘计数接收端。
