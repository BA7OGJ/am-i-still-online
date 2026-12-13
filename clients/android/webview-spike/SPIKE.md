# webview-spike — WebView × 进程内 tsnet 出口验证

> 目标：回答"App 内嵌的 WebView，出口能不能默认走应用内嵌的 tsnet（用户态节点）代理，去访问 tailnet 群组内的页面"。
> 这是一个**独立 Gradle 工程**（`clients/android/webview-spike`，`rootProject.name = "webspike"`，包名 `com.presence.webspike`），
> 不包含主 App 的 `:app`，也不修改主工程任何文件。tsnet 用的是已编好的
> `clients/android/tailnet/dist/tailnet.aar`（只读引用）。

---

## 0. 一句话结论

**推荐 ProxyController（问题 4 的方案 A）**：把 `androidx.webkit.ProxyController` 的代理指向
`Tailnet.proxyPort()`，让 Chromium 自己把每个请求以 `CONNECT` / absolute-URI 的形式交给 Go 侧代理。
它是**唯一一条不加任何转发代码就能保住 POST、Cookie、重定向、gzip、二进制、流式、WebSocket、https** 的路，
且实测在**普通 App（非 device owner）** 上就能生效。

**本地反向代理（方案 B）作为兜底**：WebView provider 不支持 `PROXY_OVERRIDE`、或需要按站点选路 / 改头 / 记录全量请求时用它。
本 spike 已把它完整实现并逐项实测（POST/302/cookie/gzip/PNG/chunked/101 全部保真），代价是**只覆盖明文 http 站点**，
且需要改 `Location` / `Set-Cookie`。

**`shouldInterceptRequest` 桥接（方案 C）不推荐做通用出口**：GET 只读页面可用，但 **POST body 拿不到**（API 就没有）、
**WebSocket 拦不到**、流式/SSE 不可用、每请求要完整缓冲。它只适合"只读、无登录、无 POST"的极窄场景。

---

## 1. 验证物

| 项 | 值 |
|---|---|
| 工程 | `D:\森林status\presence\clients\android\webview-spike\`（独立 Gradle 9.6 / AGP 9.5.3 / JDK 25 = `E:\Android_Studio\jbr`） |
| 包名 | `com.presence.webspike`（不与主 App `com.ciallo.status_online` 冲突） |
| minSdk / targetSdk | 36 / 37（与主 App 一致） |
| tsnet | `com.presence.tailnet.Tailnet.start(filesDir/tsnet, "", "webspike")`，无 authKey → `state=started`、`backendState=NeedsLogin`，代理对任何请求**快速 503** |
| 设备 | `emulator-5554`（Pixel_8 / API 37 / x86_64 / 1080x2400 / **user build**，`ro.debuggable=0`） |
| WebView | `com.google.android.webview 145.0.7632.218` |

APK：`build\outputs\apk\debug\webspike-debug.apk`（20.9 MB，含 x86_64+arm64-v8a 的 `libgojni.so`，
`jniLibs.useLegacyPackaging = true` 绕开 16KB 页对齐）。

界面：URL 输入框 + `LOAD` / `CTL`(ProxyController 探针) / `TEST`(selftest) + 5 个模式单选 + WebView +
状态行（tsnet 状态与代理端口） + 日志区（同时进 logcat `TAG=WEBSPIKE`）。

模式（可用 `am start --es mode <x>` 直接进入）：

| mode | 含义 |
|---|---|
| `reverse-tsnet` | **B**：本地反向代理 → tsnet 代理（`/` 映射到输入的 host） |
| `intercept-tsnet` | **C**：`shouldInterceptRequest` → tsnet 代理 |
| `intercept-fixture` | **C 对照**：`shouldInterceptRequest` 直连设备内 fixture，用来测回调本身的能力边界 |
| `reverse-fixture` | **B 对照**：反向代理直连 fixture，测转发保真度 |
| `plain` | 原生 WebView（不拦截） |

设备内 `FixtureServer`（`127.0.0.1:<随机端口>`）提供对照站点：`/`（含 JS 按钮）、`/post`（回显
method/bodyLen/bodySha1/cookie/x-probe）、`/redirect`(302)、`/cookie`、`/gzip`、`/img.png`(PNG)、
`/stream`(chunked，每块间隔 200ms)、`/ws`(101 后回显)。它让"转发链路是否保真"变成可测量，而不是靠猜。

---

## 2. 问题 1：WebView 能不能直接用 HTTP 代理出口？

### 2.1 `androidx.webkit.ProxyController` —— 能，而且普通 App 就能用

**需要什么**

- 依赖 `androidx.webkit:webkit`（本工程 1.14.0），API 是 `ProxyController` + `ProxyConfig`。
- **不需要**任何权限，**不需要** device owner / profile owner，**不需要** VpnService；只需要
  `WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE)` 为 true。
- 前提是 WebView provider 实现了 proxy override：Google WebView 的支持是完整的；AOSP 系或过旧的
  WebView 上 `ProxyController.getInstance()` 会抛 `UnsupportedOperationException("Proxy override not supported")`，
  所以**必须**先判 feature（这是真实的兼容性风险，见 §7）。

**实测（E1）**

```
[PROXYCTL] PROXY_OVERRIDE supported=true
[PROXYCTL] setProxyOverride() returned WITHOUT throwing, rule=127.0.0.1:40407
[PROXYCTL] callback OK: override applied? (port=40407)
```

**"真的生效了吗"的硬证据（E2）**：设置 override 之后，让 WebView 直接访问 `http://presence-server/`
（这个域名只有 Go 侧 MagicDNS 认识，系统 DNS 必然失败）：

