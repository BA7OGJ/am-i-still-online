package com.presence.webspike;

import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.InetSocketAddress;
import java.net.Proxy;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * 问题 2 的实验体：try to route WebView's own requests through the tsnet Go proxy
 * via {@link WebViewClient#shouldInterceptRequest}.
 *
 * 关键事实（代码里就能看出，运行日志会再证一遍）：
 *   - WebResourceRequest 只给 method / url / headers / isForMainFrame，**没有 body**。
 *     => POST/PUT/PATCH 的实体根本拿不到；这里只能用空 body 发出去。
 *   - 回调在 WebView 的后台线程上被调用，并且**必须同步返回**一个 WebResourceResponse；
 *     在回调里阻塞等待上游 = 直接拖慢渲染（WebView 会等这个返回值）。
 *   - HttpURLConnection 只支持 GET/POST/HEAD 等方法子集，PUT/DELETE 会抛 ProtocolException。
 *   - HttpURLConnection 会自己加 Accept-Encoding: gzip 并**透明解压**，但 response 头里
 *     仍可能带 Content-Encoding: gzip —— 直接交给 WebView 会二次解压失败，所以必须剥掉
 *     这些逐跳/编码头，并把解压后的字节交回去。
 *
 * 结论：这条路只适合"只读、无登录、无 POST、无 WebSocket"的 GET 场景。
 */
public final class InterceptBridge extends WebViewClient {
    private final int proxyPort;
    /** true = 直连目标（对照实验用，绕开 tsnet，只看 shouldInterceptRequest 本身的能力边界）。 */
    private final boolean direct;
    private final AtomicInteger served = new AtomicInteger();
    private final AtomicInteger failed = new AtomicInteger();

    public InterceptBridge(int proxyPort, boolean direct) {
        this.proxyPort = proxyPort;
        this.direct = direct;
    }

    public int servedCount() {
        return served.get();
    }

    @Override
    public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest req) {
        String url = req.getUrl() == null ? "" : req.getUrl().toString();
        String scheme = req.getUrl() == null ? "" : req.getUrl().getScheme();
        String method = req.getMethod();
        if (!"http".equalsIgnoreCase(scheme) && !"https".equalsIgnoreCase(scheme)) {
            return null; // data:/blob:/ws: 等一律交给 WebView 自己
        }
        long t0 = System.nanoTime();
        String thread = Thread.currentThread().getName();
        boolean main = req.isForMainFrame();
        LogBus.log("INTERCEPT", thread + (main ? " MAIN" : " SUB") + " " + method + " " + url
                + " headers=" + req.getRequestHeaders().size()
                + (req.getRequestHeaders().containsKey("cookie") ? " cookie=yes" : ""));

        if (proxyPort <= 0 && !direct) {
            LogBus.log("INTERCEPT", "no proxy port yet, passing through");
            return null;
        }
        if (!"GET".equals(method) && !"POST".equals(method) && !"HEAD".equals(method)) {
            LogBus.log("INTERCEPT", "UNSUPPORTED METHOD " + method + " -> cannot forward via HttpURLConnection");
            failed.incrementAndGet();
            return error(405, "method " + method + " unsupported in intercept mode");
        }

        HttpURLConnection c = null;
        try {
            Proxy proxy = direct ? Proxy.NO_PROXY
                    : new Proxy(Proxy.Type.HTTP, new InetSocketAddress("127.0.0.1", proxyPort));
            c = (HttpURLConnection) new URL(url).openConnection(proxy);
            c.setInstanceFollowRedirects(false);
            c.setConnectTimeout(15000);
            c.setReadTimeout(20000);
            c.setRequestMethod(method);
            for (Map.Entry<String, String> e : req.getRequestHeaders().entrySet()) {
                String k = e.getKey();
                if (k == null) continue;
                String lk = k.toLowerCase(Locale.ROOT);
                if (lk.equals("host") || lk.equals("connection") || lk.equals("content-length")
                        || lk.equals("accept-encoding") || lk.equals("transfer-encoding")
                        || lk.equals("expect") || lk.equals("upgrade")) {
                    continue;
                }
                try {
                    c.setRequestProperty(k, e.getValue());
                } catch (Throwable ignored) {
                }
            }
            if ("POST".equals(method)) {
                // 拿不到 body：WebResourceRequest 没有 getBody()。只能发空 body。
                c.setDoOutput(true);
                c.setFixedLengthStreamingMode(0);
                c.getOutputStream().close();
            }

            int code = c.getResponseCode();
            String rawCt = c.getContentType();
            String mime = "text/plain";
            String enc = "utf-8";
            if (rawCt != null && !rawCt.isEmpty()) {
                String[] bits = rawCt.split(";");
                mime = bits[0].trim();
                for (int i = 1; i < bits.length; i++) {
                    String b = bits[i].trim();
                    if (b.toLowerCase(Locale.ROOT).startsWith("charset=")) {
                        enc = b.substring(8).trim();
                    }
                }
            }
            Map<String, String> out = new LinkedHashMap<>();
            for (Map.Entry<String, List<String>> e : c.getHeaderFields().entrySet()) {
                if (e.getKey() == null) continue;
                String lk = e.getKey().toLowerCase(Locale.ROOT);
                if (lk.equals("content-encoding") || lk.equals("content-length")
                        || lk.equals("transfer-encoding") || lk.equals("connection")
                        || lk.equals("content-type")) {
                    continue;
                }
                out.put(e.getKey(), String.join(", ", e.getValue()));
            }
            InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
            byte[] body = readAll(in, 16 << 20);
            long ms = (System.nanoTime() - t0) / 1_000_000L;
            served.incrementAndGet();
            LogBus.log("INTERCEPT", "-> " + code + " " + mime + " " + body.length + "B " + ms + "ms"
                    + " (thread " + thread + ")");
            if (code >= 400) {
                // 503 = tsnet 未登录；把 Go 的原文交给 WebView，界面上就能看到证据。
                LogBus.log("INTERCEPT", "body=" + new String(body, 0, Math.min(200, body.length), StandardCharsets.UTF_8));
            }
            return new WebResourceResponse(mime.isEmpty() ? "text/plain" : mime, enc, code,
                    reason(code), out, new ByteArrayInputStream(body));
        } catch (Throwable t) {
            failed.incrementAndGet();
            LogBus.log("INTERCEPT", "ERROR " + t.getClass().getSimpleName() + ": " + t.getMessage());
            return error(502, "intercept failed: " + t);
        } finally {
            if (c != null) c.disconnect();
        }
    }

    private static WebResourceResponse error(int code, String msg) {
        Map<String, String> h = new LinkedHashMap<>();
        h.put("X-Webspike", "intercept-error");
        return new WebResourceResponse("text/plain", "utf-8", code, reason(code), h,
                new ByteArrayInputStream((msg + "\n").getBytes(StandardCharsets.UTF_8)));
    }

    private static byte[] readAll(InputStream in, int limit) throws Exception {
        if (in == null) return new byte[0];
        ByteArrayOutputStream bo = new ByteArrayOutputStream(8192);
        byte[] buf = new byte[8192];
        int r;
        while ((r = in.read(buf)) > 0) {
            bo.write(buf, 0, r);
            if (bo.size() > limit) break;
        }
        in.close();
        return bo.toByteArray();
    }

    private static String reason(int code) {
        switch (code) {
            case 200: return "OK";
            case 201: return "Created";
            case 204: return "No Content";
            case 301: return "Moved Permanently";
            case 302: return "Found";
            case 304: return "Not Modified";
            case 400: return "Bad Request";
            case 401: return "Unauthorized";
            case 403: return "Forbidden";
            case 404: return "Not Found";
            case 405: return "Method Not Allowed";
            case 500: return "Internal Server Error";
            case 502: return "Bad Gateway";
            case 503: return "Service Unavailable";
            default: return "Status " + code;
        }
    }
}
