# 内嵌 Tailscale（tsnet）用户态节点 —— Android 可行性 Spike

**日期**：2026-12-13
**结论**：**可行**。已在 Android API 37 的真实 app UID（受 NETLINK_ROUTE 限制）上跑通
`tsnet 启动 → 回环 HTTP 代理监听 → Java HttpURLConnection(Proxy.Type.HTTP) 接入` 全链路。
**唯一未验证项**：真正把数据送到 tailnet 内对端（本机没有 authKey，见 §8）。

---

## 1. 结论摘要

| 问题 | 答案 | 证据 |
|---|---|---|
| tsnet 能在 Android app 进程里起来吗？ | **能**。`START_OK ms=145`（热）/ `958`（冷） | §5.1 设备日志 |
| 不用 VpnService 吗？ | 是。不创建 VpnService、不需要 VPN 权限、不会占系统 VPN 槽位 | 代码里没有任何 `android.net.VpnService` |
| netlink 限制绕过了吗？ | 是，用官方 `feature/androidbin`。**有 A/B 对照**：去掉它就是 `netlinkrib: permission denied` | §5.2 |
| Java 能用现成 HttpURLConnection 吗？ | 能，只加一个 `Proxy.Type.HTTP`；CONNECT 与 absolute-URI 两条路都已实测 | §5.1、§4 |
| MagicDNS 生效吗？ | 结构上生效（域名在 Go 侧解析）。**未做端到端验证**（无 authKey） | §8 |
| 体积可接受吗？ | 打包后 arm64 的 `.so` **19.6MB**（strip 后）；APK 增量约 +19.6MB（或 +7.6MB，见 §6） | §6 |
| 编译耗时？ | `gomobile bind` 双 ABI 冷 **92.6s** / 热 **32.9s** | §6 |

**卡点**：没有卡点。所有原计划步骤都完成了，包括超出计划的一项——
用手搓 APK 在模拟器上做了**真机运行期验证**（因为不能跑 gradlew）。

---

## 2. 环境与产物

### 2.1 本次安装（全部在 D 盘，没有动系统级工具链）

| 项 | 版本 / 路径 |
|---|---|
| Go | `go1.27.5 windows/amd64`，便携 zip 解到 `D:\tools\go` |
| GOPATH / GOBIN / GOCACHE | `D:\tools\gopath` / `D:\tools\gopath\bin` / `D:\tools\gocache` |
| GOPROXY | `https://goproxy.cn,direct` |
| tailscale.com | `v1.106.5`（当前最新稳定） |
| golang.org/x/mobile（gomobile） | `v0.0.0-20261210021432-8278c22f72ca` |
| Android NDK | `D:\Android\Sdk\ndk\android-ndk-r28c`（28.2.13676358）与 `D:\Android\Sdk\ndk\android-ndk-r29`（29.0.14206865） |
| build-tools / platform | `36.0.0` / `platforms\android-37.0\android.jar` |
| 验证设备 | `emulator-5554`，`sdk_gphone64_x86_64`，**API 37**，app UID 10237 |

> Go 的配置用 `go env -w` 写在 `C:\Users\21451\AppData\Roaming\go\env`（几百字节的配置，不是安装）。
> **没有改任何系统级 PATH**；所有命令用绝对路径调用，或在单次调用里前置 PATH（见 §7）。

### 2.2 产出文件

```
clients/android/tailnet/
├── SPIKE.md                          ← 本文
├── go/                               ← Go 模块 presence.local/tailnet
│   ├── go.mod  go.sum
│   ├── tailnet.go                    ← Start/Stop/Status/ProxyPort/Logs + tsnet 装配
│   ├── proxy.go                      ← 回环 HTTP 代理（CONNECT + absolute-URI），含"为什么不能 SOCKS5"论证
│   ├── android.go                    ← Android 专用：引入 feature/androidbin（含选型理由）
│   ├── android_nobin.go              ← 负面对照：-tags ts_no_androidbin 时复现失败
│   ├── devtools_desktop.go           ← 仅桌面的直连开关（不进 AAR）
│   └── cmd/deskcheck/main.go         ← 桌面自测程序
├── harness/                          ← 手搓最小 APK，用于真机验证（不依赖 gradle）
│   ├── AndroidManifest.xml  res/values/strings.xml
│   ├── src/com/presence/tsspike/MainActivity.java
│   ├── build-harness.ps1             ← aapt2 + javac + d8 + zipalign + apksigner 全流程
│   └── run-spike.ps1                 ← 打包→装机→启动→抓日志
├── java/com/presence/app/PresenceTailnet.java   ← App 侧集成用类（已 javac 编译验证）
└── dist/
    ├── tailnet.aar                   ← ★ 交付物，15.79MB（arm64-v8a + x86_64，已 strip）
    ├── tailnet-sources.jar           ← gomobile 顺带产出的 Java 源码（可读，便于排查）
    ├── tailnet-nobin-amd64.aar       ← 负面对照用（复现 netlink 失败）
    ├── tsspike.apk                   ← 手搓验证 APK（20.35MB，x86_64）
    └── tsspike.apk.idsig
```

