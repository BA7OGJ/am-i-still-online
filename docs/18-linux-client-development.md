# 18 — Linux 客户端开发与实机调试指南

> 本文用于在真实 Linux 主机上开发、调试和验收 `presence/clients/linux/`。它补充 `docs/10-linux-client.md`，不改变项目隐私红线和已确认决策。当前 D3 为 **GNOME + Wayland**：Wayland 前台识别必须明确 `unavailable`；X11 适配器仍实现并可在 X11 环境验证。

## 1. 使用范围与安全边界

- 目标系统按 `docs/10-linux-client.md`：Debian 12/13、Ubuntu 22.04/24.04、Arch Linux。其他发行版可尝试开发，但不作为已支持平台承诺。
- 开发目录是仓库中的 `presence/clients/linux/`。不要另建副本，以免测试到不同代码。
- Linux 实机验证补充 Windows 上的 mock 单元测试，不替代它们。保留可注入的 Xlib、DBus、文件系统和子进程接缝，以保证不具备图形会话的 CI/Windows 也能运行纯单元测试。
- 仅在本人拥有或明确获准的设备上调试。不得用于监视他人设备。
- **禁止**采集键盘内容或全局按键事件；禁止读取窗口标题、浏览器 URL、`/proc/<pid>/cmdline`、`/proc/<pid>/exe` 或完整可执行路径；禁止读取 SSID/BSSID。
- Wayland 下不得使用 `ptrace`、注入、截图、窗口标题工具或其他绕过方式推断前台。GNOME/KDE Wayland provider 固定返回 `unavailable`，不能因实机调试而放宽。
- 不打印或粘贴 Token、管理员 Token、凭据文件内容、真实应用列表或完整环境变量。状态输出和日志必须不含 Token。
- 默认不安装系统包/Python 包、不联网、不启用或启动 systemd 服务、不修改仓库外文件。确实需要其中任一操作时，先说明具体操作及影响并取得所有者明确确认。不得以 `sudo` 绕过授权。

## 2. 给开发 Agent 的可直接使用提示词

复制以下内容，在真实 Linux 开发环境中使用。开始前先把 `<仓库绝对路径>` 替换成当前机器上的仓库路径；不要把 Token 写进提示词。

