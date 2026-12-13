# clients/android/ — Android 客户端

Personal Presence Dashboard 的手机端上报器。它做三件事：**读本机状态**（只读）、**先写本地队列**、
**按契约上报**；另外提供一个「概览」页，让主人自己看一眼访客此刻看到的公开状态。

- 界面语言：Native（暖白画布 + 顶部冷雾与一团暖光、浮动玻璃面板、系统字体、一枚琥珀色调、浮动胶囊标签栏）。
- 协议契约：[`docs/clients/android.md`](../../docs/clients/android.md)（鉴权、字段子集、队列、隐私红线、验收清单）。
- 目标平台：`platform="android"`、`kind="phone"`；与电脑端共用同一套上报接口与 Token 模型。

## 1. 现在有什么

| 能力 | 状态 | 位置 |
|---|---|---|
| 设备配对（地址 + 设备 ID + 令牌，先验签再落盘） | ✅ | `ui/PairActivity.java` |
| 令牌加密存储（Android Keystore + AES/GCM） | ✅ | `data/TokenCipher.java` |
| 电量 / 充电 / 网络类型 / 屏幕点亮 | ✅ | `collect/Collector.java` |
| 前台应用（分类 + 映射展示名，**不发包名原文**） | ✅ 需授权 | `collect/UsageCollector.java`、`collect/AppMap.java` |
| 最近输入时间（弱证据） | ✅ 需授权 | `collect/UsageCollector.java` |
| 本地队列 + 单调 seq + 补传 / 幂等 | ✅ | `data/Store.java`、`sync/Reporter.java` |
| 周期上报（JobScheduler 15 分钟）+ 事件补报 | ✅ | `sync/SyncScheduler.java`、`sync/PeriodicSyncService.java` |
| 断网 / 5xx / 429 / 422 / 401 分级处理 | ✅ | `sync/Reporter.java` |
| 暂停上报（尽力发 `offline`）、清除本地缓存 | ✅ | `settings` 屏 |
| 概览：公开状态、设备列表、设备详情面板 | ✅ | `screens/OverviewScreen.java` |
| 概览：服务器通信状态（可达性 + 延迟 + 队列） | ✅ | `net/ServerProbe.java`、`screens/OverviewScreen.java` |
| 本机：电量、最近活动时间带、队列与上报记录 | ✅ | `screens/DeviceScreen.java` |
| 本机：电量统计（24 小时曲线 + 最高/最低/充电时长） | ✅ | `ui/BatteryChartView.java`、`data/Store.java` |
| 主题切换：琥珀 / 暗黑 / 蓝粉白 | ✅ | `ui/ThemeSpec.java`、`ui/Palette.java`、设置页「配色」 |
| 网络变化提醒（Wi-Fi / 移动数据 / 出口 IP） | ✅ | `sync/NetworkWatch.java`、`notify/NetworkNotifier.java` |
| 本机：信号强度（Wi-Fi / 蜂窝）与出口 IP | ✅ | `collect/NetworkMonitor.java`、`net/ExitIpProbe.java` |
| 本地网络数据与「清除网络数据」 | ✅ | `data/Store.java`（`net_events` / `rssi_samples`） |
| 内嵌 tailnet（tsnet，不走系统 VPN） | ⚙️ 已接入，默认关闭 | `net/TailnetBridge.java`、`tailnet/`（gomobile AAR） |
| 内嵌浏览（WebView 出口走内嵌 tailnet） | ✅ | `WebActivity.java`、`net/WebViewGateway.java` |
| 深色外观 | ✅ | `res/values-night/` + `ThemeSpec` |
| 单元测试（时间文案、地址规范化） | ✅ | `app/src/test/` |

**尚未实现**：SSE 实时推送（手机端不需要，公开页轮询已够）、Wear OS（阶段 6）、多语言。

## 2. 目录

```
clients/android/
├── app/src/main/java/com/ciallo/status_online/
│   ├── MainActivity.java        # 外壳：三屏 + 浮动胶囊标签栏 + 公开状态轮询
│   ├── PresenceApp.java         # 进程级单例：配置 / 本地库 / 上报器 / 网络与系统事件注册
│   ├── collect/                 # 采集：系统字段、使用情况、包名映射
│   ├── data/                    # Prefs、Keystore 加密、SQLite 队列与日志
│   ├── net/                     # ApiClient（四个上报端点 + 校时）、PublicApi（ETag）
│   ├── model/                   # 公开状态的数据模型
│   ├── sync/                    # Reporter、JobScheduler、开机与事件接收器、网络监听
│   ├── screens/                 # 概览 / 本机 / 设置
│   └── ui/                      # Native 设计系统：调色板、玻璃、氛围、数字、图表、面板、配对页
├── app/src/main/assets/app_map.json   # 包名 → 展示名 + 分类（本地映射，不联网）
├── app/src/test/                # 单元测试
└── tools/                       # 本地联调脚本（不属于构建产物）
```

