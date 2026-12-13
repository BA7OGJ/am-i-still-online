package com.presence.webspike;

import android.graphics.Bitmap;
import android.graphics.Color;
import android.net.Uri;

import java.io.ByteArrayOutputStream;
import java.io.Closeable;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.zip.GZIPOutputStream;

/**
 * 设备内的"上游站点"，用来做对照实验（ground truth）。
 *
 * 为什么要它：没有 authKey 时 tsnet 恒回 503，这只能证明"请求到了 Go"，
 * 没法证明"转发链路本身保真"。所以要有一条 **完全一样的转发链路**（LocalReverseProxy），
 * 只是把出站那一跳换成直连（DirectUpstream），指到这个 fixture 上：
 *   - POST body 是否原样到达
 *   - 302 Location 是否被客户端跟随
 *   - Set-Cookie 是否被保留
 *   - gzip 是否原样透传（不是被 Java 偷偷解压）
 *   - 二进制（PNG）是否不损坏
 *   - chunked 流式是否边到边发（不是攒完再发）
 *   - 101 Upgrade 后是否变成字节透明的隧道（WebSocket 的前提）
 *
 * 只监听 127.0.0.1，单请求单连接（Connection: close），够用。
 */
public final class FixtureServer implements Closeable {
    private final ServerSocket server;
    private final Thread acceptThread;
    private volatile boolean closed;

    private FixtureServer(ServerSocket server) {
        this.server = server;
        this.acceptThread = new Thread(new Runnable() {
            @Override
            public void run() {
                acceptLoop();
            }
        }, "fixture-accept");
        this.acceptThread.setDaemon(true);
        this.acceptThread.start();
    }

    public static FixtureServer start() throws IOException {
        ServerSocket ss = new ServerSocket();
        ss.setReuseAddress(true);
        ss.bind(new InetSocketAddress(InetAddress.getByName("127.0.0.1"), 0), 64);
        FixtureServer f = new FixtureServer(ss);
        LogBus.log("FIXTURE", "listening on http://127.0.0.1:" + f.port() + "/");
        return f;
    }

    public int port() {
        return server.getLocalPort();
    }

    @Override
    public void close() {
        closed = true;
        try {
            server.close();
        } catch (IOException ignored) {
        }
    }

    private void acceptLoop() {
        while (!closed) {
            try {
                final Socket s = server.accept();
                Thread t = new Thread(new Runnable() {
                    @Override
                    public void run() {
                        try {
                            handle(s);
                        } catch (Throwable t) {
                            LogBus.log("FIXTURE", "conn err " + t);
                        } finally {
                            try {
                                s.close();
                            } catch (IOException ignored) {
                            }
                        }
                    }
                }, "fixture-conn");
                t.setDaemon(true);
                t.start();
            } catch (IOException e) {
                if (!closed) LogBus.log("FIXTURE", "accept err " + e);
                return;
            }
        }
    }

    private void handle(Socket s) throws IOException {
        s.setSoTimeout(30000);
        InputStream in = s.getInputStream();
        OutputStream out = s.getOutputStream();

        String reqLine = Http.readHeadLine(in, 8192);
        if (reqLine == null || reqLine.isEmpty()) return;
        String[] parts = reqLine.split(" ");
        if (parts.length < 3) {
            writeText(out, 400, "bad request line");
            return;
        }
        String method = parts[0];
        String target = parts[1];
        List<String[]> headers = Http.readHeaders(in, 64 * 1024);

        String path = target;
        int q = path.indexOf('?');
        String query = "";
        if (q >= 0) {
            query = path.substring(q + 1);
            path = path.substring(0, q);
        }

        // 先把请求体读掉（POST 才能验证长度/内容）。
        byte[] body = new byte[0];
        String cl = Http.header(headers, "content-length");
        String te = Http.header(headers, "transfer-encoding");
        if (te != null && te.toLowerCase(Locale.ROOT).contains("chunked")) {
            body = Http.readChunkedBody(in);
        } else if (cl != null) {
            long n = Long.parseLong(cl.trim());
            body = Http.readN(in, (int) Math.min(n, 4 << 20));
        }
        LogBus.log("FIXTURE", method + " " + target + " body=" + body.length
                + (body.length > 0 ? " sha=" + sha1(body) : ""));

        route(s, out, method, path, query, headers, body);
    }