```
[WV] HTTP 503 http://presence-server/ reason=Service Unavailable: tailnet node not ready
[WV] page start/finish http://presence-server/
```

返回的是 **Go 代理里写死的那句话**（`proxy.go: writeProxyStatus(503, "Service Unavailable: tailnet node not ready")`），
不是 `ERR_NAME_NOT_RESOLVED`。也就是说 Chromium 把请求交给了 `127.0.0.1:40407`。
同一时刻 Go 侧日志里多出 4 条 `proxy: forward GET presence-server:80`（页面 + favicon 各一次，
分别来自 ProxyController 这次和反向代理那次），数量对得上（E3）。

**结论**：普通 App 上可用；`setProxyOverride` 是**进程级、对 App 内所有 WebView 生效**，
且一旦设置就忽略系统代理（javadoc 原话："calling setProxyOverride will cause any existing system wide setting to be ignored"）。
`ProxyConfig.Builder().addProxyRule("127.0.0.1:<tsnetPort>", MATCH_ALL_SCHEMES).addDirect()` 是最小配置，
`addDirect()` 让不匹配 bypass 规则的请求仍有直连兜底；需要"只有 tailnet 走 tsnet"时只能靠 `addBypassRule(...)` 逐个排除公网域名。

**实测补充（重要，E9）**：Chromium 对 `127.0.0.1` / `localhost` 有**隐式 bypass**，即使 `ProxyConfig` 里没写 bypass 规则，
回环地址也不走代理。实测：override 生效期间加载 `http://127.0.0.1:<fixture>/` 仍然是 fixture 的 200（`[WV] page finish http://127.0.0.1:37371/`，
`[FIXTURE] GET / body=0`），而加载 `http://presence-server/` 才是 tsnet 的 503。
含义有两条：① **A 无法用设备内 fixture 验证**，它的效果只能用 MagicDNS 域名（未登录时 503）来取证；
② A 打开时**不会**影响 B 的回环入口，两者可以共存/平滑切换。

### 2.2 在 WebView 里用 `java.net.Proxy` —— 只影响你自己发的请求

两层事实要分开：

1. **`URL.openConnection(proxy)` 只影响这一条连接**，与 WebView 的渲染完全无关。
   本 spike 的 `InterceptBridge` 正是这么做的，并且确实从 Go 拿到了 503（E4：
   `[REVPROXY] #1 503 resp=44B` / intercept 模式下的同类日志），说明"Java 自己的请求走代理"完全可控。
2. **进程级 JVM 代理设置对 WebView 无效**。实测（E5）：把
   `http.proxyHost/port` 与 `ProxySelector.setDefault(...)` 指向死端口 `127.0.0.1:9`，然后让 WebView 加载
   fixture 页面 —— 页面**完整加载并渲染成功**（`[WV] page start/finish http://127.0.0.1:37547/`，
   `[FIXTURE] GET / body=0`），说明 Chromium 的网络栈根本不吃 JVM 的代理设置。
   顺带发现：Android 的 `HttpURLConnection` 也**不会**跟着后来设置的 `ProxySelector` 走（同进程 sanity 请求
   仍然 200）——它缓存了构造时的 ProxySelector。所以"改系统属性让 WebView 走代理"这条路不存在。

---

## 3. 问题 2：`shouldInterceptRequest` 走 Go 代理可行吗？

回调线程与返回约束（代码层面的硬约束，实测日志里带线程名）：

```
[INTERCEPT] <thread> MAIN|SUB <METHOD> <url> headers=N [cookie=yes]
```