---

## 3. 每步命令与结果

### 步骤 1：装 Go

```powershell
# 下载并校验（sha256 与 go.dev/dl/?mode=json 一致）
Invoke-WebRequest 'https://go.dev/dl/go1.27.5.windows-amd64.zip' -OutFile D:\tools\go.zip
Get-FileHash D:\tools\go.zip -Algorithm SHA256      # d32fac0b...e1847 ✓
Expand-Archive D:\tools\go.zip -DestinationPath D:\tools\go-tmp
Move-Item D:\tools\go-tmp\go D:\tools\go

D:\tools\go\bin\go.exe env -w GOPROXY=https://goproxy.cn,direct
D:\tools\go\bin\go.exe env -w GOPATH=D:\tools\gopath
D:\tools\go\bin\go.exe env -w GOBIN=D:\tools\gopath\bin
D:\tools\go\bin\go.exe env -w GOCACHE=D:\tools\gocache
```

结果：`go version go1.27.5 windows/amd64`。下载 20.6s / 75.5MB。

### 步骤 2：Go 模块

```powershell
cd D:\森林status\presence\clients\android\tailnet\go
D:\tools\go\bin\go.exe mod init presence.local/tailnet
D:\tools\go\bin\go.exe get tailscale.com@v1.106.5
D:\tools\go\bin\go.exe get -tool golang.org/x/mobile/cmd/gobind   # gomobile bind 强制要求
D:\tools\go\bin\go.exe mod tidy
D:\tools\go\bin\go.exe build ./...      # exit 0，冷 95.5s
```

桌面自测（**不需要 tailnet**，用 `-direct` 只验证代理管线）：

```powershell
D:\tools\go\bin\go.exe run ./cmd/deskcheck -direct
```

```
[start] status={"state":"started","backendState":"NeedsLogin","proxyPort":13199,...}
[fetch] OK   https https://goproxy.cn/   code=200 bytes=8205
[fetch] OK   http  http://example.com/   code=200 bytes=577
[raw-CONNECT] OK   code=200
RESULT: all checks passed
```

→ **CONNECT 隧道、absolute-URI 转发、真实 TLS 握手过隧道** 三条都通，
说明代理协议层写对了，与 tailnet 无关。

### 步骤 3：NDK + gomobile

NDK 直链从 `repository2-3.xml` 里取，并校验 sha1：

| 包 | 文件 | 大小 | sha1 |
|---|---|---|---|
| `ndk;28.2.13676358` | `android-ndk-r28c-windows.zip` | 713MB | `086bba43…` ✓ |
| `ndk;29.0.14206865` | `android-ndk-r29-windows.zip` | 795MB | `ab3bb30f…` ✓ |

```powershell
D:\tools\go\bin\go.exe install golang.org/x/mobile/cmd/gomobile@latest
$env:PATH = 'D:\tools\go\bin;D:\tools\gopath\bin;' + $env:PATH   # gomobile 自己要去 PATH 找 go
$env:ANDROID_HOME='D:\Android\Sdk'; $env:ANDROID_NDK_HOME='D:\Android\Sdk\ndk\android-ndk-r29'
$env:JAVA_TOOL_OPTIONS='-Dfile.encoding=UTF-8'                   # 必须，见 §9 坑 4
D:\tools\gopath\bin\gomobile.exe init

D:\tools\gopath\bin\gomobile.exe bind `
    -target 'android/arm64,android/amd64' `
    -androidapi 35 -javapkg 'com.presence' -ldflags '-w -s' `
    -o ..\dist\tailnet.aar presence.local/tailnet
