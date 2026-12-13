// Package tailnet 把一个用户态 Tailscale 节点（tailscale.com/tsnet）嵌进
// Android 应用进程，并对外暴露一个回环 HTTP 代理，供 Java 侧
// HttpURLConnection 以 Proxy.Type.HTTP 复用。
//
// 设计约束（来自 spike 前的既定事实）：
//   - 不用 VpnService：用户可能同时在跑别的 VPN，VpnService 会互斥。
//   - tsnet 在进程内跑 gVisor netstack，无 root、无 tailscaled。
//   - Android app UID 被禁 NETLINK_ROUTE 与 /proc/net，Go 的 net.Interfaces()
//     必然失败 → netmon.New() 失败 → srv.Start() 失败。补丁见 android.go。
//   - 域名解析必须发生在 Go 侧（MagicDNS），所以只能走 HTTP 代理，
//     不能走 SOCKS（理由详见 proxy.go 顶部注释）。
//
// gomobile 只能导出简单类型，所以对外 API 刻意收窄为 string / int / error，
// 结构化信息一律用 JSON 字符串传递。
package tailnet

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"tailscale.com/tsnet"
)

// upTimeout 是后台等待节点真正 "Running" 的上限。到点没连上也不算 Start 失败，
// 状态里会体现出来（例如还没登录），Java 侧可以轮询 Status()。
const upTimeout = 5 * time.Minute

// status 是 Status() 返回的 JSON 结构。
type status struct {
	// State 是本包自己的状态机：stopped / starting / started / running / error。
	State string `json:"state"`
	// BackendState 来自 tsnet localapi（NeedsLogin / Starting / Running / Stopped ...）。
	BackendState string `json:"backendState,omitempty"`
	// SelfIPs 是本节点在 tailnet 里的 100.x 地址。
	SelfIPs []string `json:"selfIPs,omitempty"`
	// MagicDNSName 是本节点的 fqdn。
	MagicDNSName string `json:"magicDNSName,omitempty"`
	// ProxyPort 是回环代理端口；0 表示代理没起来。
	ProxyPort int `json:"proxyPort"`
	// ProxyURL 方便 Java 直接塞进 Proxy 构造器。
	ProxyURL  string `json:"proxyURL,omitempty"`
	Hostname  string `json:"hostname,omitempty"`
	Dir       string `json:"dir,omitempty"`
	Ephemeral bool   `json:"ephemeral"`
	// AuthURL 是交互式登录时要用户打开的地址（没给 authKey 时才会出现）。
	AuthURL string `json:"authURL,omitempty"`
	// LastError 是最近一次失败原因。
	LastError string `json:"lastError,omitempty"`
}

var (
	errNotRunning = errors.New("tailnet: node not running")
	// errNotReady 表示节点已创建但还没到 Running（没登录 / 还在连 control）。
	// 代理会把它翻成 HTTP 503，让 Java 侧快速失败并重试，而不是挂在 TCP 上。
	errNotReady = errors.New("tailnet: node not ready (needs login or still starting)")
)

// dialTimeout 限制单次出站拨号。tsnet 的 Dial 在节点未 Running 时会一直等
// （内部 awaitRunning），不设上限的话 Java 的 HttpURLConnection 会干等到自己的超时。
const dialTimeout = 15 * time.Second

// node 持有全局唯一实例。gomobile 导出的都是包级函数，所以用单例。
type node struct {
	mu    sync.Mutex
	srv   *tsnet.Server
	px    *loopbackProxy
	dir   string
	host  string
	state string
	errS  string
	// 后台 Up() 协程
	upCancel context.CancelFunc
	upDone   chan struct{}
	logs     *logRing
	authURL  atomic.Value // string
}

var n = &node{
	state: "stopped",
	logs:  newLogRing(400),
}

// Start 起一个 tsnet 节点 + 回环 HTTP 代理，立即返回当前状态 JSON。
//
// dir:      节点状态目录（Android 上传 Context.getFilesDir()）。
// authKey:  tailnet 预授权 key；空串表示走交互式登录（Status().AuthURL 里给出链接）。
// hostname: 节点在 tailnet 里显示的名字；空串则用 tsnet 默认值。
//
// Start 不会阻塞等登录完成——登录在后台进行，用 Status() 轮询。
func Start(dir, authKey, hostname string) (string, error) {
	if err := n.start(dir, authKey, hostname); err != nil {
		// 失败也返回一份状态 JSON，方便 Java 侧统一处理。
		return n.statusJSON(), err
	}
	return n.statusJSON(), nil
}

// Stop 关代理并关节点。可重复调用。
func Stop() error {
	return n.stop()
}

// Status 返回状态 JSON。可能去问 localapi，正常情况下毫秒级。
func Status() string { return n.statusJSON() }

// ProxyPort 返回回环代理端口；未启动返回 0。
func ProxyPort() int {
	n.mu.Lock()
	defer n.mu.Unlock()
	if n.px == nil {
		return 0
	}
	return n.px.port()
}