```text
你在真实 Linux 主机上开发本仓库的 Linux 客户端。仓库路径：<仓库绝对路径>。
本轮只实现、调试和验收 `presence/clients/linux/`，不得擅自改动其他路径。

开始前按顺序阅读：
1. presence/agent.md（重点 §6 隐私安全红线、§11、§12）
2. presence/docs/10-linux-client.md
3. presence/docs/08-privacy-security.md、presence/docs/17-testing.md
4. presence/PROGRESS.md（重点 §2 的 D3、§3.3、§4、§6-N2）
5. presence/clients/core/ 中 config.py、models.py、sanitizer.py、queue.py、uploader.py、client.py、keyboard_ingest.py、logging.py、测试和 pyproject.toml

当前目标：在 `presence/clients/linux/` 实现真实 Linux 客户端，复用且不得修改
`presence/clients/core/`。实现前先检查当前分支/工作树（如果是 Git 仓库）、Python 版本、
发行版、桌面会话类型和当前可用依赖；只报告必要的环境信息，不输出完整环境变量、凭据或
真实应用列表。仓库可能不是 Git 仓库，不要 git init、提交、重置或清理用户文件。

最高优先级隐私约束：
- X11 前台链路只能是 `_NET_ACTIVE_WINDOW` → `_NET_WM_PID` → `/proc/<pid>/comm` → core
  AppSanitizer。绝不读取 WM_NAME / _NET_WM_NAME、cmdline、exe 完整路径；缺少信息时返回
  unavailable，不猜测。Xlib 和 proc 根目录必须可注入。
- GNOME Wayland 与 KDE Wayland 前台 provider 固定 unavailable，原因说明当前不支持/需授权
  扩展。不得实现绕过，不得把当前 Wayland 会话中可观察到的窗口信息作为默认能力。
- 不做全局键盘监听，不读 `/dev/input`，不采集 SSID/BSSID、窗口标题、URL、通知或内容。
- 任何采集失败不能以缓存旧值冒充新值；区分 unavailable、permission_denied、error，且不影响
  其他 collector 上报。
- Token 不进入 YAML、命令行历史、日志、异常消息、测试报告或输出。CLI 优先使用隐藏输入，
  Secret Service 不可用时按项目规格回退至权限 0600 的文件并告警；不得打印凭据内容。

架构与兼容要求：
- 使用 presence_client_core 的公开 API，先检查实际源码确认配置 schema 与字段名，不要根据
  旧提示词臆造 core 不接受的键。未知键仍须由 core 正常拒绝。
- 对 python-xlib、dbus/keyring 等可选集成采用懒加载和可注入接缝；库缺失、权限不足、无图形
  会话时清楚返回 unavailable，不得让导入失败拖垮 CPU/内存/uptime/network 等其他采集项。
- `foreground_provider` 等 Linux 私有选项不得塞入 core 配置；用本地 CLI 参数或 Linux 私有
  配置实现，并在 README/报告说明选择理由及默认行为。
- 不添加核心之外的运行时依赖，除非先说明用途、系统包名、是否需要联网/安装及替代方案，
  并取得所有者确认。先使用环境已安装的依赖。
- 注释、docstring、README 和脚本注释使用中文；标识符英文；Python 行宽 100。

真实环境调试原则：
1. 先做只读环境检查和静态检查，再跑 mock 单元测试；不要一上来安装依赖或启服务。
2. X11 实机测试只验证进程名链路，不读取标题；没有 X11/Xvfb 时记录未执行，不伪造通过。
3. 当前若为 GNOME Wayland，验证 provider/字段为 unavailable，以及同一轮其他指标仍正常；这不算
   GNOME 扩展实机验证。若处于 SSH/无图形会话，也验证其降级行为。
4. DBus/屏幕锁/idle 的实测只调用规定的只读接口。没有权限或服务时记录 unavailable，不改系统
   策略、不启动桌面服务、不伪造 false。
5. `install.sh` 先做静态审查/语法检查；不执行安装。systemd unit 先静态校验；不 enable、start、
   restart 或 stop 用户服务，除非所有者在本轮明确同意。
6. 如果缺少工具或依赖，先区分“单元测试需要”与“实机集成测试需要”。报告缺失项及最小安装
   命令；等所有者同意后才安装。不要为通过测试偷偷改变开发环境。

最低验收：
- Linux 当前 Python 环境中的客户端测试、ruff 通过；报告实际解释器与原样关键输出，不能只说
  “通过”。
- X11 mock 测试覆盖 active window/PID/comm、无 PID、连接失败及 sanitizer；隐私测试覆盖 `/`、
  `\\`、窗口标题样本、cmdline 样本和路径样本，确认 payload/序列化结果无泄漏。
- Wayland 与无图形会话前台字段为 unavailable，且其它采集字段仍能在同一次 run_once 中正常工作。
- DBus true/false/异常行为、idle 时间戳与 now 上限、sysfs 网络映射、/proc/uptime、凭据两条路径、
  CLI status 不含 Token、runtime 断网入队/恢复补传均有 mock 测试。
- 若当前环境具备真实 X11，则另做经所有者同意的集成验证并记录会话类型、步骤和结果；不得
  把 mock 测试写成实机测试。Wayland 前台保持 unavailable。
- 不修改 core、docs/10、PROGRESS.md 或仓库其他路径；如发现规格冲突，只记录在最终报告并提出
  建议，不自行改规格。

最终报告使用中文，包含：
1. 本轮新增/修改文件及职责；确认变更都在允许目录内。
2. Linux 发行版/版本、Python 版本、会话类型（只列必要信息）。
3. 实际执行的测试/静态检查命令及关键输出；标明 mock、实机、未执行三种类别。
4. X11/Wayland/DBus/凭据/systemd 验证边界与未覆盖项；不要声称未执行项通过。
5. 依赖缺失或文档/core schema 冲突、建议所有者决策；确认没有改 core、安装包或启用服务。
6. 一句话说明 Wayland 不绕过、前台字段不包含标题/路径的实现保证。
```