```

> ⚠️ `-target` 的值里有逗号，**在 PowerShell 里必须加引号**，否则被当成数组。

### 步骤 4：设备运行期验证（超出原计划，但是最有价值的一步）

不能跑 gradlew（硬约束），所以用 build-tools 手搓了一个最小 APK：

```powershell
cd D:\森林status\presence\clients\android\tailnet\harness
pwsh -File .\run-spike.ps1 -Abi x86_64        # build → install → am start → 抓日志
```

流水线：`aapt2 compile` → `aapt2 link` → `javac` → `d8` → 打包（classes.dex + lib/x86_64/libgojni.so）
→ `zipalign -p 4` → `apksigner sign`（自动生成 debug keystore）。

---

## 4. AAR 与方法签名

### 4.1 AAR 内容（`dist/tailnet.aar`，15.79MB）

```
       146  AndroidManifest.xml        (minSdkVersion=35, package=go.tailnet.gojni)
        60  proguard.txt              (-keep class go.** / com.presence.**)
    10,034  classes.jar
19,644,648  jni/arm64-v8a/libgojni.so
21,311,400  jni/x86_64/libgojni.so
```

### 4.2 Java API（`javap` 实测）

```java
public abstract class com.presence.tailnet.Tailnet {
  public static void touch();                                   // 触发 System.loadLibrary
  public static native String start(String dir, String authKey, String hostname) throws Exception;  // 返回状态 JSON
  public static native void   stop() throws Exception;
  public static native String status();                         // 状态 JSON
  public static native long   proxyPort();                      // 注意：Go int → Java long
  public static native String logs();                           // 最近 400 行日志
}
```

`status()` 的 JSON：

```json
{"state":"started|running|error|stopped",
 "backendState":"NeedsLogin|Starting|Running|...",
 "selfIPs":["100.x.y.z"], "magicDNSName":"node.tailnet.ts.net.",
 "proxyPort":41385, "proxyURL":"http://127.0.0.1:41385",
 "hostname":"...", "dir":"...", "authURL":"https://login.tailscale.com/a/...",
 "lastError":""}
```

**`state` 是"能不能用"的唯一判据**：只有 `running` 才有数据面（`started` = 引擎起来了但还没登录/没连上）。

---

## 5. 实测日志（emulator-5554，API 37，app UID 10237）

### 5.1 正常路径（带 `feature/androidbin`）

```
I TSNETSPIKE: DEVICE sdk=37 abi=x86_64 uid=10237
I TSNETSPIKE: LOAD_OK  ms=37
I TSNETSPIKE: START_OK ms=145 status={"state":"started","backendState":"NeedsLogin",
                                        "proxyPort":39215,"proxyURL":"http://127.0.0.1:39215",...}
I TSNETSPIKE: PROXY_PORT=39215
...
I TSNETSPIKE: STATUS[1]={...,"authURL":"https://login.tailscale.com/a/g660091b66451023a"}
I TSNETSPIKE: RAW_CONNECT=resp=HTTP/1.1 503 Service Unavailable: tailnet node not ready
I TSNETSPIKE: FETCH_HTTPS=ERR java.io.IOException: Unexpected response code for CONNECT: 503
I TSNETSPIKE: FETCH_HTTP=ERR java.io.IOException: Cleartext HTTP traffic to example.com not permitted
I TSNETSPIKE: DONE
```

逐条解读：

* `START_OK` —— **核心结论**：netstack/magicsock/control 在 app UID 下全部起来了。
* `authURL` —— 设备能连 controlplane，并拿到交互式登录链接（说明出网正常）。
* `RAW_CONNECT=...503` —— **代理协议层在设备上工作正常**：收到 CONNECT、尝试拨号、
  因为节点没登录而按设计快速失败成 503（不是超时、不是连接被拒）。
* `FETCH_HTTPS=Unexpected response code for CONNECT: 503` ——
  **Java 的 `HttpsURLConnection` 确实用上了我们的代理**（它自己完成了 CONNECT 握手并读到 503）。
  也就是说 `Proxy.Type.HTTP` 接线正确，差的只是登录。
* `FETCH_HTTP=Cleartext HTTP traffic not permitted` —— Android 平台策略（targetSdk≥28）
  在**进入代理之前**就拦掉了明文 http。这是集成必读项，见 §9 坑 7。

### 5.2 负面对照（`-tags ts_no_androidbin`，同一份代码、同一个设备）

```
I TSNETSPIKE: LOAD_OK ms=133
I TSNETSPIKE: START_FAIL ms=144 go.Universe$proxyerror:
    tailnet: tsnet start: tsnet: route ip+net: netlinkrib: permission denied
