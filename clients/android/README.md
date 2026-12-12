# clients/android/ — Android 客户端目录约定（预留）

> **本目录当前只有文档，没有任何代码。** 不创建可编译的 Android / Gradle 工程，
> 也不放 `build.gradle.kts`、`settings.gradle.kts`、`gradlew` 或 `AndroidManifest.xml`
> —— 那些会在真正实现时一次性引入。

## 为什么先只放 README

- 根目录的构建链是**按目录显式调用**的：`backend/` 用 setuptools，`frontend/` 用 Vite，
  `clients/core/` 与 `clients/windows/`、`clients/linux/` 各有独立 `pyproject.toml`。仓库里**没有**
  递归扫描 `clients/*` 的打包脚本，因此放一个只有 `README.md` 的目录不会被误判成
  Python 包或前端工程。
- 反过来，如果现在就放半成品 Gradle 工程，会带来三个实际问题：依赖与 SDK 版本锁不住、
  CI 需要额外 JDK/Android SDK、以及“看起来能编译但其实没接后端”的误导。
- 所以本目录在实现开始前**只承载约定**；协议契约放在
  [`docs/clients/android.md`](../../docs/clients/android.md)，避免文档散落两处。

## 目录规划（未来）

```
clients/android/
├── README.md                 # 本文件（目录约定 + 实现清单）
├── app/                      # 应用壳：UI、设置、WorkManager 调度、Keystore
│   ├── src/main/AndroidManifest.xml
│   └── src/main/java/.../
├── protocol/                 # 可复用的上报协议模块（Kotlin，无 Android UI 依赖）
│   ├── src/main/kotlin/.../   # 鉴权头、seq 幂等、字段序列化、错误分类
│   └── build.gradle.kts
├── build.gradle.kts
├── settings.gradle.kts
└── gradlew / gradle/wrapper/  # 实现时提交，固定 Gradle 版本
```

约定：

- **包名**：`com.example.presence.client` 只是占位；真正实现时由所有者确定域名倒写。
  包名不得包含个人信息或真实姓名。
- **协议模块**与 UI 解耦：`protocol` 不依赖 Android 框架（除 Keystore 适配层），
  这样未来 Wear OS 客户端可复用同一模块（`agent.md` 阶段 6）。
- **不把 Token、keystore、`local.properties`、签名文件提交进仓库**；
  `.gitignore` 在实现时补 `local.properties`、`*.jks`、`*.keystore`、`build/`。

## 未来实现清单（按顺序）

### 阶段 A：协议与鉴权

- [ ] 按 [`docs/clients/README.md`](../../docs/clients/README.md) 实现四个上报端点 +
      `server-time`：`Authorization`、`X-Timestamp`、`X-Nonce`、16 KB 上限。
- [ ] 持久化单调 `seq`（与心跳/字段/离线共享同一序列），`409` 视为成功。
- [ ] 错误分类与退避：`401` 停止、设备级 `403` 暂停 600 秒、`429` 读 `Retry-After`、
      网络/5xx 指数退避、`422` 丢弃并计数。
- [ ] Token 存 Android Keystore（加密后写 DataStore）；轮换与撤销流程可用。

### 阶段 B：采集与调度

- [ ] 电量、充电、网络类型、`screen_on`（必报）；UsageStats 可选，未授权时降级。
- [ ] `foreground` 只上报 `category` + 映射后的 `display_name`，**不上报包名原文**。
- [ ] WorkManager 周期任务（15 分钟）+ 事件触发的 expedited 一次性任务；
      不申请精确闹钟、不使用常驻前台服务。
- [ ] 本地队列（Room/SQLite）先写后传；`max_items`、`max_backfill` 与桌面端一致。
- [ ] 离线声明尽力而为；不阻止进程退出。

### 阶段 C：隐私与合规

- [ ] Manifest 只申请 `INTERNET`、`ACCESS_NETWORK_STATE`、`RECEIVE_BOOT_COMPLETED`、
      可选 `PACKAGE_USAGE_STATS`；不申请短信/通讯录/通话/定位/无障碍/通知监听。
- [ ] 日志、崩溃上报、遥测中无 Token、包名原文、SSID、通知/通讯录数据。
- [ ] 应用内提供「暂停上报」「清除本地缓存」，并清楚说明 UsageStats 用途。

### 阶段 D：验收

- [ ] 通过 [`docs/clients/android.md` §10](../../docs/clients/android.md#10-验收清单未来实现时逐条勾) 的全部验收项。
- [ ] 用**合成数据**在 `backend/tests/test_client_contract.py` 的 Android 预留载荷基础上
      扩展真实事件（该测试当前已固化 `platform="android"` 的字段子集与幂等语义）。
- [ ] 实机 Android 14 验证；后台耗电 < 1%/天。

## 相关文档

| 文档 | 内容 |
|---|---|
| [`docs/clients/README.md`](../../docs/clients/README.md) | 三端统一接入契约（鉴权、seq、端点、registry、错误码、隐私） |
| [`docs/clients/android.md`](../../docs/clients/android.md) | Android 专属契约与验收清单 |
| [`docs/14-mobile-reserved.md`](../../docs/14-mobile-reserved.md) | 手机端能力评估与方案背景 |
| [`docs/05-api-spec.md`](../../docs/05-api-spec.md) | API 全量规格与 21 个内置字段表 |

## 变更记录

| 日期 | 说明 |
|---|---|
| 2026-12-12 | 初版：目录约定 + 未来实现清单；明确当前不放任何代码 |
