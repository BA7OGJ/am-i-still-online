//go:build !android

// deskcheck 是桌面自测程序：验证「tsnet 装配 + 回环 HTTP 代理转发」这条链路。
//
// 它不需要 tailnet 也能验证代理本身（-direct），有 authKey 时可以顺带验证真连。
//
// 用法：
//
//	go run ./cmd/deskcheck -direct
//	go run ./cmd/deskcheck -direct -url https://goproxy.cn/,-http://example.com/
//	TS_AUTHKEY=tskey-auth-xxx go run ./cmd/deskcheck -hostname spike-desktop
package main

import (
	"context"
	"crypto/tls"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"

	"presence.local/tailnet"
)

type check struct {
	name string
	url  string
	mode string // "https"(CONNECT) 或 "http"(absolute-URI)
}

func main() {
	var (
		dir     = flag.String("dir", "", "tsnet state dir (default: temp dir)")
		authKey = flag.String("authkey", os.Getenv("TS_AUTHKEY"), "tailnet auth key (default: $TS_AUTHKEY)")
		host    = flag.String("hostname", "presence-spike-desktop", "node hostname")
		direct  = flag.Bool("direct", false, "proxy outbound via host net.Dial (no tailnet needed); only for proxy plumbing test")
		targets = flag.String("url", "https://goproxy.cn/,http://example.com/", "comma separated URLs to fetch through the proxy")
		waitUp  = flag.Duration("wait-up", 20*time.Second, "how long to wait for the node to reach Running before testing")
	)
	flag.Parse()

	tmp := *dir
	if tmp == "" {
		d, err := os.MkdirTemp("", "tsnet-spike-*")
		if err != nil {
			fail("mkdtemp: %v", err)
		}
		tmp = d
	}
	abs, _ := filepath.Abs(tmp)

	tailnet.AllowDirectDial(*direct)

	start := time.Now()
	st, err := tailnet.Start(abs, *authKey, *host)
	fmt.Printf("[start] took=%s err=%v\n", time.Since(start).Round(time.Millisecond), err)
	fmt.Printf("[start] status=%s\n", st)
	if err != nil {
		fmt.Printf("[start] tsnet 装配失败，代理无法验证。日志:\n%s\n", tailnet.Logs())
		os.Exit(1)
	}
	defer func() { _ = tailnet.Stop() }()

	port := tailnet.ProxyPort()
	if port == 0 {
		fmt.Printf("[proxy] 端口为 0，代理没起来。日志:\n%s\n", tailnet.Logs())
		os.Exit(1)
	}
	fmt.Printf("[proxy] 127.0.0.1:%d (authURL=%s)\n", port, extractAuthURL(st))

	// 等到 Running 或超时；-direct 模式不等（本来就没 tailnet）。
	if *direct {
		fmt.Printf("[wait] -direct 模式跳过 Up 等待\n")
	} else {
		deadline := time.Now().Add(*waitUp)
		for time.Now().Before(deadline) {
			cur := tailnet.Status()
			if strings.Contains(cur, `"state":"running"`) {
				break
			}
			time.Sleep(500 * time.Millisecond)
		}
		fmt.Printf("[wait] status=%s\n", tailnet.Status())
	}

	proxyURL, _ := url.Parse(fmt.Sprintf("http://127.0.0.1:%d", port))
	client := &http.Client{
		Timeout: 25 * time.Second,
		Transport: &http.Transport{
			// 关键：Proxy.Type.HTTP 等价物 —— 让 Go 自己也走 HTTP 代理，
			// 这样 https 会发 CONNECT、http 会发 absolute-URI，两种路径都被覆盖。
			Proxy: http.ProxyURL(proxyURL),
		},
	}

	var failed int
	for _, c := range buildChecks(*targets) {
		code, n, err := fetch(client, c.url)
		mark := "OK  "
		if err != nil || code >= 400 {
			mark = "FAIL"
			failed++
		}
		fmt.Printf("[fetch] %s %-5s %-40s code=%d bytes=%d err=%v\n", mark, c.mode, c.url, code, n, err)
	}

	// 再显式验证一次裸 CONNECT（Java 的 HttpsURLConnection 就是这么干的）。
	if code, n, err := rawConnect(port, "goproxy.cn:443"); err != nil {
		fmt.Printf("[raw-CONNECT] FAIL err=%v\n", err)
		failed++
	} else {
		fmt.Printf("[raw-CONNECT] OK   code=%d bytes=%d\n", code, n)
	}

	fmt.Printf("---- tailnet log tail ----\n%s\n", tail(tailnet.Logs(), 25))
	if failed > 0 {
		fmt.Printf("RESULT: %d check(s) failed\n", failed)
		os.Exit(1)
	}
	fmt.Printf("RESULT: all checks passed\n")
}