```

同时 logcat 里能看到内核侧的对应拒绝：

```
avc: denied { bind } ... tclass=netlink_route_socket permissive=0 bug=b/155595000 app=com.presence.tsspike
```

→ **因果闭环**：Android 的 netlink 限制是真的；`feature/androidbin` 是让它能起来的直接原因。

复现命令：

```powershell
D:\tools\gopath\bin\gomobile.exe bind -target 'android/amd64' -androidapi 35 `
    -javapkg 'com.presence' -tags 'ts_no_androidbin' `
    -o ..\dist\tailnet-nobin-amd64.aar presence.local/tailnet
pwsh -File .\build-harness.ps1 -Abi x86_64 -Aar ..\dist\tailnet-nobin-amd64.aar -Out ..\dist\tsspike-nobin.apk
```

---

## 6. 体积与耗时

### 6.1 耗时（Windows，D 盘，冷/热 Go build cache）

| 操作 | 冷 | 热 |
|---|---|---|
| `go build ./...`（桌面全量依赖） | 95.5s | 数秒 |
| `gomobile bind` arm64 only | 73.1s | — |
| `gomobile bind` arm64 + amd64 | 92.6s | 32.9s ~ 39s |
| 手搓 APK（aapt2/javac/d8/签名） | ~15s | ~15s |
| 设备上 `Tailnet.start()` | 958ms | 145 ~ 436ms |

### 6.2 体积（同一个包，x86_64 对比最直观）

| 构建方式 | `.so` | AAR |
|---|---|---|
| 默认（含 DWARF/符号表） | 40.17 MB | ~14.6 MB/ABI |
| `-ldflags '-w -s'` | **20.32 MB** | 8.28 MB |
| `-ldflags '-w -s'` + 最小特性集（80 个 `ts_omit_*`） | **15.35 MB** | 6.31 MB |

最终交付的 `tailnet.aar`（双 ABI + strip）= **15.79MB**，其中
`arm64-v8a/libgojni.so` = **19.64MB**，`x86_64/libgojni.so` = 21.31MB。

**对 App 的实际影响**：只保留 `arm64-v8a` 时

* AGP 9 默认 `extractNativeLibs=false`（.so 以未压缩方式存进 APK）→ **APK +19.6MB**；
* 若设 `android.packagingOptions.jniLibs.useLegacyPackaging = true`（deflate）→
  **APK +约 7.6MB**，代价是安装时解压、磁盘上仍占 19.6MB。

> `-ldflags '-w -s'` 是**零功能风险**的收益（只去掉 DWARF 与符号表，Go 的 panic 栈
> 靠 pclntab 仍然可读——§5.1 的原始 panic 就是在未 strip 版上读到的，strip 后同样可读）。
> 建议默认加上。
> 最小特性集那档（再省 24%）**未做功能验证**，其中包含 `ts_omit_dns`/`ts_omit_nattraversal`
> 之类的敏感项，要用前必须自己验证 MagicDNS 与直连是否还正常。生成命令：
> `go run tailscale.com/cmd/featuretags -min -tsnet -add 'androidbin,nattraversal,dns'`

---

## 7. Android 侧集成最小改动清单

### 7.1 依赖（**这是唯一需要改构建文件的地方，本次未做**）

```kotlin
// app/build.gradle.kts 的 dependencies {}
implementation(files("tailnet/dist/tailnet.aar"))
// 或者把 AAR 放进 libs/ 后：implementation(files("libs/tailnet.aar"))
```

```kotlin
// 只保留 arm64（可选，省半个包）
android { defaultConfig { ndk { abiFilters += listOf("arm64-v8a") } } }
```

**不需要**：`externalNativeBuild`、`cmake`、`ndkVersion`、任何 Go 工具链、`VpnService` 声明。

> 注意 `-androidapi 35` 导致 AAR manifest 写的是 `minSdkVersion=35`；App 的 minSdk 是 36，
> manifest merger 取 max 后是 36，**不冲突**。详见 §9 坑 3。

### 7.2 manifest（只加权限）

```xml
<uses-permission android:name="android.permission.INTERNET" />            <!-- 通常已有 -->
<uses-permission android:name="android.permission.ACCESS_NETWORK_STATE" /> <!-- 建议 -->
```

**不要**加 `BIND_VPN_SERVICE` / `android.net.VpnService` 相关的东西——这正是本方案的目的。

### 7.3 代码（一个类 + 一行改法）

1. 把 `java/com/presence/app/PresenceTailnet.java` 放进 `app/src/main/java/com/presence/app/`
   （已用 `javac` 对着真 AAR 编译通过）。
2. 上报器里把
   `(HttpURLConnection) url.openConnection()`
   改成
   `(HttpURLConnection) PresenceTailnet.open(url, 15000, 20000)`。
3. 初始化顺序（**必须后台线程**）：
   `ensureStarted(ctx, authKey, hostname)` → 轮询 `isRunning()`（≤30s）
   → 之后每次上报走代理。

```java
new Thread(() -> {
    PresenceTailnet.ensureStarted(ctx, BuildConfig.TS_AUTHKEY, "presence-" + deviceId);
    for (int i = 0; i < 60 && !PresenceTailnet.isRunning(); i++) {
        try { Thread.sleep(500); } catch (InterruptedException ignored) {}
    }
    // 主机名交给 Go 侧 MagicDNS 解析
    HttpURLConnection c = (HttpURLConnection)
        PresenceTailnet.open(new URL("https://presence-server/api/report"), 15000, 20000);
    c.getResponseCode();
}).start();
```

4. `dir` **必须**用 `context.getFilesDir()`（不是 cacheDir）：nodekey/state 要长期存活，
   否则每次冷启动都要重新登录。已由 `PresenceTailnet` 内部处理。

---

## 8. 剩余风险 & 未验证项

| # | 项 | 影响 | 说明 / 建议 |
|---|---|---|---|
| 1 | **没有真 tailnet 端到端验证** | 中 | 本机无 `TS_AUTHKEY`，所以「经代理访问 tailnet 内 MagicDNS 主机」只验证到"代理拨号入口"和"域名在 Go 侧解析"的设计层面。**上线前必须补一次**：设 `TS_AUTHKEY` 后 `am start -e authkey tskey-auth-xxx -e target presence-server`，看 `FETCH_TARGET_HTTPS=code=200` |
| 2 | 明文 `http://` 被平台拦 | 低 | 上报地址必须是 `https://`（推荐）。若必须明文，需 `usesCleartextTraffic`/network-security-config（会影响整个 App 的安全姿态） |
| 3 | 冷启动 ~1s + 首包拨号延迟 | 低 | `START_OK` 在设备上 145~958ms。建议 `Application.onCreate` 就预热，别等要上报时才起 |
| 4 | 无 exit node 时不能访问公网 | 设计如此 | tsnet 的 Dial 只走 tailnet；访问公网需要 exit node。本方案只访问 tailnet 内服务，正好不需要 |
| 5 | 体积 +19.6MB（arm64） | 中 | 用 `-ldflags '-w -s'`（已做）+ abiFilters arm64 + 可选 omit tags |
| 6 | AAR manifest 带 `package=` / minSdk=35 | 低 | AGP 8+ 对**依赖 AAR** 仍接受 `package` 属性；若 merge 报错，解开 AAR 把 `AndroidManifest.xml` 的 `package=` 删掉重打包即可 |
| 7 | 进程被杀后 tsnet 需要在下次启动恢复 | 低 | state 在 filesDir 里，复用 nodekey，不需要重新登录；但 `Start()` 仍需重新调用 |
| 8 | `os.Setenv` 污染进程环境 | 低 | 见坑 5。设置了 `TS_LOGS_DIR`/`TMPDIR`（TMPDIR 仅在为空时设）。二者都在 App 私有目录内 |
| 9 | 后台被系统冻结 | 中 | App 进 cached 状态后 Doze 会掐网络；需配合前台服务/WorkManager 重试策略。这与"要不要加前台服务"是产品决策 |
| 10 | authKey 泄露风险 | 高 | 不要硬编码进 APK。用服务端下发 + 短期可复用 key，或走交互式登录（本方案已支持，`authURL` 可显示给用户） |