## 3. Linux 主机上的调试顺序

以下命令以 Bash 为例。将路径替换为机器上的实际仓库路径；不要复制或导出凭据。

### 3.1 只读确认环境

```bash
cd /path/to/repository
pwd
python3 --version
cat /etc/os-release
printf 'session_type=%s desktop=%s display_present=%s wayland_present=%s\n' \
  "${XDG_SESSION_TYPE:-unset}" "${XDG_CURRENT_DESKTOP:-unset}" \
  "$([ -n "${DISPLAY:-}" ] && echo yes || echo no)" \
  "$([ -n "${WAYLAND_DISPLAY:-}" ] && echo yes || echo no)"
```

只输出环境变量是否存在，不打印 `DBUS_SESSION_BUS_ADDRESS` 等完整值。当前若不是图形会话，记录为 SSH/无图形环境，不要人为构造桌面变量冒充实机环境。

### 3.2 创建/复用隔离环境前先确认依赖

检查项目已有环境、Python 包和目录状态；避免覆盖已有 venv。若尚无适用环境，先征求所有者是否允许建立 venv/安装依赖。不要把系统 Python 的 pip 安装当成默认方案。

```bash
python3 -m pip show pytest ruff psutil PyYAML python-xlib dbus-python keyring
```

上述查询不会安装包。`dbus-python`、`python-xlib`、`keyring` 等可选包是否必要，应结合实际实现和发行版条件判断；缺少可选集成时运行 mock 测试并记录实机项未覆盖。

### 3.3 先运行纯测试，再做实机检查

在 `presence/clients/linux/` 下运行本项目实际配置的命令，例如：

```bash
python -m pytest
python -m ruff check .
```

若项目尚未创建、命令缺少或 core 无法导入，应报告真实错误并修正允许范围内的问题；不要跳过测试或伪造输出。Linux 环境的通过不自动证明 Windows mock 兼容；仍需保留不依赖真实显示服务器/DBus 的测试。

### 3.4 X11 前台验证

仅在当前会话确实为 X11 且所有者同意时进行。先运行单元测试；实机核对只看客户端映射后的分类/展示名与质量状态，不运行 `xprop` 的标题查询、`wmctrl -l`、`xdotool getwindowname`，也不把进程列表或完整路径贴入报告。遇到缺少 `_NET_WM_PID`、无权限、X server 连接失败，应为 `unavailable`，不可猜测。

没有 X11 会话时，X11 mock 测试是可接受的单元验证；Xvfb 只有在已安装且获得同意时才作为额外集成环境。不得为了宣称实机通过而安装或启动它。

### 3.5 GNOME Wayland / DBus 验证

在实际 GNOME Wayland 登录会话运行客户端的一次性状态/采集检查（具体命令以 CLI 实现为准）。期望前台为 `unavailable`；其它启用字段应各自成功或按其真实权限报告 unavailable。不能通过读取 GNOME Shell 内部窗口列表、标题或安装未授权扩展实现前台识别。

DBus 检查只调用客户端实现指定的 ScreenSaver/IdleMonitor 方法。若 DBus 服务、方法或会话权限不可用，记录质量和 reason；锁屏查询失败不得返回 `false`。不要启动/重启 DBus、桌面 Shell 或系统服务来掩盖问题。

### 3.6 检查 systemd unit，不改变运行状态

可先用静态检查器验证 unit（如果该命令在目标 systemd 版本可用）：

```bash
systemd-analyze --user verify presence/clients/linux/systemd/presence-client.service
```