    private void route(Socket sock, OutputStream out, String method, String path, String query,
                       List<String[]> headers, byte[] body) throws IOException {
        if (path.equals("/") || path.equals("/index.html")) {
            byte[] html = PAGE.getBytes(StandardCharsets.UTF_8);
            writeBytes(out, 200, "OK", "text/html; charset=utf-8", html, null);
            return;
        }
        if (path.equals("/post")) {
            String cookie = Http.header(headers, "cookie");
            String xprobe = Http.header(headers, "x-probe");
            StringBuilder sb = new StringBuilder();
            sb.append("method=").append(method).append('\n');
            sb.append("query=").append(query).append('\n');
            sb.append("content-type=").append(Http.header(headers, "content-type")).append('\n');
            sb.append("x-probe=").append(xprobe).append('\n');
            sb.append("cookie=").append(cookie).append('\n');
            sb.append("bodyLen=").append(body.length).append('\n');
            sb.append("bodySha1=").append(sha1(body)).append('\n');
            sb.append("bodyHead=").append(new String(body, 0, Math.min(120, body.length), StandardCharsets.UTF_8)).append('\n');
            writeBytes(out, 200, "OK", "text/plain; charset=utf-8",
                    sb.toString().getBytes(StandardCharsets.UTF_8), null);
            return;
        }
        if (path.equals("/redirect")) {
            Map<String, String> h = new HashMap<>();
            h.put("Location", "/landing?from=redirect");
            writeBytes(out, 302, "Found", "text/plain; charset=utf-8",
                    "redirecting\n".getBytes(StandardCharsets.UTF_8), h);
            return;
        }
        if (path.equals("/landing")) {
            String b = "landing query=" + query + " cookie=" + Http.header(headers, "cookie") + "\n";
            writeBytes(out, 200, "OK", "text/plain; charset=utf-8", b.getBytes(StandardCharsets.UTF_8), null);
            return;
        }
        if (path.equals("/cookie")) {
            Map<String, String> h = new HashMap<>();
            h.put("Set-Cookie", "fx=set-by-fixture; Path=/; HttpOnly=false");
            writeBytes(out, 200, "OK", "text/plain; charset=utf-8",
                    "cookie set\n".getBytes(StandardCharsets.UTF_8), h);
            return;
        }
        if (path.equals("/gzip")) {
            String json = "{\"gzipped\":true,\"from\":\"fixture\",\"payload\":\"" + repeat('z', 4000) + "\"}";
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            GZIPOutputStream gz = new GZIPOutputStream(bo);
            gz.write(json.getBytes(StandardCharsets.UTF_8));
            gz.close();
            Map<String, String> h = new HashMap<>();
            h.put("Content-Encoding", "gzip");
            writeBytes(out, 200, "OK", "application/json", bo.toByteArray(), h);
            return;
        }
        if (path.equals("/img.png")) {
            writeBytes(out, 200, "OK", "image/png", png(), null);
            return;
        }
        if (path.equals("/stream")) {
            String head = "HTTP/1.1 200 OK\r\n"
                    + "Content-Type: text/plain; charset=utf-8\r\n"
                    + "Transfer-Encoding: chunked\r\n"
                    + "Connection: close\r\n\r\n";
            out.write(head.getBytes(StandardCharsets.ISO_8859_1));
            out.flush();
            for (int i = 0; i < 5; i++) {
                String piece = "chunk-" + i + " t=" + System.currentTimeMillis() + "\n";
                byte[] b = piece.getBytes(StandardCharsets.UTF_8);
                out.write((Integer.toHexString(b.length) + "\r\n").getBytes(StandardCharsets.ISO_8859_1));
                out.write(b);
                out.write("\r\n".getBytes(StandardCharsets.ISO_8859_1));
                out.flush();
                try {
                    Thread.sleep(200);
                } catch (InterruptedException ignored) {
                }
            }
            out.write("0\r\n\r\n".getBytes(StandardCharsets.ISO_8859_1));
            out.flush();
            return;
        }
        if (path.equals("/ws")) {
            // 101 之后就是字节透明隧道：回显收到的每一段，证明 TCP 隧道可用。
            String head = "HTTP/1.1 101 Switching Protocols\r\n"
                    + "Upgrade: websocket\r\n"
                    + "Connection: Upgrade\r\n\r\n";
            out.write(head.getBytes(StandardCharsets.ISO_8859_1));
            out.flush();
            byte[] buf = new byte[4096];
            int r;
            InputStream win = sock.getInputStream();
            while ((r = win.read(buf)) > 0) {
                out.write(buf, 0, r);
                out.flush();
            }
            return;
        }
        writeBytes(out, 404, "Not Found", "text/plain; charset=utf-8",
                ("no fixture at " + path + "\n").getBytes(StandardCharsets.UTF_8), null);
    }