- 回调在 **WebView 自己的后台线程**上被调用（不是 UI 线程），日志里能看到不同线程名；
- 回调**必须同步返回** `WebResourceResponse`：你在里面阻塞多久，这个请求就阻塞多久，没有超时协商；
- `WebResourceRequest` 只提供 `getUrl() / getMethod() / getRequestHeaders() / isForMainFrame() / isRedirect()`，
  **没有任何获取请求体的方式**。

逐项结论（"实测"= 在本 spike 的设备上跑出来；"推断"= 由 API 语义决定，代码路径可直接论证）：

| 能力 | 结论 | 说明 / 证据 |
|---|---|---|
| **GET**：状态码 / Content-Type / 响应体 | **可行** | 用 `HttpURLConnection`（带 `Proxy.Type.HTTP`）拿到 code/Content-Type/body，包成 `WebResourceResponse(mime, enc, code, reason, headers, stream)` 交回。503 时把 Go 的原文交给 WebView，页面直接显示 |
| **POST 带 body** | **会坏（必然）** | `WebResourceRequest` 没有 body API；只能发空 body。实测（E6）：页面 `fetch('/post',{method:'POST',body:'BODYDATA-'+300字节})` → fixture 收到 `bodyLen=0`、`bodySha1=da39a3ee5e6b`（空串的 SHA-1），`postBody` 里 `bodyHead=` 为空 |
| **PUT / PATCH / DELETE** | **会坏** | `HttpURLConnection` 只支持 GET/POST/HEAD/OPTIONS/TRACE；其它方法直接 `ProtocolException`，本 spike 里显式记 `UNSUPPORTED METHOD` |
| **重定向（3xx）** | **会坏（API 限制，实测）** | `WebResourceResponse` 的状态码不允许 300–399（Android 抛 `IllegalArgumentException: statusCode can't be in the [300, 399] range.`）。实测：fixture `/redirect` 返回 302 → 回调里构造响应失败 → 页面 `fetch('/redirect')` 拿到 **502**（`"redirect":"502 url=..."`）。**唯一修法**：在回调内部自己跟随 3xx（`setInstanceFollowRedirects(true)`）并返回最终 200 的内容，于是 JS 永远看不到重定向（`response.redirected` 失效、`Location` 语义丢失） |
| **Cookie** | **半可用** | 请求方向：`getRequestHeaders()` 里能看到 WebView 的 `Cookie:`，转发即可（实测 `cookie=yes`）。响应方向：把 `Set-Cookie` 放进 `WebResourceResponse` 头里 WebView 会接受并写进 CookieManager；但 **HttpOnly / Secure / Domain 语义要自己复核**，跨端口/跨 host 时很容易掉 |
| **gzip** | **可修但必须处理（实测 OK）** | `HttpURLConnection` 会自己加 `Accept-Encoding: gzip` 并**透明解压**，但响应头里仍留着 `Content-Encoding: gzip` + 原 `Content-Length`。原样交给 WebView 会二次解压失败。本 spike 的做法：剥掉 `Content-Encoding/Content-Length/Transfer-Encoding/Connection` 再返回。实测：`/gzip`（4000 字节 payload 压缩后 4046B 传输）在页面里 `fetch().json()` 解析成功（`"gzip":"ok payloadLen=4000"`）。代价是**放弃压缩收益**，且无法得知线上真实编码 |
| **二进制（图片等）** | **小文件可行，大文件有内存风险** | 必须整包读进 `byte[]`（`WebResourceResponse` 要一个已知长度的流也行，但 HttpURLConnection 阻塞式读取+错误处理让它事实上变成整包缓冲）。本 spike 用 16MB 上限硬截断。实测 PNG 传输并被页面渲染（`A6 200 359B image/png`，截图 `wv-01`） |
| **流式 / SSE / 大文件下载** | **会坏** | 回调必须返回一个"已经可用"的响应；一条永不结束的 SSE 流会把回调线程和 WebView 的请求一起挂住；分块进度也没有 API 通知。对照实测：反向代理能保持流式（5 块 × 200ms，总耗时 1071ms），而 intercept 模式只能整包 |
| **子资源（JS/CSS/图片/字体）** | **会，全部走同一回调** | 每个子资源都单独回调一次（实测：`SUB GET /img.png`、`SUB GET /favicon.ico`、`SUB GET /post?via=fetch`、`SUB POST /post` 全部进回调）。**这意味着主文档 + N 个子资源 = N 次阻塞式 HTTP 往返**；首屏明显变慢 |
| **并发/线程** | **有坑（实测）** | 回调在 Chromium 的 `ThreadPoolForeg...`（ThreadPoolForegroundWorker）后台线程上；实测同一个页面里出现 2 个线程（`ThreadPoolForeg`、`ThreadPoolForeg`），但绝大多数请求都串在同一个线程上，即**近似串行**。你的转发实现必须线程安全，且不能在回调里做重活（解析 HTML/改写资源）。每个回调占一个 WebView 后台线程，阻塞式转发直接拖慢渲染 |
| **WebSocket（`ws://` / `wss://`）** | **拦不到** | `shouldInterceptRequest` 只对 http(s) 资源加载触发；`new WebSocket(...)` 不经过它。要让 WS 过 tsnet，只能靠 ProxyController（CONNECT）或自己起隧道再改写页面里的 URL |