func buildChecks(spec string) []check {
	var out []check
	for _, u := range strings.Split(spec, ",") {
		u = strings.TrimSpace(u)
		if u == "" {
			continue
		}
		mode := "http"
		if strings.HasPrefix(u, "https://") {
			mode = "https"
		}
		out = append(out, check{url: u, mode: mode})
	}
	return out
}

// fetch 发一个真实 HTTP 请求，返回状态码与字节数。
func fetch(c *http.Client, u string) (int, int64, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, u, nil)
	if err != nil {
		return 0, 0, err
	}
	req.Header.Set("User-Agent", "presence-tailnet-spike/1")
	resp, err := c.Do(req)
	if err != nil {
		return 0, 0, err
	}
	defer resp.Body.Close()
	n, _ := io.Copy(io.Discard, io.LimitReader(resp.Body, 1<<20))
	return resp.StatusCode, n, nil
}

// rawConnect 手写 CONNECT 握手后再发一个 TLS ClientHello 之外的探测：
// 这里只验证代理肯回 200 并能把字节搬回来（用 goproxy.cn:443 的 TLS 握手首包）。
func rawConnect(port int, target string) (int, int64, error) {
	d := net.Dialer{Timeout: 10 * time.Second}
	c, err := d.Dial("tcp", fmt.Sprintf("127.0.0.1:%d", port))
	if err != nil {
		return 0, 0, err
	}
	defer c.Close()
	_ = c.SetDeadline(time.Now().Add(20 * time.Second))
	if _, err := fmt.Fprintf(c, "CONNECT %s HTTP/1.1\r\nHost: %s\r\nProxy-Connection: keep-alive\r\n\r\n", target, target); err != nil {
		return 0, 0, err
	}
	buf := make([]byte, 256)
	n, err := c.Read(buf)
	if err != nil {
		return 0, 0, err
	}
	line := strings.SplitN(string(buf[:n]), "\r\n", 2)[0]
	var code int
	fmt.Sscanf(line, "HTTP/1.1 %d", &code)
	if code != 200 {
		return code, 0, fmt.Errorf("proxy refused: %q", line)
	}
	// 隧道已建立：直接做一次真 TLS 握手，确认字节确实双向流通。
	host, _, _ := net.SplitHostPort(target)
	tc := tls.Client(c, &tls.Config{ServerName: host})
	if err := tc.Handshake(); err != nil {
		return code, 0, fmt.Errorf("tls handshake over tunnel: %w", err)
	}
	st := tc.ConnectionState()
	return code, int64(st.Version), nil
}

func tail(s string, lines int) string {
	all := strings.Split(strings.TrimRight(s, "\n"), "\n")
	if len(all) > lines {
		all = all[len(all)-lines:]
	}
	return strings.Join(all, "\n")
}

func extractAuthURL(statusJSON string) string {
	const k = `"authURL":"`
	i := strings.Index(statusJSON, k)
	if i < 0 {
		return ""
	}
	rest := statusJSON[i+len(k):]
	j := strings.IndexByte(rest, '"')
	if j < 0 {
		return ""
	}
	return rest[:j]
}

func fail(format string, a ...any) {
	fmt.Fprintf(os.Stderr, format+"\n", a...)
	os.Exit(1)
}
