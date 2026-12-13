package com.presence.webspike;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.ByteArrayOutputStream;
import java.io.Closeable;
import java.io.EOFException;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicLong;

/**
 * 本 spike 推荐的架构原型：**WebView 专用的本地反向代理**（纯 Java 实现，不依赖 Go 改动）。
 *
 * 为什么是反向代理而不是 ProxyController：
 *   - ProxyController 在普通 App（非 device owner / profile owner）上不可用，
 *     而且它只接管 Chromium 自己的网络栈，path/header 都不能改，解析仍要 Go 侧支持。
 *   - 反向代理把 tailnet 站点"搬"到 http://127.0.0.1:&lt;port&gt;/，WebView 完全不知道有代理，
 *     因此 POST body、Cookie、重定向、gzip、chunked、101 Upgrade（WebSocket）都能原样穿过：
 *     本类只做**字节级转发 + 少量头部改写**，不解析 body、不缓冲整包。
 *
 * 两种出站方式，转发逻辑完全一样（这是能拿 fixture 做对照实验的关键）：
 *   - {@link TsnetUpstream}：连 127.0.0.1:proxyPort，用 absolute-URI 请求行，
 *     于是 Go 侧用 MagicDNS 解析域名 —— 这就是"请求真的过了 tsnet"。
 *   - {@link DirectUpstream}：直连目标 host:port，用于在没有登录的节点上
 *     验证转发链路本身的保真度（fixture 实验）。
 *
 * 路径映射：
 *   /__ts/&lt;host[:port]/rest  ->  http://&lt;host[:port]/rest
 *   其它路径                    ->  当前 defaultHostPort（单站模式，绝对路径子资源自然可用）
 */
public final class LocalReverseProxy implements Closeable {

    /** 出站一跳的抽象：决定"这条连接怎么到上游"。 */
    public interface Upstream {
        Conn open(String hostPort) throws IOException;

        String label();
    }

    public static final class Conn {
        public final Socket socket;
        /** true = 请求行用 absolute-URI（HTTP 代理语义），false = origin-form（直连语义）。 */
        public final boolean absoluteUri;

        Conn(Socket socket, boolean absoluteUri) {
            this.socket = socket;
            this.absoluteUri = absoluteUri;
        }
    }

    /** 走 tsnet 回环代理：请求行绝对 URI，让 Go 侧做 MagicDNS 解析。 */
    public static Upstream tsnet(final int proxyPort) {
        return new Upstream() {
            @Override
            public Conn open(String hostPort) throws IOException {
                Socket s = new Socket();
                s.connect(new InetSocketAddress(InetAddress.getByName("127.0.0.1"), proxyPort), 15000);
                s.setSoTimeout(30000);
                return new Conn(s, true);
            }

            @Override
            public String label() {
                return "tsnet-proxy:" + proxyPort;
            }
        };
    }

    /** 直连目标：只用来跑 fixture 对照实验。 */
    public static Upstream direct() {
        return new Upstream() {
            @Override
            public Conn open(String hostPort) throws IOException {
                String host = hostPort;
                int port = 80;
                int i = hostPort.lastIndexOf(':');
                if (i > 0 && hostPort.indexOf(']') < i) {
                    host = hostPort.substring(0, i);
                    port = Integer.parseInt(hostPort.substring(i + 1));
                }
                Socket s = new Socket();
                s.connect(new InetSocketAddress(host, port), 15000);
                s.setSoTimeout(30000);
                return new Conn(s, false);
            }

            @Override
            public String label() {
                return "direct";
            }
        };
    }

    private final ServerSocket server;
    private final Upstream upstream;
    private volatile String defaultHostPort = "";
    private volatile boolean closed;
    private final AtomicLong requestCount = new AtomicLong();

    private LocalReverseProxy(ServerSocket server, Upstream upstream) {
        this.server = server;
        this.upstream = upstream;
    }

    public static LocalReverseProxy start(Upstream upstream) throws IOException {
        ServerSocket ss = new ServerSocket();
        ss.setReuseAddress(true);
        ss.bind(new InetSocketAddress(InetAddress.getByName("127.0.0.1"), 0), 128);
        LocalReverseProxy p = new LocalReverseProxy(ss, upstream);
        p.startAccept();
        LogBus.log("REVPROXY", "listen http://127.0.0.1:" + p.port() + "/ upstream=" + upstream.label());
        return p;
    }

    public int port() {
        return server.getLocalPort();
    }

    public void setDefaultHostPort(String hostPort) {
        this.defaultHostPort = hostPort == null ? "" : hostPort;
        LogBus.log("REVPROXY", "defaultHostPort=" + this.defaultHostPort);
    }