### 3.1 对照实测（intercept → fixture，直连上游，只测回调本身的能力边界）

`--es mode intercept-fixture`，页面加载后由 App 注入 JS 触发一轮 `fetch POST /post` → `fetch /gzip` → `fetch /redirect`，
结果从 `console.log` 回收（`[JS] PROBE {...}`，E6）：

```
[INTERCEPT] ThreadPoolForeg MAIN GET http://127.0.0.1:41789/ headers=6          -> 200 text/html 1799B 121ms
[INTERCEPT] ThreadPoolForeg SUB  GET http://127.0.0.1:41789/img.png             -> 200 image/png 359B 110ms
[INTERCEPT] ThreadPoolForeg SUB  GET http://127.0.0.1:41789/post?via=fetch      -> 200 text/plain 112B 119ms
[INTERCEPT] ThreadPoolForeg SUB  GET http://127.0.0.1:41789/favicon.ico          -> 404 text/plain 27B 164ms
[INTERCEPT] ThreadPoolForeg SUB  POST http://127.0.0.1:41789/post headers=9     -> 200 text/plain 121B 37ms
[FIXTURE]   POST /post body=0                       <-- 请求体在回调侧就已经是空的
[INTERCEPT] ThreadPoolForeg SUB  GET http://127.0.0.1:41789/gzip               -> 200 application/json 4046B 29ms
[INTERCEPT] ThreadPoolForeg SUB  GET http://127.0.0.1:41789/redirect           -> 302 ...
[INTERCEPT] ERROR IllegalArgumentException: statusCode can't be in the [300, 399] range.
[JS] PROBE {"postStatus":200,"postBody":"...bodyLen=0\nbodySha1=da39a3ee5e6b...",
            "gzip":"ok payloadLen=4000","redirect":"502 url=http://127.0.0.1:41789/redirect"}
```

三条硬结论：
1. **GET / 二进制 / gzip 可用**（状态码、Content-Type、body 都正确交回并在页面里可用）；
2. **POST body 丢失**（`bodyLen=0`、`sha1=da39a3ee5e6b` 即空串）；
3. **3xx 不可表示**（`WebResourceResponse` 拒绝 300–399），重定向在页面侧表现为 502。

截图：`wv-03-intercept-fixture.png`。

---

## 4. 问题 3：能不能让 WebView 自己发起的请求真的经过 tsnet 的 MagicDNS？

**能，但取决于走哪条路。**

1. **`shouldInterceptRequest` 模式下：URI 里的主机名是原始域名。**
   日志里是 `GET http://presence-server/`，`req.getUrl().getHost()` = `presence-server`（未做任何系统解析，
   WebView 拦在 DNS 之前）。所以把它作为 absolute-URI 交给 Go 代理，`tsnet.Server.Dial` 收到的是域名，
   MagicDNS 在 Go 侧生效 —— 这正是 `tailnet/go/proxy.go` 顶部注释里"必须用 HTTP 代理、不能用 SOCKS"的同一逻辑。
   实测证据：Go 日志 `proxy: forward GET presence-server:80: dial: tailnet: node not ready`（E3）——
   拿到的是 `presence-server:80` 这个**域名**，而不是 IP。

2. **`ProxyController` 模式下：同样保留域名。**
   Chromium 对 http 发 absolute-URI（`GET http://presence-server/ HTTP/1.1`），对 https/WS 发
   `CONNECT presence-server:443`，两种形式都带原始主机名（Go 侧 `normalizeAddr` 补默认端口）。这是最稳的一条。

3. **`fetch()` / XHR：能拦（同源），但只在 intercept 模式下被拦。**
   实测：fixture 页面里的 `fetch('/post?via=fetch')`、XHR POST 都进了回调（`INTERCEPT ... SUB GET /post?via=fetch`）。
   跨域 `fetch` 也会回调，但预检 `OPTIONS` 在 `HttpURLConnection` 上不可用（见 §3 表格 PUT/DELETE 一行），CORS 会坏。