---

## 9. 踩坑记录（全部亲测，含错误原文）

### 坑 1：gomobile 找不到 `go`
```
gomobile.exe: 'go version' failed: exec: "go": executable file not found in %PATH%
```
gomobile 不看 `GOROOT`，只用 `PATH`。每次调用前 `$env:PATH='D:\tools\go\bin;...'`。

### 坑 2：`gomobile bind` 要求模块里显式声明 x/mobile
```
gomobile bind requires golang.org/x/mobile in the current module, but it is not in the module dependency graph.
    → go get -tool golang.org/x/mobile/cmd/gobind
```
必须用 `-tool` 形式（写进 `go.mod` 的 tool 指令），否则 `go mod tidy` 会把它清掉。
（旧教程里的 `gomobile init` 已经不够了。）

### 坑 3：`-androidapi 36` 装不上 —— NDK 侧最大只到 35
```
gomobile.exe: ANDROID_NDK_HOME specifies D:\Android\Sdk\ndk\android-ndk-r28c, which is unusable:
              unsupported API version 36 (not in 21..35)
```
查证：**NDK r28c 和 r29 的 `meta/platforms.json` 都是 `"max": 35`**，
`sysroot/usr/lib/aarch64-linux-android/` 下也确实只有 `21..35`。
gomobile 读这个文件做范围校验，所以 `-androidapi 36` 直接被拒。
**结论：用 `-androidapi 35`**。理由：
* `-androidapi` 只影响传给 clang 的 `--target=aarch64-linux-android35` 与 AAR 里的
  `minSdkVersion=35`；App 的 minSdk 是 36，manifest merger 取 max，无冲突；