    public String defaultHostPort() {
        return defaultHostPort;
    }

    public Upstream upstream() {
        return upstream;
    }

    @Override
    public void close() {
        closed = true;
        try {
            server.close();
        } catch (IOException ignored) {
        }
    }

    private void startAccept() {
        Thread t = new Thread(new Runnable() {
            @Override
            public void run() {
                while (!closed) {
                    try {
                        final Socket c = server.accept();
                        Thread w = new Thread(new Runnable() {
                            @Override
                            public void run() {
                                try {
                                    handle(c);
                                } catch (Throwable t) {
                                    LogBus.log("REVPROXY", "conn err " + t);
                                } finally {
                                    try {
                                        c.close();
                                    } catch (IOException ignored) {
                                    }
                                }
                            }
                        }, "revproxy-conn");
                        w.setDaemon(true);
                        w.start();
                    } catch (IOException e) {
                        if (!closed) LogBus.log("REVPROXY", "accept err " + e);
                        return;
                    }
                }
            }
        }, "revproxy-accept");
        t.setDaemon(true);
        t.start();
    }

    private void handle(Socket client) throws IOException {
        client.setSoTimeout(60000);
        InputStream cin = new BufferedInputStream(client.getInputStream(), 32 * 1024);
        OutputStream cout = new BufferedOutputStream(client.getOutputStream(), 32 * 1024);

        String reqLine = FixtureServer.Http.readHeadLine(cin, 16384);
        if (reqLine == null || reqLine.isEmpty()) return;
        String[] parts = reqLine.split(" ");
        if (parts.length < 3) {
            writeError(cout, 400, "bad request line: " + reqLine);
            return;
        }
        String method = parts[0];
        String target = parts[1];
        List<String[]> headers = FixtureServer.Http.readHeaders(cin, 96 * 1024);

        String hostPort;
        String path;
        if (target.startsWith("http://") || target.startsWith("https://")) {
            // 被当成"正向 HTTP 代理"使用时（例如 ProxyController 指向本端口）会收到绝对 URI。
            URL u = new URL(target);
            hostPort = u.getAuthority();
            String f = u.getFile();
            path = (f == null || f.isEmpty()) ? "/" : f;
        } else if (target.startsWith("/__ts/")) {
            int slash = target.indexOf('/', 6);
            hostPort = slash < 0 ? target.substring(6) : target.substring(6, slash);
            path = slash < 0 ? "/" : target.substring(slash);
        } else {
            hostPort = defaultHostPort;
            path = target;
        }
        if (hostPort == null || hostPort.isEmpty()) {
            writeError(cout, 502, "no target host (set defaultHostPort or use /__ts/<host>/path)");
            return;
        }

        long n = requestCount.incrementAndGet();
        boolean verbose = n <= 80;
        if (verbose) {
            LogBus.log("REVPROXY", "#" + n + " " + method + " " + path + " -> " + hostPort
                    + " via " + upstream.label());
        }

        Conn up;
        try {
            up = upstream.open(hostPort);
        } catch (Throwable t) {
            LogBus.log("REVPROXY", "#" + n + " upstream open FAIL " + t);
            writeError(cout, 502, "upstream open failed: " + t);
            return;
        }

        Socket ups = up.socket;
        try {
            ups.setSoTimeout(60000);
            InputStream uin = new BufferedInputStream(ups.getInputStream(), 32 * 1024);
            OutputStream uout = new BufferedOutputStream(ups.getOutputStream(), 32 * 1024);

            // ---- 请求行：绝对 URI 或 origin-form ----
            String reqUri = up.absoluteUri ? ("http://" + hostPort + path) : path;
            StringBuilder sb = new StringBuilder(256);
            sb.append(method).append(' ').append(reqUri).append(" HTTP/1.1\r\n");
            sb.append("Host: ").append(hostPort).append("\r\n");
            for (String[] h : headers) {
                String k = h[0];
                String lk = k.toLowerCase(Locale.ROOT);
                if (lk.equals("host") || lk.equals("connection") || lk.equals("keep-alive")
                        || lk.equals("proxy-connection") || lk.equals("expect")) {
                    continue; // Host 已按目标重写；expect 100-continue 会让 body 等待，直接丢掉
                }
                sb.append(k).append(": ").append(h[1]).append("\r\n");
            }
            sb.append("Connection: close\r\n\r\n");
            uout.write(sb.toString().getBytes(StandardCharsets.ISO_8859_1));

            // ---- 请求体：按 Content-Length / chunked 逐字节搬运，不缓冲 ----
            String cl = FixtureServer.Http.header(headers, "content-length");
            String te = FixtureServer.Http.header(headers, "transfer-encoding");
            long reqBytes = 0;
            if (te != null && te.toLowerCase(Locale.ROOT).contains("chunked")) {
                reqBytes = copyChunked(cin, uout);
            } else if (cl != null) {
                reqBytes = copyN(cin, uout, Long.parseLong(cl.trim()));
            }
            uout.flush();

            // ---- 响应头 ----
            String status = FixtureServer.Http.readHeadLine(uin, 16384);
            if (status == null) {
                LogBus.log("REVPROXY", "#" + n + " empty response from upstream");
                writeError(cout, 502, "empty upstream response");
                return;
            }
            int code = 502;
            try {
                String[] sp = status.split(" ");
                if (sp.length >= 2) code = Integer.parseInt(sp[1]);
            } catch (Throwable ignored) {
            }
            List<String[]> rh = FixtureServer.Http.readHeaders(uin, 96 * 1024);

            boolean upgrade = code == 101;
            StringBuilder ob = new StringBuilder(256);
            ob.append(status).append("\r\n");
            for (String[] h : rh) {
                String k = h[0];
                String v = h[1];
                String lk = k.toLowerCase(Locale.ROOT);
                if (lk.equals("connection") || lk.equals("keep-alive")) {
                    if (upgrade && lk.equals("connection")) {
                        // 101 必须原样保留 Connection: Upgrade
                        ob.append(k).append(": ").append(v).append("\r\n");
                    }
                    continue;
                }
                if (lk.equals("location")) {
                    String nv = rewriteLocation(v, hostPort);
                    if (!nv.equals(v)) LogBus.log("REVPROXY", "#" + n + " rewrite Location: " + v + " -> " + nv);
                    v = nv;
                } else if (lk.equals("set-cookie")) {
                    String nv = rewriteSetCookie(v);
                    if (!nv.equals(v)) LogBus.log("REVPROXY", "#" + n + " rewrite Set-Cookie: " + v + " -> " + nv);
                    v = nv;
                }
                ob.append(k).append(": ").append(v).append("\r\n");
            }
            if (!upgrade) ob.append("Connection: close\r\n");
            ob.append("\r\n");
            cout.write(ob.toString().getBytes(StandardCharsets.ISO_8859_1));
            cout.flush();

            // ---- 响应体 ----
            long respBytes = 0;
            if (upgrade) {
                LogBus.log("REVPROXY", "#" + n + " 101 upgrade -> byte tunnel");
                tunnel(client, cin, cout, ups, uin);
                return;
            }
            String rcl = FixtureServer.Http.header(rh, "content-length");
            String rte = FixtureServer.Http.header(rh, "transfer-encoding");
            boolean noBody = method.equalsIgnoreCase("HEAD") || code == 204 || code == 304;
            if (!noBody) {
                if (rte != null && rte.toLowerCase(Locale.ROOT).contains("chunked")) {
                    respBytes = copyChunked(uin, cout);
                } else if (rcl != null) {
                    respBytes = copyN(uin, cout, Long.parseLong(rcl.trim()));
                } else {
                    respBytes = copyUntilEof(uin, cout);
                }
            }
            cout.flush();
            if (verbose || code >= 400) {
                LogBus.log("REVPROXY", "#" + n + " " + code + " resp=" + respBytes + "B reqBody=" + reqBytes + "B");
            }
        } finally {
            try {
                ups.close();
            } catch (IOException ignored) {
            }
        }
    }