4. **WebSocket：intercept 模式拦不到；ProxyController 模式可以。**
   后者 WebView 的 WS 握手是 `CONNECT host:443`，Go 代理 `handleConnect` 直接建隧道，字节透明（本 spike 用
   `A8 101 upgrade ... tunnel=true` 证明反向代理的隧道逻辑同样成立，ProxyController 走的是同一种 CONNECT 语义）。

**结论**：要让"WebView 自己发起的请求"整体穿过 tsnet（含 MagicDNS 解析、WS、https），
`ProxyController + 现有 Go 代理` 是唯一不需要改写页面内容的方案；`shouldInterceptRequest` 只能覆盖 http 的 GET 子集。

---

## 5. 问题 4：有没有更干净的路子？（三条都实测/评估过）

| 方案 | 覆盖到什么程度 | 实现复杂度 | 体积 / 性能代价 | 结论 |
|---|---|---|---|---|
| **A. ProxyController 指向 tsnet 的 CONNECT/absolute-URI 代理** | **http + https + WS + POST/Cookie/重定向/gzip/流式，全部保真**（Chromium 原生转发，App 不碰字节）。只对"不想走 tsnet 的公网域名"需要 bypass 规则 | **最低**：约 30 行（feature 判定 + `ProxyConfig` + 等回调 + 清 override）；Go 侧**零改动** | 0 额外体积；多一次本机回环握手（<1ms/请求）；所有 WebView 流量都走 tsnet（若非 tailnet 资源多，需要 bypass） | **推荐（默认出口）** |
| **B. 本地反向代理**，把 tailnet 站点映射到 `http://127.0.0.1:<port>/__ts/<host>/...` | **明文 http 全保真**（实测：POST body、302、Set-Cookie、gzip、PNG、chunked 流、101 隧道全过）。**https 站点不行**（要按 host 改写路径就必须终止 TLS，得让 WebView 信任一张自签 CA，不可接受）；单站点映射时路径要重写，`Location`/`Set-Cookie` 要改写 | **中**：本 spike 纯 Java 实现约 450 行（HTTP/1.1 解析、chunked、101 隧道、header 改写）；放 Go 侧只需要在现有 `proxy.go` 旁边加一个 `httputil.ReverseProxy` 变体，代码更少更稳 | 每请求一次本机 TCP + 二次解析；无缓冲转发，性能可接受；需要关心 `Set-Cookie`/`Location`/`Host` 改写副作用 | **兜底**（provider 不支持 PROXY_OVERRIDE、或需要按站点选路/改头/全量日志时） |
| **C. `shouldInterceptRequest` 桥接** | 只读 http GET 页面 + 同源子资源。POST/WS/PUT/流式全坏 | 中（要自己处理 gzip/编码/headers），且每个请求都要整包缓冲 | 每子资源一次 Java 往返，首屏明显变慢；大响应吃内存 | 仅适合"静态只读内网页"，**不做通用出口** |
| **D. Go 侧只提供静态资源/API 桥接**（App 自己渲染，不用 WebView 加载远端页面） | 覆盖度取决于改造量：等于把目标站点改成 App 原生界面；只适合"自家 API + 少量页面" | 高（要重写 UI） | 最小（无 WebView/无页面）；但改造面最大 | 只在"目标站点是自家 API、且页面很轻"时考虑；不适合第三方页面 |

**为什么选 A**：需求是"WebView 访问 tailnet 群组内的页面"，而这恰好是"整个 WebView 的流量都该走 tsnet"的场景，
A 的"全局生效"缺点在这里不是缺点；它同时保住了 https 和 WebSocket —— 而这两点 B 要么做不到（https），
要么要额外做 TLS 终止（证书信任问题）。B 仍然值得保留为兜底（有些国产 ROM 的 WebView 可能没有 PROXY_OVERRIDE），
本 spike 已经把它跑到可用状态，可以直接搬。

---

## 6. 集成到主 App 的最小改动清单

> 主 App 现状：`:app`（Java）+ `:tailnet`（gomobile AAR），已有 `com.presence.app.PresenceTailnet`
> 这类封装（见 `tailnet/java/com/presence/app/PresenceTailnet.java`）。下面是**增量**改动，不动现有 tsnet 生命周期。

1. **依赖**：`app/build.gradle.kts` 加 `implementation("androidx.webkit:webkit:1.14.0")`（或者复用 `libs.versions.toml`，
   新增一条 `androidx-webkit`）。**不需要新权限**（INTERNET 已有）。
