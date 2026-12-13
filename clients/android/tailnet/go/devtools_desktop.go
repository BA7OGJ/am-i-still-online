//go:build !android

package tailnet

import "sync/atomic"

// 这个文件只在桌面（GOOS=windows/linux/darwin）参与编译。
// gomobile bind 用 GOOS=android 构建，所以下面这个导出符号不会进 AAR，
// 也不会污染 Java 侧的窄 API —— 这正是我们需要的"仅桌面自测钩子"。

var directPref atomic.Bool

// AllowDirectDial 是 **桌面自测专用** 开关。
//
// 打开后回环代理的出站连接会优先用宿主机的 net.Dial 直连（失败再回落到 tsnet），
// 目的是在没有 tailnet / 没有 authKey 的情况下，单独验证代理本身的
// CONNECT 与 absolute-URI 转发逻辑是否写对了。
//
// 生产路径（Android）不存在这个函数：android.go 里 directPreferred() 恒为 false。
func AllowDirectDial(v bool) { directPref.Store(v) }

func directPreferred() bool { return directPref.Load() }