界面全部用代码构建而不是 XML：设计令牌集中在 `ui/Palette` 与 `ui/Ui`，
避免出现「布局里又冒出一个 12dp 圆角」这类破坏设计语言的情况。

## 3. 本地联调（已含服务端示例）

服务端在 `presence/backend`。三个终端：

```powershell
# 1) 起服务端（数据落在独立目录，不碰 data/presence.db）
cd presence/backend
$env:PRESENCE_ADMIN_TOKEN = "<自选管理令牌>"
$env:PRESENCE_DATA_DIR   = "D:/森林status/presence/data/android-dev"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765

# 2) 建设备 + 签发 Token（写进 clients/android/tools/.dev-env.json，已 gitignore）
cd presence
$env:PRESENCE_ADMIN_TOKEN = "<同一个管理令牌>"
.\backend\.venv\Scripts\python.exe clients\android\tools\dev_env.py --base-url http://127.0.0.1:8765

# 3)（可选）模拟一台电脑，让概览页有多设备
.\backend\.venv\Scripts\python.exe clients\android\tools\simulate_desktop.py --mode active
```

模拟器连宿主机：`adb reverse tcp:8765 tcp:8765`，App 里服务器地址填 `http://127.0.0.1:8765`。

### 3.1 两个环境坑（已修，别再踩）

**① 中文路径 → 单元测试全类 `ClassNotFoundException`**

根因（已用最小实验钉死，不是推测）：Gradle 把过长的命令行写成 `@argfile` 交给 java 启动器展开，
**启动器按系统 ANSI 代码页解码**（本机 `chcp` = 936 → GBK），而 Gradle 用 daemon 的默认字符集写它
（JDK 18+ 默认 UTF-8）。写 UTF-8、读 GBK，classpath 里的 `D:\森林status\...` 变成乱码，
于是连 JUnit 自己都加载不到。

| `@argfile` 写成 | classpath 含中文 | 结果 |
|---|---|---|
| UTF-8 | 是 | `ClassNotFoundException` |
| **GBK** | 是 | 正常 |
| UTF-8 | 否 | 正常 |

修复：`gradle.properties` 里 `org.gradle.jvmargs=-Xmx2048m -Dfile.encoding=GBK`（daemon 字符集必须等于
系统 ANSI 代码页）；同时 `app/build.gradle.kts` 用 `compileOptions.encoding = "UTF-8"` **显式钉住源码编码**，
不让 Java 源码跟着 daemon 走。另外加了一条配置期自检：只要工程路径含非 ASCII 且 daemon 字符集与
`sun.jnu.encoding` 不一致，构建就会打印

```
[presence] 工程路径含非 ASCII 字符，但 Gradle daemon 默认字符集(UTF-8) 与系统编码(GBK) 不一致：…
```

所以那行被误删时不用再查一遍；改完务必 `gradlew --stop` 重启 daemon 才生效。

**② 模拟器到宿主机 `10.0.2.2` 不通**

本机模拟器的默认网络被标成 `MOBILE[NR] … PARTIAL_CONNECTIVITY`：系统认为「没有可访问互联网的
能力」，但 `adb reverse` 的目标其实完全可达。原先的发送闸门看 `NET_CAPABILITY_INTERNET`，
于是把能发出去的数据压死在队列里，界面上还只写「网络不可用」。

修复：闸门只看**有没有连上任何网络**（`Collector.hasAnyNetwork`），不再看系统是否「验证过联网」；
失败原因分三档（`Reporter.failureReason`，有单测）：`服务器错误 n` / `设备无网络` / `服务器不可达`
与 `网络未验证，服务器不可达`。这样局域网、模拟器、`adb reverse` 都能正常发送，
而真正的断网仍然会直接入队、不白耗电。

实测：开飞行模式 → 队列 0→4、状态「设备无网络，已排队」；关飞行模式 → 队列 4→0，服务端无重复 seq。


装包：

```powershell
cd presence/clients/android
$env:JAVA_HOME = "E:/Android_Studio/jbr"
.\gradlew.bat :app:assembleDebug :app:testDebugUnitTest :app:lintDebug
# 产物：app/build/outputs/apk/debug/app-debug.apk
```

`tools/inspect_shot.py` 可以把截图转成调色板统计 + 亮度图，在没有图像输入的终端里做视觉回归。

## 4. 设计与隐私的约定

- **一个色调**：琥珀 `#B4791F` 只出现在「现在」那一行、选中标签、时间带的现在刻度上；
  `#F2C97A` 只当光和主按钮填充，按钮文字是墨色。每个屏琥珀标记 ≤ 4 处。
- **三套配色，一套结构**（`ui/ThemeSpec.java`）：换主题是整组令牌一起换 —— 画布、玻璃、
  墨色、唯一色调、氛围色；换完仍是「一份色调 + 两个灰阶」。
  - 琥珀（默认）：暖白画布 + 琥珀，跟随系统深浅；
  - 暗黑：近黑画布 + 琥珀，始终深色（`forceDark`）；
  - 蓝粉白：冷白画布，蓝做 tint、粉做 glow，跟随系统深浅。
  设置页「外观 → 配色」切换后直接 `recreate()`，所有屏都从 `Palette` 取色，不需要逐个通知。