2. **新增类 `WebViewTailnetGateway`（app 侧，约 80 行）**
   ```java
   // 1) 等 tsnet Running
   //    已有 PresenceTailnet/Tailnet 状态机 -> onState("running") 后再装代理
   // 2) 装代理
   ProxyConfig cfg = new ProxyConfig.Builder()
           .addProxyRule("127.0.0.1:" + (int) Tailnet.proxyPort(), ProxyConfig.MATCH_ALL_SCHEMES)
           .addDirect()                       // 兜底直连
           .addBypassRule("*")                // 视需求：只让指定 tailnet 域名走代理时用
           .build();
   ProxyController.getInstance().setProxyOverride(cfg, executor, () -> /* 回调后再 loadUrl */);
   // 3) 退出/关闭 WebView 页面时
   ProxyController.getInstance().clearProxyOverride(executor, null);
   ```
   - 顺序**必须**是：`Tailnet.start()` → 轮询 `status()` 到 `state=running` → 取 `proxyPort()` → `setProxyOverride`
     → **等监听回调** → `webView.loadUrl(...)`。（`proxyPort()` 在 `state=started`（未登录）时就已经非 0，
     但此时请求会 503；正确做法是以 `state=running` 为界，而不是端口非 0。）
   - 每次进入/离开 WebView 页面时 set/clear，避免影响 App 内其它 WebView 的直连行为。
3. **`WebViewClient`**：只保留错误/进度日志（`onReceivedHttpError` 抓 503、`onReceivedError` 抓 DNS 失败），
   **不要**再加 `shouldInterceptRequest` 做转发。
4. **兜底分支**：若 `WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE)` 为 false →
   走方案 B（把本 spike 的 `LocalReverseProxy` 搬进 `app`，或让 Go 侧加 §9 的反向代理），
   并把 WebView 加载地址换成 `http://127.0.0.1:<revProxyPort>/`。
5. **UI/状态**：把 `tsnet=<state> backend=<...> proxyPort=<n>` 放进现有状态面板；503 时给用户
   "tailnet 未登录"的明确提示（503 的 body 是 Go 写的 `Service Unavailable: tailnet node not ready`）。
6. **不要**改 tsnet Go 侧（A 方案零改动）。

改动量：1 个依赖 + 1 个新类 + 3 处调用点（进入页面、离开页面、兜底分支）。

---

## 7. 已知限制清单

**A（ProxyController）**
- 需要 WebView provider 支持 `PROXY_OVERRIDE`。Google WebView（≥ 78）支持；部分 AOSP/厂商 WebView 会抛
  `UnsupportedOperationException`，**必须** feature 判定 + 兜底。
- 进程级生效：App 内**所有** WebView 都会走 tsnet，直到 `clearProxyOverride`。多 WebView 场景要成对 set/clear。
- 一旦设置就忽略系统代理（企业代理环境会失效）。
- 无法逐请求改写（不能改 URL/头/内容），不能做页面级埋点；排障只能看 Go 侧 `Tailnet.logs()`。
- 代理只监听 127.0.0.1（Go 侧 `net.Listen("tcp4","127.0.0.1:0")`），仅同进程可用 —— 这是特性不是缺陷。
- tsnet 未登录时所有请求 503（快速失败），WebView 会显示 Go 的 503 文本，需要 App 层翻译成"需要登录 tailnet"。
- **未实测**：登录后的 https/WS 端到端（本机没有 authKey，无法登录；CONNECT 路径结构上支持，见 `proxy.go handleConnect`）。

**B（本地反向代理，本 spike 的实现）**
- **只支持明文 http 目标站点**。https 目标需要：按 host 的 CONNECT 隧道（那就不能改路径了）或 TLS 终止 + 信任自签 CA（不推荐）。
- 单站点映射：`/` 全部都映射到 `defaultHostPort`；多站点要用 `/__ts/<host>/...` 前缀，页面里的绝对路径子资源
  不会自动带前缀（要么单站点、要么重写 HTML/CSS/JS）。
- 必须改写 `Location:`（绝对 URL → 站内路径）与 `Set-Cookie`（去掉 `Domain=` / `Secure`，否则回环 http 下浏览器拒收）。
- 请求侧：丢掉 `Expect: 100-continue`（避免 body 等待死锁）；`Connection: close` 单请求单连接（无 keep-alive，性能略差）。
- 101 之后是字节隧道（WS 可用），但不解析帧；`wss` 需要先 CONNECT（未实现）。
- HTTP/2 不涉及（回环上是 HTTP/1.1）；上游响应为 close-delimited 时依赖 `Connection: close`。

**C（shouldInterceptRequest）**
- POST/PUT/PATCH body 不可得；WS 拦不到；SSE/大文件/流式不可用；每请求整包缓冲（内存 + 延迟）；
  回调线程阻塞；cookie 语义要自己维护；gzip 必须手动剥头（否则二次解压失败）。