    // ------------------------------------------------------------------
    // 头部改写
    // ------------------------------------------------------------------

    /**
     * 绝对 Location 改写成站内路径：Location: http://presence-server/login -> /login
     * 否则浏览器会跳出 127.0.0.1，回到系统解析（必然失败）。
     */
    private static String rewriteLocation(String v, String hostPort) {
        try {
            if (v.startsWith("http://") || v.startsWith("https://")) {
                URL u = new URL(v);
                String auth = u.getAuthority();
                if (auth != null && (auth.equalsIgnoreCase(hostPort) || auth.equalsIgnoreCase(stripPort(hostPort)))) {
                    String f = u.getFile();
                    return (f == null || f.isEmpty()) ? "/" : f;
                }
            }
        } catch (Throwable ignored) {
        }
        return v;
    }

    private static String stripPort(String hostPort) {
        int i = hostPort.lastIndexOf(':');
        if (i > 0 && hostPort.indexOf(']') < i) return hostPort.substring(0, i);
        return hostPort;
    }

    /**
     * 回环 http 下浏览器会拒绝带 Domain= 或 Secure 的 cookie。
     * 只做最小改写，让登录态这类 cookie 还能用；真实集成时这是必须记录的副作用。
     */
    private static String rewriteSetCookie(String v) {
        StringBuilder sb = new StringBuilder(v.length());
        for (String part : v.split(";")) {
            String p = part.trim();
            if (p.isEmpty()) continue;
            String lp = p.toLowerCase(Locale.ROOT);
            if (lp.startsWith("domain=") || lp.equals("secure")) continue;
            if (sb.length() > 0) sb.append("; ");
            sb.append(p);
        }
        return sb.toString();
    }