// Logs 返回最近若干行 tsnet/代理日志（换行分隔），用于现场排障。
func Logs() string { return n.logs.String() }

// ---------------------------------------------------------------------------
// 内部实现
// ---------------------------------------------------------------------------

func (n *node) start(dir, authKey, hostname string) error {
	n.mu.Lock()
	if n.srv != nil {
		n.mu.Unlock()
		return errors.New("tailnet: already started")
	}
	if strings.TrimSpace(dir) == "" {
		n.mu.Unlock()
		return errors.New("tailnet: empty dir")
	}
	n.dir = dir
	n.host = hostname
	n.state = "starting"
	n.errS = ""
	n.authURL.Store("")
	logf := n.logf
	n.mu.Unlock()

	// —— Android 运行期必修补丁 1：TS_LOGS_DIR / TMPDIR ——
	//
	// 真机实测（API 37，app UID）上，tsnet.Server.Start() 会直接 panic：
	//
	//   panic: no safe place found to store log state
	//     tailscale.com/logpolicy.LogsDir
	//     tailscale.com/ipn/ipnlocal.NewLocalBackend
	//     tailscale.com/tsnet.(*Server).start
	//
	// 原因：logpolicy.LogsDir 依次尝试 $TS_LOGS_DIR、系统 state 目录、
	// os.UserCacheDir()（Android 上 $HOME 未设置 → 必然报错）、
	// os.Getwd()（Android 上恒为 "/" → 被跳过）、
	// 最后 os.MkdirTemp("")（$TMPDIR 未设置 → 失败）→ panic。
	//
	// 这是 tsnet 本身不处理的 Android 细节，必须在调用方把目录和环境变量喂好。
	if err := os.MkdirAll(dir, 0o700); err != nil {
		n.failStart(fmt.Sprintf("mkdir state dir: %v", err))
		return fmt.Errorf("tailnet: mkdir %q: %w", dir, err)
	}
	logsDir := filepath.Join(dir, "logs")
	if err := os.MkdirAll(logsDir, 0o700); err != nil {
		n.failStart(fmt.Sprintf("mkdir logs dir: %v", err))
		return fmt.Errorf("tailnet: mkdir %q: %w", logsDir, err)
	}
	os.Setenv("TS_LOGS_DIR", logsDir)
	if os.Getenv("TMPDIR") == "" {
		tmpDir := filepath.Join(dir, "tmp")
		if err := os.MkdirAll(tmpDir, 0o700); err == nil {
			os.Setenv("TMPDIR", tmpDir)
		}
	}
	logf("tailnet: state dir=%s logs dir=%s", dir, logsDir)

	srv := &tsnet.Server{
		Dir:      dir,
		Hostname: hostname,
		AuthKey:  strings.TrimSpace(authKey),
		Logf:     logf,
		UserLogf: logf,
	}

	// srv.Start() 是同步的：它建 netstack / magicsock / control 客户端，
	// 但不等待登录完成。Android 上这一步的快慢直接受 netmon 能否初始化影响。
	if err := srv.Start(); err != nil {
		n.failStart(fmt.Sprintf("tsnet start: %v", err))
		return fmt.Errorf("tailnet: tsnet start: %w", err)
	}

	px, err := newLoopbackProxy(n.dialContext, logf)
	if err != nil {
		_ = srv.Close()
		n.failStart(fmt.Sprintf("proxy listen: %v", err))
		return fmt.Errorf("tailnet: %w", err)
	}

	n.mu.Lock()
	n.srv = srv
	n.px = px
	n.state = "started"
	ctx, cancel := context.WithCancel(context.Background())
	n.upCancel = cancel
	n.upDone = make(chan struct{})
	done := n.upDone
	n.mu.Unlock()

	logf("tailnet: proxy listening on %s", px.addr())

	go func() {
		defer close(done)
		upCtx, upCancel := context.WithTimeout(ctx, upTimeout)
		defer upCancel()
		st, err := srv.Up(upCtx)
		if err != nil {
			logf("tailnet: Up: %v", err)
			n.mu.Lock()
			if n.state != "error" && n.state != "stopped" {
				n.state = "started" // 还停在"起来了但没登录/没连上"
				n.errS = fmt.Sprintf("up: %v", err)
			}
			n.mu.Unlock()
			return
		}
		n.mu.Lock()
		n.state = "running"
		n.errS = ""
		n.mu.Unlock()
		if st != nil {
			logf("tailnet: running, backend=%s", st.BackendState)
		}
	}()

	return nil
}

// failStart 统一记录启动失败，避免在每个出错点重复加锁。
func (n *node) failStart(msg string) {
	n.mu.Lock()
	n.state = "error"
	n.errS = msg
	n.mu.Unlock()
}