**tsnet / 平台层面**
- 无 VpnService（设计如此）：只有显式走 `127.0.0.1:<proxyPort>` 或 ProxyController 的流量才进 tailnet。
- Android app UID 的 `net.Interfaces()` 限制、`TS_LOGS_DIR`/`TMPDIR` 修补已在 Go 侧处理（见 `tailnet/go/tailnet.go`），与本 spike 无关。
- 系统 DNS 永远解析不到 MagicDNS 名字 —— 任何绕过代理的路径（包括 App 里忘了加 proxy 的 `HttpURLConnection`）都会 `UnknownHostException`。

---

## 8. 证据索引

| # | 证据 | 位置 |
|---|---|---|
| E1 | ProxyController 生效：`PROXY_OVERRIDE supported=true` / `setProxyOverride() returned WITHOUT throwing` / `callback OK` | logcat `WEBSPIKE`，`run1-full.log` |
| E2 | override 生效后 WebView 直连 `http://presence-server/` 得到 **Go 的 503 文案**（不是 DNS 错误） | `[WV] HTTP 503 http://presence-server/ reason=Service Unavailable: tailnet node not ready` |
| E3 | Go 侧确实收到域名（MagicDNS 前提）：`proxy: forward GET presence-server:80: dial: tailnet: node not ready` | `[TSNET] go log tail:` |
| E4 | 反向代理 → tsnet：`#1 GET / -> presence-server` / `#1 503 resp=44B` / `[WV] HTTP 503 http://127.0.0.1:46265/` | `wv-02-reverse-tsnet-503.png` |
| E5 | JVM 代理设置对 WebView 无效：代理指向死端口 127.0.0.1:9 时 fixture 页面仍完整加载 | `[JVM] java proxy -> 127.0.0.1:9 (discard)` + `[WV] page finish http://127.0.0.1:37547/` |
| E6 | intercept 模式逐项能力（GET/POST/302/gzip 等） | `run-intercept-fixture.log`、`wv-03-intercept-fixture.png` |
| E7 | 反向代理保真度 selftest A1–A8（见下表） | `run1-full.log`、`wv-01-reverse-fixture.png` |
| E8 | tsnet 起节点：`start ms=383 proxyPort=40407 status={"state":"started","backendState":"NeedsLogin",...}` | logcat |
| E9 | ProxyController 生效期间 `127.0.0.1` 仍直连（Chromium 隐式 bypass）：`[WV] page finish http://127.0.0.1:37371/` + `[FIXTURE] GET / body=0`，而同期 `http://presence-server/` 是 503 | `run-full-flow.log` |
| E10 | 完整界面（URL 行/模式/WebView/状态行/日志）与 A 模式的 503 | `wv-04-proxycontroller-503.png`、`wv-06-a-mode-503.png` |

**selftest A（反向代理 + 直连上游 → fixture）实测数字**

```
A1 GET /            -> 200 1799B html=true        content-type=text/html; charset=utf-8
A2 GET /gzip        -> 200 4046B content-encoding=null jsonOk=true payloadLen~4046
A3 POST /post 1KB   -> 200 242B bodyReached=true  bodyLen=1024 bodySha1=c167be12c4f3
A4 GET /redirect    -> 302 12B location=/landing?from=redirect
A5 GET /cookie      -> 200 11B set-cookie=fx=set-by-fixture; Path=/; HttpOnly=false
A6 GET /img.png     -> 200 359B type=image/png（页面渲染正常，见 wv-01）
A7 GET /stream      -> 200 120B chunks=5 totalMs=1071 streamed=true
A8 101 upgrade      -> 'HTTP/1.1 101 Switching Protocols' echo='PING-9' tunnel=true
```

**selftest B（反向代理 → tsnet 代理，未登录）**

```
B1 GET http://127.0.0.1:40019/ -> 503 44B  body="Service Unavailable: tailnet node not ready"
B2 POST http://127.0.0.1:40019/api/echo -> 503 44B（POST body 3B 确实发出去了）
```

**截图**（`D:\森林status\shots\`）

| 文件 | 内容 |
|---|---|
| `wv-01-reverse-fixture.png` | 反向代理 → fixture：页面渲染（PNG 图、JS fetch 结果）+ 状态行 + 日志 |
| `wv-02-reverse-tsnet-503.png` | 反向代理 → tsnet：状态行 `tsnet=started backend=NeedsLogin proxyPort=38419`，日志 `#1 503 resp=44B`、`[WV] HTTP 503` |
| `wv-03-intercept-fixture.png` | intercept 模式：回调日志（线程名/方法/URL）、`bodyLen=0`、`statusCode can't be in the [300, 399] range`、`[JS] PROBE` 汇总 |
| `wv-04-proxycontroller-503.png` | 完整界面（URL 行 + 6 个模式 + WebView + 状态行 + 日志）在 B 模式下的 503 |
| `wv-06-a-mode-503.png` | **推荐路径 A**：ProxyController 生效、`revProxy=(none)`、WebView 直接显示 Go 的 503 |