    private static String repeat(char c, int n) {
        char[] a = new char[n];
        java.util.Arrays.fill(a, c);
        return new String(a);
    }

    private static byte[] png() {
        int w = 96, h = 96;
        Bitmap bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                int r = x * 255 / w, g = y * 255 / h, b = 128;
                bmp.setPixel(x, y, Color.rgb(r, g, b));
            }
        }
        ByteArrayOutputStream bo = new ByteArrayOutputStream();
        bmp.compress(Bitmap.CompressFormat.PNG, 90, bo);
        bmp.recycle();
        return bo.toByteArray();
    }

    private static String sha1(byte[] b) {
        try {
            java.security.MessageDigest md = java.security.MessageDigest.getInstance("SHA-1");
            byte[] d = md.digest(b);
            StringBuilder sb = new StringBuilder();
            for (byte x : d) sb.append(String.format(Locale.US, "%02x", x));
            return sb.substring(0, 12);
        } catch (Throwable t) {
            return "?";
        }
    }

    private void writeText(OutputStream out, int code, String text) throws IOException {
        writeBytes(out, code, code == 200 ? "OK" : "ERR", "text/plain; charset=utf-8",
                (text + "\n").getBytes(StandardCharsets.UTF_8), null);
    }

    private void writeBytes(OutputStream out, int code, String reason, String contentType,
                            byte[] body, Map<String, String> extra) throws IOException {
        StringBuilder head = new StringBuilder();
        head.append("HTTP/1.1 ").append(code).append(' ').append(reason).append("\r\n");
        head.append("Content-Type: ").append(contentType).append("\r\n");
        head.append("Content-Length: ").append(body.length).append("\r\n");
        head.append("X-Fixture: 1\r\n");
        if (extra != null) {
            for (Map.Entry<String, String> e : extra.entrySet()) {
                head.append(e.getKey()).append(": ").append(e.getValue()).append("\r\n");
            }
        }
        head.append("Connection: close\r\n\r\n");
        out.write(head.toString().getBytes(StandardCharsets.ISO_8859_1));
        out.write(body);
        out.flush();
    }

    private static final String PAGE = "<!doctype html><html><head><meta charset=utf-8>"
            + "<meta name=viewport content='width=device-width,initial-scale=1'>"
            + "<style>body{font:14px monospace;margin:8px;background:#fff;color:#000}"
            + "button{margin:3px;padding:6px;font:13px monospace}pre{background:#f0f0f0;padding:6px;"
            + "white-space:pre-wrap;word-break:break-all;font-size:11px}</style></head><body>"
            + "<b>fixture origin</b> (ground truth)<br><img src='/img.png' width=48 height=48>"
            + " <span id=ck>cookie=?</span><br>"
            + "<button onclick='fget()'>fetch GET</button>"
            + "<button onclick='fpost()'>fetch POST+body</button>"
            + "<button onclick='xpost()'>XHR POST</button>"
            + "<button onclick='fgz()'>fetch gzip</button>"
            + "<button onclick='location=\"/redirect\"'>302</button>"
            + "<button onclick='sc()'>set cookie</button><br>"
            + "<pre id=out>waiting…</pre>"
            + "<script>"
            + "function sh(s){document.getElementById('out').textContent=s}"
            + "function fget(){fetch('/post?via=fetch').then(r=>r.text()).then(t=>sh('GET '+t)).catch(e=>sh('ERR '+e))}"
            + "function fpost(){fetch('/post',{method:'POST',headers:{'Content-Type':'text/plain','X-Probe':'fetch'},"
            + "body:'hello-fetch-'+('y'.repeat(600))}).then(r=>r.text()).then(t=>sh('POST '+t)).catch(e=>sh('ERR '+e))}"
            + "function xpost(){var x=new XMLHttpRequest();x.open('POST','/post',true);"
            + "x.setRequestHeader('Content-Type','application/x-www-form-urlencoded');"
            + "x.onload=function(){sh('XHR '+x.status+' '+x.responseText)};x.onerror=function(){sh('XHR error')};"
            + "x.send('a=1&b=2&c='+encodeURIComponent('中文'))}"
            + "function fgz(){fetch('/gzip').then(r=>r.json()).then(j=>sh('gzip ok payloadLen='+j.payload.length)).catch(e=>sh('gz ERR '+e))}"
            + "function sc(){document.cookie='visitor=v'+Date.now();document.getElementById('ck').textContent='cookie='+document.cookie}"
            + "window.onload=function(){document.getElementById('ck').textContent='cookie='+document.cookie;fget()}"
            + "</script></body></html>";

    /** HTTP 小工具（与 LocalReverseProxy 共用）。 */
    static final class Http {
        static String readHeadLine(InputStream in, int max) throws IOException {
            ByteArrayOutputStream b = new ByteArrayOutputStream(128);
            int c;
            while ((c = in.read()) != -1) {
                if (c == '\n') break;
                if (c != '\r') b.write(c);
                if (b.size() > max) throw new IOException("line too long");
            }
            if (c == -1 && b.size() == 0) return null;
            return b.toString("ISO-8859-1");
        }

        static List<String[]> readHeaders(InputStream in, int maxTotal) throws IOException {
            List<String[]> out = new ArrayList<>();
            int total = 0;
            while (true) {
                String line = readHeadLine(in, 16384);
                if (line == null || line.isEmpty()) return out;
                total += line.length();
                if (total > maxTotal) throw new IOException("header block too large");
                int i = line.indexOf(':');
                if (i <= 0) continue;
                out.add(new String[]{line.substring(0, i).trim(), line.substring(i + 1).trim()});
            }
        }

        static String header(List<String[]> headers, String name) {
            for (String[] h : headers) {
                if (h[0].equalsIgnoreCase(name)) return h[1];
            }
            return null;
        }

        static byte[] readN(InputStream in, int n) throws IOException {
            ByteArrayOutputStream bo = new ByteArrayOutputStream(Math.max(16, n));
            byte[] buf = new byte[8192];
            int left = n;
            while (left > 0) {
                int r = in.read(buf, 0, Math.min(buf.length, left));
                if (r < 0) break;
                bo.write(buf, 0, r);
                left -= r;
            }
            return bo.toByteArray();
        }

        static byte[] readChunkedBody(InputStream in) throws IOException {
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            while (true) {
                String line = readHeadLine(in, 256);
                if (line == null) break;
                String hex = line.split(";")[0].trim();
                if (hex.isEmpty()) continue;
                long n = Long.parseLong(hex, 16);
                if (n == 0) {
                    String t;
                    while ((t = readHeadLine(in, 8192)) != null && !t.isEmpty()) {
                        // trailers ignored
                    }
                    break;
                }
                bo.write(readN(in, (int) n));
                readHeadLine(in, 2); // trailing CRLF
            }
            return bo.toByteArray();
        }
    }
}
