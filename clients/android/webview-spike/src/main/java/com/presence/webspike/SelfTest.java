package com.presence.webspike;

import android.os.Handler;
import android.os.Looper;
import android.webkit.WebView;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Locale;

/**
 * 对照实验。两条链路用的是**同一个转发实现**（LocalReverseProxy），只换出站一跳：
 *
 *   A) direct upstream -> FixtureServer：证明转发链路本身保真（POST/302/cookie/gzip/PNG/chunked/101）
 *   B) tsnet upstream  -> Go 代理：证明请求真的进了 tsnet，且未登录时会被 503 快速拒绝
 *
 * 这两组结果合起来才是"能做什么、会坏什么"的证据链。
 */
public final class SelfTest {
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    private SelfTest() {
    }

    public static void run(final int fixturePort, final int tsnetPort) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                runBlocking(fixturePort, tsnetPort);
            }
        }, "selftest").start();
    }

    private static void log(String s) {
        LogBus.log("TEST", s);
    }

    private static void runBlocking(int fixturePort, int tsnetPort) {
        LocalReverseProxy fx = null;
        LocalReverseProxy ts = null;
        try {
            log("==== A. reverse proxy + direct upstream -> fixture (ground truth) ====");
            fx = LocalReverseProxy.start(LocalReverseProxy.direct());
            fx.setDefaultHostPort("127.0.0.1:" + fixturePort);
            String base = "http://127.0.0.1:" + fx.port();
            log("base=" + base + " -> fixture 127.0.0.1:" + fixturePort);

            // 1) GET 主文档
            Resp r = get(base + "/");
            log("A1 GET /            -> " + r.summary() + " html=" + r.body.contains("fixture origin"));
            log("A1 content-type     = " + r.contentType);

            // 2) gzip（Content-Encoding 必须原样透传，解压由客户端做）
            Resp gz = get(base + "/gzip");
            boolean gzOk = gz.body.contains("\"gzipped\":true");
            log("A2 GET /gzip        -> " + gz.summary() + " content-encoding=" + gz.contentEncoding
                    + " jsonOk=" + gzOk + " payloadLen~" + gz.body.length());

            // 3) POST + 1KB body：body 是否逐字节到达
            byte[] body = new byte[1024];
            for (int i = 0; i < body.length; i++) body[i] = (byte) ('a' + (i % 26));
            Resp post = post(base + "/post", body, "text/plain", "X-Probe", "java-selftest");
            boolean posted = post.body.contains("bodyLen=" + body.length);
            log("A3 POST /post 1KB   -> " + post.summary() + " bodyReached=" + posted);
            for (String line : firstLines(post.body, 7)) log("A3   | " + line);

            // 4) 302 + Location 改写
            Resp red = getNoFollow(base + "/redirect");
            log("A4 GET /redirect    -> " + red.summary() + " location=" + red.location);

            // 5) Set-Cookie 透传
            Resp ck = get(base + "/cookie");
            log("A5 GET /cookie      -> " + ck.summary() + " set-cookie=" + ck.setCookie);

            // 6) 二进制 PNG
            Resp img = get(base + "/img.png");
            boolean pngOk = img.bodyBytes.length > 500 && img.bodyBytes[0] == (byte) 0x89
                    && img.bodyBytes[1] == 'P';
            log("A6 GET /img.png     -> " + img.summary() + " bytes=" + img.bodyBytes.length
                    + " pngMagic=" + pngOk + " type=" + img.contentType);

            // 7) chunked 流式：应当边到边发（总耗时 >= 5*200ms），而不是攒完再发
            long s0 = System.currentTimeMillis();
            Resp st = get(base + "/stream");
            long stMs = System.currentTimeMillis() - s0;
            int chunks = countLines(st.body);
            log("A7 GET /stream      -> " + st.summary() + " chunks=" + chunks
                    + " totalMs=" + stMs + " streamed=" + (stMs >= 800));

            // 8) 101 Upgrade -> 字节隧道（WebSocket 的前提）
            String ws = wsProbe(fx.port(), "/ws");
            log("A8 101 upgrade      -> " + ws);

            log("==== B. reverse proxy + tsnet upstream -> Go proxy (no authKey) ====");
            if (tsnetPort <= 0) {
                log("B0 SKIP: tsnet proxy port is 0 (node not started)");
            } else {
                ts = LocalReverseProxy.start(LocalReverseProxy.tsnet(tsnetPort));
                ts.setDefaultHostPort("presence-server");
                String tbase = "http://127.0.0.1:" + ts.port();
                Resp t1 = get(tbase + "/");
                log("B1 GET " + tbase + "/ -> " + t1.summary()
                        + "\nB1 body=" + t1.body.trim()
                        + "\nB1 (503 = 请求经过了 Go 侧代理，节点未登录)");
                Resp t2 = post(tbase + "/api/echo", new byte[]{'x', 'y', 'z'}, "text/plain", "X-Probe", "tsnet");
                log("B2 POST " + tbase + "/api/echo -> " + t2.summary() + " body=" + t2.body.trim());
                log("B3 Go-side proxy log tail:\n" + TsNetEngine.goLogTail(10));
            }
        } catch (Throwable t) {
            log("SELFTEST FAIL " + android.util.Log.getStackTraceString(t));
        } finally {
            if (fx != null) fx.close();
            if (ts != null) ts.close();
        }
    }

    // ------------------------------------------------------------------

    private static final class Resp {
        int code;
        String contentType = "";
        String contentEncoding = "";
        String location = "";
        String setCookie = "";
        String body = "";
        byte[] bodyBytes = new byte[0];

        String summary() {
            return code + " " + bodyBytes.length + "B";
        }
    }

    private static Resp get(String url) throws Exception {
        return request("GET", url, null, null, null, null, true);
    }

    private static Resp getNoFollow(String url) throws Exception {
        return request("GET", url, null, null, null, null, false);
    }

    private static Resp post(String url, byte[] body, String ct, String hk, String hv) throws Exception {
        return request("POST", url, body, ct, hk, hv, true);
    }

    private static Resp request(String method, String url, byte[] body, String ct,
                                String hk, String hv, boolean follow) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            c.setConnectTimeout(15000);
            c.setReadTimeout(30000);
            c.setInstanceFollowRedirects(follow);
            c.setRequestMethod(method);
            if (body != null) {
                c.setDoOutput(true);
                c.setRequestProperty("Content-Type", ct == null ? "application/octet-stream" : ct);
                if (hv != null) c.setRequestProperty(hk, hv);
                c.setFixedLengthStreamingMode(body.length);
                OutputStream os = c.getOutputStream();
                os.write(body);
                os.close();
            }
            Resp r = new Resp();
            r.code = c.getResponseCode();
            r.contentType = String.valueOf(c.getContentType());
            r.contentEncoding = String.valueOf(c.getHeaderField("Content-Encoding"));
            r.location = String.valueOf(c.getHeaderField("Location"));
            r.setCookie = String.valueOf(c.getHeaderField("Set-Cookie"));
            InputStream in = r.code >= 400 ? c.getErrorStream() : c.getInputStream();
            r.bodyBytes = readAll(in);
            r.body = new String(r.bodyBytes, StandardCharsets.UTF_8);
            return r;
        } finally {
            c.disconnect();
        }
    }

    private static byte[] readAll(InputStream in) throws Exception {
        if (in == null) return new byte[0];
        ByteArrayOutputStream bo = new ByteArrayOutputStream(8192);
        byte[] buf = new byte[8192];
        int r;
        while ((r = in.read(buf)) > 0) bo.write(buf, 0, r);
        in.close();
        return bo.toByteArray();
    }

    /** 手写 101 握手 + 回显，验证反向代理在 101 之后是字节透明的（WebSocket 能过）。 */
    private static String wsProbe(int port, String path) {
        Socket s = null;
        try {
            s = new Socket();
            s.connect(new InetSocketAddress("127.0.0.1", port), 10000);
            s.setSoTimeout(15000);
            OutputStream os = s.getOutputStream();
            InputStream is = s.getInputStream();
            String req = "GET " + path + " HTTP/1.1\r\nHost: 127.0.0.1:" + port
                    + "\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                    + "Sec-WebSocket-Key: d2Vic3Bpa2U=\r\nSec-WebSocket-Version: 13\r\n\r\n";
            os.write(req.getBytes(StandardCharsets.ISO_8859_1));
            os.flush();
            String head = readHead(is);
            String statusLine = head.split("\r\n")[0];
            os.write("PING-9".getBytes(StandardCharsets.US_ASCII));
            os.flush();
            byte[] echo = new byte[6];
            int got = 0;
            while (got < 6) {
                int r = is.read(echo, got, 6 - got);
                if (r < 0) break;
                got += r;
            }
            String back = new String(echo, 0, got, StandardCharsets.US_ASCII);
            return "'" + statusLine + "' echo='" + back + "' tunnel=" + ("101".equals(code(statusLine)) && "PING-9".equals(back));
        } catch (Throwable t) {
            return "ERR " + t;
        } finally {
            if (s != null) try {
                s.close();
            } catch (Exception ignored) {
            }
        }
    }

    private static String code(String statusLine) {
        String[] p = statusLine.split(" ");
        return p.length >= 2 ? p[1] : "";
    }

    private static String readHead(InputStream is) throws Exception {
        ByteArrayOutputStream bo = new ByteArrayOutputStream();
        int c;
        int state = 0;
        while ((c = is.read()) != -1) {
            bo.write(c);
            if (c == '\r' && (state == 0 || state == 2)) state++;
            else if (c == '\n' && (state == 1 || state == 3)) {
                state++;
                if (state == 4) break;
            } else if (c == '\n' && state == 1) {
                state = 2;
            } else {
                state = 0;
            }
        }
        return bo.toString("ISO-8859-1");
    }

    private static int countLines(String s) {
        if (s == null || s.isEmpty()) return 0;
        int n = 0;
        for (int i = 0; i < s.length(); i++) if (s.charAt(i) == '\n') n++;
        return n;
    }

    private static String[] firstLines(String s, int n) {
        String[] all = s.split("\n");
        String[] out = new String[Math.min(n, all.length)];
        System.arraycopy(all, 0, out, 0, out.length);
        return out;
    }

    static void ui(Runnable r) {
        MAIN.post(r);
    }

    static void touch(WebView v) {
        // 保证 WebView 已创建（避免 lint 的 uninit 误报）
        if (v != null) v.getSettings();
    }

    static String loc(String s) {
        return s.toLowerCase(Locale.ROOT);
    }
}