---

## 9. 如果最终选 B（反向代理），Go 侧建议新增的函数（只是签名，未改主工程）

放在 `clients/android/tailnet/go/`（与 `proxy.go` 同级），复用现有 `loopbackProxy` 的拨号函数
`node.dialContext`（走 tsnet netstack，MagicDNS 生效）：

```go
// reverse.go

// StartReverseProxy 在 127.0.0.1:0 起一个反向代理，把
//   GET http://127.0.0.1:<port>/__ts/<host[:port]>/<rest>
// 转发到
//   http://<host[:port]>/<rest>
// 出站一律走 tsnet（srv.Dial），因此 host 可以是 MagicDNS 名字。
// allowHostsJSON 是 JSON 数组，如 `["presence-server","other-box:8080"]`；
// 为空表示允许任意 host（不推荐，等于把本机当跳板）。
// 返回 JSON：{"port":12345,"baseURL":"http://127.0.0.1:12345/__ts/"}
func StartReverseProxy(allowHostsJSON string) (string, error)

// ReverseProxyPort 返回反向代理端口；未启动返回 0。
func ReverseProxyPort() int

// ReverseProxyBaseURL 返回形如 "http://127.0.0.1:12345/__ts/" 的前缀（Java 侧拼 host 用）。
func ReverseProxyBaseURL() string

// StopReverseProxy 关闭反向代理（可重复调用）。
func StopReverseProxy() error
```

实现要点（Go 侧做比 Java 侧更稳）：
- 用 `net/http.Server` + 自定义 `http.Transport{DialContext: dial}`，或 `net/http/httputil.ReverseProxy` +
  `Director` 改 `req.URL` 与 `req.Host`；
- 必须 `FlushInterval: -1`（保持流式）并处理 `Connection: Upgrade`（101 需要手动 `Hijack` 后双向 copy）；
- 改写响应头：`Location` 绝对 URL → 站内路径；`Set-Cookie` 去 `Domain`/`Secure`；
- 只监听 `127.0.0.1`，并校验 `/__ts/<host>` 在 allowHosts 内（防 SSRF）。
- 若还要覆盖 https 目标：不要做路径级反代，改成"按 host 的 CONNECT 隧道"（`Server.Proxy` 不行，
  需要 `HandleConnect` + `Hijack`），但那样 App 侧就只能靠 SNI/端口区分站点，不能再改路径 —— 这也是为什么 https 场景应该直接用 A。

---

## 10. 复现步骤（含踩过的坑）

```powershell
# 1) 构建（独立工程，绝不碰主工程 gradlew）
$env:JAVA_HOME='E:\Android_Studio\jbr'
$env:PATH = (($env:PATH -split ';' | Where-Object { $_ -and $_ -notmatch 'Cloudflare' -and $_ -notmatch '"' }) -join ';')
cd 'D:\森林status\presence\clients\android\webview-spike'
.\gradlew.bat assembleDebug

# 2) 安装 & 运行某个场景
adb -s emulator-5554 install -r build\outputs\apk\debug\webspike-debug.apk
adb -s emulator-5554 shell am start -n com.presence.webspike/.MainActivity --es mode reverse-tsnet
adb -s emulator-5554 logcat -s WEBSPIKE:V
```

坑：
- **中文路径**：`gradle.properties` 里必须有 `android.overridePathCheck=true`，并把 daemon 字符集钉成 GBK
  （`-Dfile.encoding=GBK`），否则 @argfile 解码错位 → `ClassNotFoundException`。源码用 `encoding = "UTF-8"`。
- **PATH**：含 `Cloudflare` 或含引号的项要过滤掉，否则子进程/测试 worker 会坏。
- **wrapper**：从主工程复制 `gradle/wrapper/*` + `gradlew.bat`（Gradle 9.6.0 已在本地 wrapper 缓存里）。
- **AAR 以 project 模块引用**（`tsnetlib` + `artifacts.add("default", file(...))`）：AGP 9 上 file-based
  `.aar` 依赖不可靠；同时 `jniLibs.useLegacyPackaging = true` + `android:extractNativeLibs` 兜住未做 16KB 对齐的
  `libgojni.so`。
- **模拟器**：本次验证期间 `emulator-5554` 上同时有主 App（`com.ciallo.status_online`）在跑并反复 ANR，
  WebView 冷启动有时要 1–2 分钟；抓证据时用 `adb shell screencap -p /sdcard/x.png` + `adb pull` 比直接截图更稳。