* Go 不链接任何 API-36 才有的 libc 符号，功能上等价；
* 真要用 36 得装 NDK r30+（本机没装，需要再下 ~700MB）。

### 坑 4：中文注释把 javac 打死了（**最阴的一个**）
```
tailnet\Tailnet.java:38: 错误: 编码 GBK 的不可映射字符 (0x80)
    hostname: 节点在 tailnet 里显示的名字；空串则用 tsnet 默认值。
                                                        ^
26 个错误
```
gomobile 会把 Go 的 doc 注释原样搬进生成的 Java Javadoc，而它的 `javac` 调用
**没有传 `-encoding`**（`cmd/gomobile/bind_androidapp.go:288`），于是 javac 用平台
默认字符集（本机中文 Windows = GBK）去读 UTF-8 文件 → 炸。
**解法**：`$env:JAVA_TOOL_OPTIONS='-Dfile.encoding=UTF-8'`（JDK 17 有效）。
否则就只能把所有 Go 注释改成纯 ASCII。**建议把这一条固化进构建脚本**。

### 坑 5：设备上 tsnet 直接 panic —— `no safe place found to store log state`
```
panic: no safe place found to store log state
  tailscale.com/logpolicy.LogsDir            logpolicy/logpolicy.go:283
  tailscale.com/ipn/ipnlocal.NewLocalBackend local.go:698
  tailscale.com/tsnet.(*Server).start        tsnet.go:1011
```
**这是 Android 上 tsnet 的必修补丁，不是我们的 bug。**
`logpolicy.LogsDir` 依次尝试 `$TS_LOGS_DIR` → 系统 state 目录 → `os.UserCacheDir()`
（Android 上 `$HOME` 未设 → 失败）→ `os.Getwd()`（Android 上恒为 `/` → 跳过）
→ `os.MkdirTemp("")`（`$TMPDIR` 未设 → 失败）→ **panic**。
**解法**（已在 `tailnet.go` 的 `start()` 里实现）：

```go
os.MkdirAll(filepath.Join(dir, "logs"), 0o700)
os.Setenv("TS_LOGS_DIR", filepath.Join(dir, "logs"))
if os.Getenv("TMPDIR") == "" { os.Setenv("TMPDIR", filepath.Join(dir, "tmp")) }
```
容器/嵌入式等其他没有 HOME 的环境同样会中招。

### 坑 6：`tsnet.Dial` 在节点未运行时**阻塞**而非报错
没登录时 `srv.Dial` 会卡在内部的 `awaitRunning` 上，Java 侧只会看到 `SocketTimeoutException`
（实测卡满 20s）。已加门控：`state != "running"` 时立刻返回 `errNotReady`，
代理翻成 **HTTP 503**（可重试），真正的对端不可达才是 502。

### 坑 7：`http://` 在 targetSdk≥28 上被平台拦，**即使走代理**
```
FETCH_HTTP=ERR java.io.IOException: Cleartext HTTP traffic to example.com not permitted
```
Java 在 `openConnection` 之后、发起 CONNECT 之前就查了 NetworkSecurityPolicy。
→ 上报地址用 `https://`。