    // ------------------------------------------------------------------
    // body 搬运
    // ------------------------------------------------------------------

    private static long copyN(InputStream in, OutputStream out, long n) throws IOException {
        byte[] buf = new byte[16 * 1024];
        long left = n;
        long total = 0;
        while (left > 0) {
            int r = in.read(buf, 0, (int) Math.min(buf.length, left));
            if (r < 0) throw new EOFException("body truncated, " + left + " bytes missing");
            out.write(buf, 0, r);
            left -= r;
            total += r;
        }
        return total;
    }

    private static long copyChunked(InputStream in, OutputStream out) throws IOException {
        long total = 0;
        while (true) {
            String line = FixtureServer.Http.readHeadLine(in, 1024);
            if (line == null) throw new EOFException("chunk line");
            String hex = line.split(";")[0].trim();
            long n;
            try {
                n = Long.parseLong(hex, 16);
            } catch (NumberFormatException e) {
                throw new IOException("bad chunk header: " + line);
            }
            out.write((line + "\r\n").getBytes(StandardCharsets.ISO_8859_1));
            if (n == 0) {
                String t;
                while ((t = FixtureServer.Http.readHeadLine(in, 8192)) != null && !t.isEmpty()) {
                    out.write((t + "\r\n").getBytes(StandardCharsets.ISO_8859_1));
                }
                out.write("\r\n".getBytes(StandardCharsets.ISO_8859_1));
                return total;
            }
            total += copyN(in, out, n);
            FixtureServer.Http.readHeadLine(in, 2); // chunk 尾部 CRLF
            out.write("\r\n".getBytes(StandardCharsets.ISO_8859_1));
        }
    }

    private static long copyUntilEof(InputStream in, OutputStream out) throws IOException {
        byte[] buf = new byte[16 * 1024];
        long total = 0;
        int r;
        while ((r = in.read(buf)) > 0) {
            out.write(buf, 0, r);
            total += r;
        }
        return total;
    }

    /** 101 之后：双向字节透传，直到任一侧 EOF。WebSocket 就靠这条路径。 */
    private static void tunnel(Socket client, InputStream cin, OutputStream cout,
                               Socket up, InputStream uin) {
        final Socket c = client;
        final Socket u = up;
        Thread t = new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    byte[] buf = new byte[16 * 1024];
                    int r;
                    while ((r = cin.read(buf)) > 0) {
                        cout.write(buf, 0, r);
                        cout.flush();
                    }
                } catch (Throwable ignored) {
                }
            }
        }, "revproxy-tunnel-c2s");
        t.setDaemon(true);
        t.start();
        try {
            byte[] buf = new byte[16 * 1024];
            int r;
            while ((r = uin.read(buf)) > 0) {
                cout.write(buf, 0, r);
                cout.flush();
            }
        } catch (Throwable ignored) {
        }
        try {
            c.shutdownOutput();
        } catch (Throwable ignored) {
        }
        try {
            u.shutdownOutput();
        } catch (Throwable ignored) {
        }
    }

    private static void writeError(OutputStream out, int code, String msg) {
        try {
            byte[] b = (msg + "\n").getBytes(StandardCharsets.UTF_8);
            String head = "HTTP/1.1 " + code + " " + (code == 502 ? "Bad Gateway" : "Bad Request")
                    + "\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: " + b.length
                    + "\r\nConnection: close\r\n\r\n";
            out.write(head.getBytes(StandardCharsets.ISO_8859_1));
            out.write(b);
            out.flush();
        } catch (IOException ignored) {
        }
    }

    /** 供 selftest 使用的小工具：把一段字节数出来。 */
    static String hex(byte[] b, int n) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < Math.min(n, b.length); i++) sb.append(String.format(Locale.US, "%02x", b[i]));
        return sb.toString();
    }
}