具体路径和命令须按当前实现调整。检查器不支持该选项时记录版本和限制。未经所有者明确同意，不执行 `systemctl --user enable/start/restart/stop`，也不覆盖 `~/.config/systemd/user/` 中已有文件。

## 4. 故障排查参考

| 现象 | 优先检查 | 正确处理 |
|---|---|---|
| `foreground` 为 unavailable | session type、`DISPLAY`、Xlib 可选依赖、X server 权限、活动窗口是否提供 `_NET_WM_PID` | 记录具体 reason；缺信息不猜测。Wayland 一律保持 unavailable |
| GNOME Wayland 下其它字段也失败 | 服务是否继承用户会话环境、DBus 会话是否可用、各 collector 是否隔离异常 | 修复采集器错误隔离；前台 unavailable 不应中止其他字段 |
| `screen_locked=false` 但 DBus 报错 | 是否把异常错误地转成 false | 失败必须变为 unavailable；只有成功收到布尔结果才上报 true/false |
| `last_user_input_at` 超过 now | idle 单位换算、时钟、秒/毫秒处理 | 计算为整数 Unix 秒并 clamp 到 `<= now`；失败不复用旧值 |
| network 总是 unknown/none | sysfs 根路径、接口状态、loopback 排除、无线标记读取 | 按实现规则区分 unknown 与 none；禁止读取 SSID |
| systemd 服务内无 DISPLAY/DBus | graphical-session 生命周期、unit 环境传递方式 | 先在当前会话做前台运行验证；修改或启用 unit 前先获得所有者同意 |
| Secret Service 不可用 | keyring 后端/桌面会话、文件回退目录和权限 | 不打印 Token；安全回退到 0600 文件，权限无法保证时应失败关闭或明确报错 |
| 测试在 Linux 通过、Windows 失败 | 是否有无条件平台依赖/导入副作用 | 将 Xlib/DBus/系统路径通过接缝注入，导入时懒加载；保持 Windows mock 回归 |
| ruff 报错 | 本包配置与 core 配置是否一致、测试例外是否配置 | 只修允许目录内代码/配置；不要通过放宽隐私测试或整体关闭规则解决 |

## 5. 建议的手工验收记录模板

```text
日期：
仓库路径（不含任何凭据）：
发行版/版本：
Python 版本：
桌面/会话类型：GNOME Wayland / X11 / SSH 无图形 / 其他
安装或环境变更：无；或列出已获所有者同意的精确操作
测试：pytest <原样关键输出>
Lint：ruff <原样关键输出>
X11 mock：通过/失败/未执行；证据：
X11 实机：通过/失败/未执行；证据（仅映射结果，不含进程清单）：
Wayland：foreground unavailable 是/否；其它字段独立工作 是/否
DBus screen_lock：成功 true/false / unavailable；不得记录私密数据
DBus idle：成功 / unavailable；边界测试结果：
network/uptime：mock 结果；实机结果（如有）：
凭据：Secret Service / 0600 文件回退 / 未执行（不记录值）
systemd unit：静态校验结果；是否更改运行状态：否/经同意后执行
未覆盖项与风险：
```

## 6. 与现有规格的关系

- Linux 实机允许验证真实 Linux 接口，但核心单元测试仍须可 mock；不得把测试要求绑定到某一台机器的 X server、DBus 或桌面状态。
- 项目文档的系统包清单与不同发行版的 Python 包管理策略可能存在差异。不要未经确认就把系统依赖、pip 依赖、安装脚本行为混为一谈；先报告包名、用途、安装方式和影响。
- `ClientConfig` 是 core 的严格配置。新增 Linux 私有配置前必须读真实 schema 并避免未知键；有冲突时停止并报告，不得修改 core 来迁就本包。
- 当前 D3 明确是 GNOME + Wayland。X11 是备用实现和可选实机验证路径，不得因能够测试 X11 就改变 Wayland 的隐私决策。
- 本指南不授权修改系统、安装依赖、操作真实服务或记录所有者的真实应用使用情况；这些操作仍需按第 1 节取得明确同意。
