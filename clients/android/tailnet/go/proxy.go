package tailnet

// 回环 HTTP 代理（CONNECT + absolute-URI 正向转发）
// -------------------------------------------------
// 为什么必须是"HTTP 代理"而不是 SOCKS5：
//
// Java 的 HttpURLConnection / java.net.Socket 在使用 Proxy.Type.SOCKS 时，
// 会在 **JVM 本地** 用 InetAddress 把主机名解析成 IP，然后把 IP 交给 SOCKS 代理。
// 也就是说 SOCKS5 只能拿到 "1.2.3.4:443"，代理侧永远看不到原始域名。
// 而本 spike 的核心诉求正是"让 hostname 解析发生在 Go 侧"——因为服务器只以
// MagicDNS 名字（例如 presence-server 或 presence-server.<tailnet>.ts.net）
// 存在于 tailnet 的 DNS 里，Android 系统的 DNS 解析器完全查不到它，
// 本地解析必然失败（UnknownHostException）。
//
// 只有 SOCKS5 的 "SOCKS5h"（让代理做解析）才能解决，但 Java 的
// HttpURLConnection 不提供 SOCKS5h 语义：它总是传 IP 字面量。
// （SOCKS5 协议本身支持 ATYP=0x03 域名，但 Java 客户端不会发这种请求。）
//
// 结论：必须使用 Proxy.Type.HTTP。HTTP 代理对 https 用 CONNECT host:443，
// 对 http 用 absolute-URI（GET http://host/path HTTP/1.1），两种形式里都带着
// **原始主机名**，于是 Go 侧的 tsnet dialer 可以拿域名去查 MagicDNS。
// 这就是本文件存在的原因。

import (
	"bufio"
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"net/url"
	"strings"
	"sync"
	"time"
)

const (
	// 请求行/头部行单行最大长度，防御性上限。
	maxProxyLine = 8 << 10
	// 整个头部块最大长度。
	maxProxyHeaderBlock = 64 << 10
	// 读取首个请求行的超时；握手完成后不再设限。
	proxyHandshakeTimeout = 30 * time.Second
)

// dialFunc 是代理的出站拨号函数。生产路径是 tsnet.Server.Dial（走 gVisor
// netstack，MagicDNS 在 Go 侧解析）；桌面自测可以用直连实现来单独验证代理管线。
type dialFunc func(ctx context.Context, network, addr string) (net.Conn, error)

type proxyHeader struct {
	name  string
	value string
}

// loopbackProxy 是只监听 127.0.0.1 的 HTTP 代理。
type loopbackProxy struct {
	ln     net.Listener
	dial   dialFunc
	logf   func(format string, a ...any)
	closed chan struct{}
	once   sync.Once
	wg     sync.WaitGroup
}

func newLoopbackProxy(dial dialFunc, logf func(format string, a ...any)) (*loopbackProxy, error) {
	if dial == nil {
		return nil, errors.New("proxy: nil dialer")
	}
	if logf == nil {
		logf = func(string, ...any) {}
	}
	// 显式绑 127.0.0.1：Android 上绝不能绑 0.0.0.0（会触发网络权限/暴露面问题）。
	ln, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		return nil, fmt.Errorf("proxy: listen loopback: %w", err)
	}
	p := &loopbackProxy{
		ln:     ln,
		dial:   dial,
		logf:   logf,
		closed: make(chan struct{}),
	}
	p.wg.Add(1)
	go p.serve()
	return p, nil
}

func (p *loopbackProxy) addr() string { return p.ln.Addr().String() }

func (p *loopbackProxy) port() int {
	if a, ok := p.ln.Addr().(*net.TCPAddr); ok {
		return a.Port
	}
	return 0
}

func (p *loopbackProxy) close() error {
	var err error
	p.once.Do(func() {
		close(p.closed)
		err = p.ln.Close()
	})
	p.wg.Wait()
	return err
}

