//go:build android && !ts_no_androidbin

package tailnet

// Android 上解决 netlink 限制的补丁路径。
//
// 背景：app UID 被禁止 NETLINK_ROUTE 与 /proc/net，Go 的 net.Interfaces()
// 返回 netlinkrib: permission denied。tailscale 的 netmon.New() 会因此失败，
// tsnet.Server.Start() 直接返回错误。
//
// 我们选的是 tailscale 官方的 androidbin 特性包（Path A）：
//
//	tailscale.com/feature/androidbin
//
// 它做三件事（源码见 $GOMODCACHE/tailscale.com@v1.106.5/feature/androidbin）：
//   1. ./register.go  init() 里把 fallbackInterfaces 挂到
//      netmon.HookInterfacesFallback；
//   2. ./androidbin.go  合成一个名为 "android" 的网卡，地址来自
//      "拨一个 UDP socket 让内核选源地址"（不发包），从而绕过接口枚举；
//   3. 顺带 blank import tailscale.com/feature/androiddns，
//      修掉 Android 没有 /etc/resolv.conf 的问题。
//
// 为什么它能用于"非裸二进制"场景（这是关键判断）：
//   - 它是纯 Go 的 library 包，build tag 是 `linux || android`
//     （androidbin.go 只写 `linux`，但 Go 里 GOOS=android 同时满足 linux 约束），
//     不需要任何 Android SDK / Java 侧协作，`import _ "..."` 即可生效；
//   - 它的钩子只在 `altNetInterfaces == nil && net.Interfaces() 失败` 时触发，
//     属于"最后兜底"，与 Java 侧注册的 getter 不冲突、也不会互相覆盖。
//
// 备选 Path B（本 spike 未采用，但保留为退路）：由 Java 侧通过反射/额外 JNI
// 调用 netmon.RegisterInterfaceGetter 喂真实网卡列表。官方 App 就是这么干的
// （libtailscale + ConnectivityManager 回调，还会调
// netmon.UpdateLastKnownDefaultRouteInterface 喂默认路由）。
// 那条路需要多写一层 Go<->Java 回调，gomobile 表达起来很别扭；
// androidbin 的合成网卡对"只想出站访问一个 tailnet 内 HTTP 服务"已经足够。

import (
	_ "tailscale.com/feature/androidbin"
)

// directPreferred 在 Android 上永远是 false：
// 设备上所有出站流量都必须走 netstack，否则 MagicDNS 名字解析不了。
func directPreferred() bool { return false }
