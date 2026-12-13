//go:build android && ts_no_androidbin

package tailnet

// 负面对照（negative control）：故意**不**引入 tailscale.com/feature/androidbin，
// 用来复现 Android app UID 下 netlink 被禁导致的启动失败。
//
// 只在显式指定 build tag 时才会编进来：
//
//	gomobile bind -tags ts_no_androidbin ...
//
// 正常构建永远走 android.go（带 androidbin）。保留这个文件是为了让
// "为什么必须引入 androidbin" 这个结论可被任何人用一条命令复现，
// 而不是靠一段文字断言。

func directPreferred() bool { return false }