func (n *node) stop() error {	n.mu.Lock()
	srv := n.srv
	px := n.px
	cancel := n.upCancel
	done := n.upDone
	n.srv = nil
	n.px = nil
	n.upCancel = nil
	n.upDone = nil
	n.state = "stopped"
	n.mu.Unlock()

	if cancel != nil {
		cancel()
	}
	if px != nil {
		_ = px.close()
	}
	var err error
	if srv != nil {
		if err = srv.Close(); err != nil {
			err = fmt.Errorf("tailnet: close: %w", err)
		}
	}
	if done != nil {
		select {
		case <-done:
		case <-time.After(5 * time.Second):
		}
	}
	return err
}

// dialContext 是所有出站连接的唯一入口。
// 走 tsnet 的 Dial = 走 netstack = 域名在 Go 侧解析（MagicDNS 生效）。
func (n *node) dialContext(ctx context.Context, network, addr string) (net.Conn, error) {
	n.mu.Lock()
	srv := n.srv
	n.mu.Unlock()

	if directPreferred() {
		// 桌面自测专用（见 devtools_desktop.go），Android 恒为 false。
		if c, err := directDial(ctx, network, addr); err == nil {
			return c, nil
		} else if srv == nil {
			return nil, err
		}
	}
	if srv == nil {
		return nil, errNotRunning
	}
	// 快速失败：节点还没 Running 时不去碰 tsnet，否则会阻塞 awaitRunning。
	n.mu.Lock()
	running := n.state == "running"
	n.mu.Unlock()
	if !running {
		return nil, errNotReady
	}
	ctx, cancel := context.WithTimeout(ctx, dialTimeout)
	defer cancel()
	return srv.Dial(ctx, network, addr)
}

func (n *node) statusJSON() string {
	n.mu.Lock()
	st := status{
		State:    n.state,
		ProxyPort: 0,
		Hostname: n.host,
		Dir:      n.dir,
	}
	if n.px != nil {
		st.ProxyPort = n.px.port()
		st.ProxyURL = fmt.Sprintf("http://%s", n.px.addr())
	}
	st.LastError = n.errS
	srv := n.srv
	n.mu.Unlock()

	if v, _ := n.authURL.Load().(string); v != "" {
		st.AuthURL = v
	}

	if srv != nil {
		// TailscaleIPs 不需要 localapi，稳。
		ip4, ip6 := srv.TailscaleIPs()
		if ip4.IsValid() {
			st.SelfIPs = append(st.SelfIPs, ip4.String())
		}
		if ip6.IsValid() {
			st.SelfIPs = append(st.SelfIPs, ip6.String())
		}
		if lc, err := srv.LocalClient(); err == nil {
			ctx, cancel := context.WithTimeout(context.Background(), 1500*time.Millisecond)
			defer cancel()
			if ps, err := lc.Status(ctx); err == nil {
				st.BackendState = string(ps.BackendState)
				if ps.Self != nil {
					st.MagicDNSName = strings.TrimSuffix(ps.Self.DNSName, ".")
					if len(ps.Self.TailscaleIPs) > 0 {
						ips := make([]string, 0, len(ps.Self.TailscaleIPs))
						for _, a := range ps.Self.TailscaleIPs {
							ips = append(ips, a.String())
						}
						st.SelfIPs = ips
					}
				}
			}
		}
	}

	b, err := json.Marshal(st)
	if err != nil {
		return `{"state":"error","lastError":"status marshal failed"}`
	}
	return string(b)
}

// authURLRe 从 tsnet 的日志里抠出交互式登录链接。
var authURLRe = regexp.MustCompile(`https://login\.tailscale\.com/a/[A-Za-z0-9]+`)

func (n *node) logf(format string, a ...any) {
	msg := fmt.Sprintf(format, a...)
	n.logs.Add(msg)
	if m := authURLRe.FindString(msg); m != "" {
		if cur, _ := n.authURL.Load().(string); cur != m {
			n.authURL.Store(m)
		}
	}
}

func directDial(ctx context.Context, network, addr string) (net.Conn, error) {
	d := net.Dialer{Timeout: 15 * time.Second}
	return d.DialContext(ctx, network, addr)
}

// logRing 是个极简环形缓冲，只为了 Logs()。
type logRing struct {
	mu   sync.Mutex
	buf  []string
	size int
	next int
	full bool
}

func newLogRing(size int) *logRing { return &logRing{size: size} }

func (r *logRing) Add(s string) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if len(r.buf) < r.size {
		r.buf = append(r.buf, s)
		return
	}
	r.buf[r.next] = s
	r.next = (r.next + 1) % r.size
	r.full = true
}

func (r *logRing) String() string {
	r.mu.Lock()
	defer r.mu.Unlock()
	if !r.full {
		return strings.Join(r.buf, "\n")
	}
	out := make([]string, 0, r.size)
	out = append(out, r.buf[r.next:]...)
	out = append(out, r.buf[:r.next]...)
	return strings.Join(out, "\n")
}