func (p *loopbackProxy) serve() {
	defer p.wg.Done()
	for {
		c, err := p.ln.Accept()
		if err != nil {
			select {
			case <-p.closed:
				return
			default:
			}
			if ne, ok := err.(net.Error); ok && ne.Timeout() {
				continue
			}
			p.logf("proxy: accept: %v", err)
			return
		}
		p.wg.Add(1)
		go func() {
			defer p.wg.Done()
			p.handle(c)
		}()
	}
}

func (p *loopbackProxy) handle(c net.Conn) {
	defer c.Close()
	_ = c.SetReadDeadline(time.Now().Add(proxyHandshakeTimeout))

	br := bufio.NewReaderSize(c, 16<<10)
	reqLine, err := readProxyLine(br, maxProxyLine)
	if err != nil {
		p.logf("proxy: read request line: %v", err)
		return
	}
	if reqLine == "" {
		return
	}
	// 请求行格式： METHOD SP request-target SP HTTP-version
	fields := strings.SplitN(reqLine, " ", 3)
	if len(fields) != 3 {
		writeProxyStatus(c, 400, "Bad Request")
		return
	}
	method, target, proto := fields[0], fields[1], fields[2]
	if !strings.HasPrefix(proto, "HTTP/") {
		writeProxyStatus(c, 400, "Bad Request")
		return
	}
	hdr, err := readProxyHeader(br)
	if err != nil {
		p.logf("proxy: read header: %v", err)
		writeProxyStatus(c, 400, "Bad Request")
		return
	}
	_ = c.SetReadDeadline(time.Time{})

	ctx, cancel := context.WithTimeout(context.Background(), proxyHandshakeTimeout)
	defer cancel()

	if strings.EqualFold(method, "CONNECT") {
		p.handleConnect(ctx, c, br, target, proto)
		return
	}
	p.handleForward(ctx, c, br, method, target, proto, hdr)
}

// handleConnect 处理 TLS 隧道的标准代理形式：
//
//	CONNECT presence-server:443 HTTP/1.1
func (p *loopbackProxy) handleConnect(ctx context.Context, c net.Conn, br *bufio.Reader, target, proto string) {
	addr := normalizeAddr(target, "443")
	up, err := p.dial(ctx, "tcp", addr)
	if err != nil {
		p.logf("proxy: CONNECT %s: dial: %v", addr, err)
		writeDialError(c, err)
		return
	}
	defer up.Close()

	if _, err := io.WriteString(c, proto+" 200 Connection Established\r\n\r\n"); err != nil {
		p.logf("proxy: CONNECT %s: write 200: %v", addr, err)
		return
	}
	p.logf("proxy: CONNECT %s: tunnel open", addr)
	p.pipe(c, br, up)
	p.logf("proxy: CONNECT %s: tunnel closed", addr)
}

// handleForward 处理明文 http 的 absolute-URI 形式：
//
//	GET http://presence-server/api/x HTTP/1.1
//
// 注意：这里请求行必须改写成 origin-form 再发给上游，否则大多服务器不认。
func (p *loopbackProxy) handleForward(ctx context.Context, c net.Conn, br *bufio.Reader, method, target, proto string, hdr []proxyHeader) {
	u, err := url.Parse(target)
	if err != nil || !u.IsAbs() || u.Host == "" {
		p.logf("proxy: forward: not absolute-URI: %q", target)
		writeProxyStatus(c, 400, "Bad Request")
		return
	}
	defPort := "80"
	if strings.EqualFold(u.Scheme, "https") {
		defPort = "443"
	}
	addr := normalizeAddr(u.Host, defPort)

	up, err := p.dial(ctx, "tcp", addr)
	if err != nil {
		p.logf("proxy: forward %s %s: dial: %v", method, addr, err)
		writeDialError(c, err)
		return
	}
	defer up.Close()

	path := u.RequestURI()
	if path == "" {
		path = "/"
	}
	var b strings.Builder
	b.WriteString(method)
	b.WriteByte(' ')
	b.WriteString(path)
	b.WriteByte(' ')
	b.WriteString(proto)
	b.WriteString("\r\n")
	for _, h := range hdr {
		// 只剥掉代理语义相关的头，其余（含 Transfer-Encoding/Content-Length）
		// 原样保留，保证 body 分帧不被破坏。
		switch strings.ToLower(h.name) {
		case "proxy-connection", "proxy-authorization", "proxy-authenticate":
			continue
		}
		b.WriteString(h.name)
		b.WriteString(": ")
		b.WriteString(h.value)
		b.WriteString("\r\n")
	}
	b.WriteString("\r\n")
	if _, err := io.WriteString(up, b.String()); err != nil {
		p.logf("proxy: forward %s: write head: %v", addr, err)
		return
	}
	p.logf("proxy: forward %s %s", method, addr)
	p.pipe(c, br, up)
}