- **数字是主角**：96pt / 64pt / 36pt、字重 500，单位约为字号的 40% 并转为灰色，两者共用基线。
- **底部标签栏的选中态是「玻璃透镜」**（`ui/RefractionPillDrawable.java`）。设计稿的参考写法是
  `well` 色药丸，但硬规则是「chrome 是玻璃」，所以这里按光学结构画：镜体上亮下暗、
  左上反射像、右下暖色焦散（用 glow 光）、上缘折射亮线、底缘聚光亮边；切换标签时高光横穿一次。
  深色外观下整体强度减半、底缘改由画框色收边。
  四项特征有脚本可测（不靠肉眼）：`tools/check_lens.py <png> --tab=N [--dark]`。
- **不申请多余权限**：`INTERNET`、`ACCESS_NETWORK_STATE`、`RECEIVE_BOOT_COMPLETED`、
  `POST_NOTIFICATIONS`（只用于「网络变化提醒」，拒绝后静默降级），以及可选的
  `PACKAGE_USAGE_STATS`（用户手动授予）。不读短信 / 通讯录 / 通知 / 剪贴板 / 定位 / SSID / 基站标识。
  **约定**：基站标识（CellIdentity、CID/TAC）等价于粗定位，即使功能上"能取"也不取 ——
  所以拿不到时界面显示「系统限制读取」，不申请定位权限去绕过。
- **网络与信号数据只存本机**：`net_events` 留 7 天、`rssi_samples` 留 3 天，60 秒节流，
  设置与本机页都能一键清除；上报体里没有任何网络/信号字段。
- **通知里打码 IP**：通知栏在锁屏可见，只显示 `127.0.0.*`；完整值只在本机页（本人主动查看）。
- **包名不出设备**：前台应用只上报 `category` 与 `app_map.json` 里的展示名。
- **令牌**：Keystore 加密后单独存一条 blob；界面只显示「已安全保存」；日志里没有令牌、包名、字段原值。
- **先写后传**：每次唤醒都把观测写进 SQLite 队列再发；断网期间队列累积，恢复后按 `seq` 补传，
  服务端 `(device_id, seq)` 去重，`409` 当成功。
- **不伪造**：拿不到的字段（未授权 UsageStats）就不发，服务端显示未知，不用旧值顶替。

## 5. 已知问题 / 待所有者决定

1. **离线阈值（对应 `docs/clients/android.md` §A2）**：服务端 `offline_after_seconds` 默认 180 秒，
   而手机受 JobScheduler 限制最快 15 分钟一次心跳，所以两次唤醒之间公开页会把这台手机显示成「离线」。
   要么放宽全局阈值，要么服务端按 `kind=phone` 用独立阈值 —— 这是 `backend/app/**` 的变更，
   需要所有者确认，客户端侧不能绕过。
2. **屏幕时间带只覆盖进程存活期间**：亮屏 / 灭屏是隐式广播，清单接收器收不到，只能在进程存活时动态注册。
   进程被杀期间的亮屏不再记录；图表对最后一段最多延伸 20 分钟，不伪造长时段。
3. **UsageStats 需要在系统设置里手动授予**：设置页开关会在未授权时跳转到系统页面并自动回弹。
4. **首次打开强制配对**：未配对时直接进配对页；配对失败会回滚到旧配置，不会把原有令牌弄丢。

## 6. 验收对照（`docs/clients/android.md` §10）

| 验收项 | 结果 |
|---|---|
| 电量、充电、网络类型、屏幕点亮与系统设置一致 | ✅ 模拟器改电量 68% / 拔充电后，公开接口与界面一致 |
| 未授权 UsageStats 时其余字段正常、`foreground` 为 `unavailable` | ✅ 未授权时不发该字段，服务端显示未知 |
| 断网期间进队列、恢复后按 seq 补传、服务端无重复 | ✅ 队列 0→4→0，服务端 749 条 ingest、0 条重复 seq |
| payload / 日志 / 崩溃日志无令牌、包名原文、SSID | ✅ 仅上报映射名；日志只记类型与错误码 |
| Token 存 Keystore | ✅ AES/GCM + Keystore；清除配对时删除密钥 |
| `platform="android"`、`kind="phone"` 正确显示为手机卡片 | ✅ 公开接口 `display_name=手机 state=active` |
| 公开 API 不含健康/生理字段 | ✅ 用服务端现有隐私测试覆盖（未改动服务端） |
| Android 14 实机 + 耗电 < 1%/天 | ⛔ 本轮只在 API 37 模拟器验证，实机耗电未测 |

## 7. 变更记录

| 日期 | 说明 |
|---|---|
| 2026-12-12 | 初版：只写目录约定与未来实现清单（无代码） |
| 2026-12-13 | 实现完整客户端：协议 / 采集 / 队列 / 调度 / 三屏界面 / 深色 / 单元测试 / 联调脚本；补本地联调与验收对照 |