### 坑 8：`-javapkg=com.presence.tailnet` 被 PowerShell 拆开
```
gobind ... -javapkg=com .presence.tailnet -o ... → no exported names in the package ".presence.tailnet"
```
带点号的 `-flag=value` 在 pwsh 里传给原生 exe 会被拆成两个 argv。
**解法**：空白分隔形式 `-javapkg 'com.presence.tailnet'`，或加引号。
同理 `-target 'android/arm64,android/amd64'` 的逗号也必须引号（否则被当数组）。

### 坑 9：`gomobile bind` 的 Java 包名是 **prefix + Go 包名**
`-javapkg com.presence.tailnet` + Go 包 `tailnet` → `com.presence.tailnet.tailnet.Tailnet`（重复一层）。
要用 `-javapkg com.presence` 才能得到 `com.presence.tailnet.Tailnet`。**本文档用的是后者。**

### 坑 10（仅影响手搓 APK，不影响正常 gradle 工程）：aapt2 不认非 ASCII 路径
```
aapt2.exe: D:\森林status\...\harness\res: error: failed to open directory: 系统找不到指定的文件。(2)
```
同一个 `res` 目录复制到 `C:\...\Temp\` 下就正常。工程路径含中文（`森林status`），
所以 `harness/build-harness.ps1` 会先把所有输入 stage 到 `%TEMP%` 下的纯 ASCII 目录。
附带两个小坑：`aapt2 link` 需要先 `aapt2 compile`；`d8` 必须把 AAR 的 `classes.jar`
一起喂进去，否则运行时 `NoClassDefFoundError: com/presence/tailnet/Tailnet`。

---

## 10. 替代方案（若将来判定不可用）

| 方案 | 代价 | 何时选它 |
|---|---|---|
| **A. 官方 Tailscale Android App + MagicDNS** | 零开发；但要求用户装官方 App 并登录同一 tailnet，且**它会占用系统 VPN 槽**（与"同时在跑别的 VPN"的诉求直接冲突） | 内部工具、能约束用户环境时 |
| **B. `tailscale.com/tsnet` + 系统 DNS/HTTP 直连（不用代理）** | 不行：MagicDNS 名字在系统解析器里查不到 | —— |
| **C. SOCKS5（tsnet 自带）** | Java 会在本地解析域名 → MagicDNS 失效（除非用 `SOCKS5h`，`HttpURLConnection` 不支持） | 只在目标是 IP 字面量时 |
| **D. 在服务端暴露公网 HTTPS + 证书** | 最简单、最稳；放弃 tailnet 的内网语义，需做鉴权与端口暴露 | 若"必须在 tailnet 内"不是硬需求，**这个应该优先考虑** |
| **E. VpnService 内嵌 tsnet（tun 模式）** | 与用户其它 VPN 互斥，且要处理所有 App 分流；代码量最大 | 需要"整机流量进 tailnet"时 |
| **F. WireGuard 用户态 + 手搓 netstack 客户端** | 自己维护 MagicDNS/控制面，工作量大几个量级 | 不推荐 |

---

## 11. 复现清单（从零到结论）

```powershell
# 0) 前置：Go 1.27.5 在 D:\tools\go，NDK r29 在 D:\Android\Sdk\ndk\android-ndk-r29

# 1) 构建 AAR（双 ABI，strip）
$env:PATH='D:\tools\go\bin;D:\tools\gopath\bin;' + $env:PATH
$env:ANDROID_HOME='D:\Android\Sdk'; $env:ANDROID_NDK_HOME='D:\Android\Sdk\ndk\android-ndk-r29'
$env:JAVA_TOOL_OPTIONS='-Dfile.encoding=UTF-8'
cd D:\森林status\presence\clients\android\tailnet\go
D:\tools\gopath\bin\gomobile.exe bind -target 'android/arm64,android/amd64' `
    -androidapi 35 -javapkg 'com.presence' -ldflags '-w -s' `
    -o ..\dist\tailnet.aar presence.local/tailnet

# 2) 桌面验代理（无需 tailnet）
D:\tools\go\bin\go.exe run ./cmd/deskcheck -direct

# 3) 设备验 tsnet（模拟器/真机）
cd ..\harness
pwsh -File .\run-spike.ps1 -Abi x86_64
adb logcat -d -s TSNETSPIKE

# 4) 有 authKey 时补端到端（**本 spike 未做**）
pwsh -File .\run-spike.ps1 -Abi x86_64 -WaitSeconds 45 `
     -Extra '-e authkey tskey-auth-xxxx -e target presence-server'
```