// pipe 双向搬运；返回时两个方向都已结束。
// client 侧读的是 br（可能已缓冲了 CONNECT 之后紧跟的 TLS ClientHello 字节），
// 所以不能用 c 直接读，否则会丢字节。
func (p *loopbackProxy) pipe(c net.Conn, br *bufio.Reader, up net.Conn) {
	var wg sync.WaitGroup
	wg.Add(2)
	go func() {
		defer wg.Done()
		_, _ = io.Copy(up, br)
		closeWrite(up)
	}()
	go func() {
		defer wg.Done()
		_, _ = io.Copy(c, up)
		closeWrite(c)
	}()
	wg.Wait()
}

func closeWrite(c net.Conn) {
	if cw, ok := c.(interface{ CloseWrite() error }); ok {
		_ = cw.CloseWrite()
	}
}

func normalizeAddr(hostport, defPort string) string {
	if hostport == "" {
		return hostport
	}
	if _, _, err := net.SplitHostPort(hostport); err == nil {
		return hostport
	}
	// 没有端口，或 IPv6 字面量未加方括号。
	if strings.HasPrefix(hostport, "[") {
		return hostport + ":" + defPort
	}
	if strings.Count(hostport, ":") > 1 {
		return "[" + hostport + "]:" + defPort
	}
	return hostport + ":" + defPort
}

func readProxyLine(br *bufio.Reader, max int) (string, error) {
	var buf []byte
	for {
		frag, err := br.ReadSlice('\n')
		buf = append(buf, frag...)
		if len(buf) > max {
			return "", errors.New("line too long")
		}
		if err == nil {
			break
		}
		if errors.Is(err, bufio.ErrBufferFull) {
			continue
		}
		return "", err
	}
	return strings.TrimRight(string(buf), "\r\n"), nil
}

func readProxyHeader(br *bufio.Reader) ([]proxyHeader, error) {
	var (
		out   []proxyHeader
		total int
	)
	for {
		line, err := readProxyLine(br, maxProxyLine)
		if err != nil {
			return nil, err
		}
		if line == "" {
			return out, nil
		}
		total += len(line)
		if total > maxProxyHeaderBlock {
			return nil, errors.New("header block too large")
		}
		i := strings.IndexByte(line, ':')
		if i <= 0 {
			return nil, fmt.Errorf("malformed header line %q", line)
		}
		out = append(out, proxyHeader{
			name:  strings.TrimSpace(line[:i]),
			value: strings.TrimSpace(line[i+1:]),
		})
	}
}

// writeDialError 把"节点还没就绪"和"真的连不上"区分开：
// 前者回 503（可重试），后者回 502（对端不可达）。Java 侧据此决定是否重试。
func writeDialError(c net.Conn, err error) {
	if errors.Is(err, errNotReady) {
		writeProxyStatus(c, 503, "Service Unavailable: tailnet node not ready")
		return
	}
	writeProxyStatus(c, 502, "Bad Gateway")
}

func writeProxyStatus(c net.Conn, code int, reason string) {
	_, _ = io.WriteString(c, fmt.Sprintf(
		"HTTP/1.1 %d %s\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s",
		code, reason, len(reason)+1, reason+"\n"))
}
