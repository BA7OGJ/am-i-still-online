package com.ciallo.status_online.net;

import com.ciallo.status_online.data.Prefs;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/**
 * 出口 IP 探测。
 *
 * <p>先问**公共回显服务**：App 连自家服务器时可能走的是回环隧道或 tailnet，
 * 服务端看到的不是真实公网出口，所以用公共回声服务才拿得到"我从哪出去"。
 * 一次探测只请求一个地址，拿到就停（不轮询、不并发），失败才换下一个。</p>
 *
 * <p>隐私边界：请求公共回声服务必然把你的 IP 告诉它 —— 这是这个功能的前提，
 * 所以只在用户开启探测时发；探测结果只在本机展示与本地存储，不进上报体。</p>
 */
public final class ExitIpProbe {

    /**
     * 公共回声服务，按顺序尝试。都是纯文本回 IP，解析最简单、响应最小。
     * 想换源只改这里；也可由管理台设置覆盖（见 {@link #probe(Prefs, String)} 的 fallback）。
     */
    private static final String[] PUBLIC_ECHOES = {
            "https://api.ipify.org",
            "https://icanhazip.com",
            "https://ifconfig.me/ip"
    };

    public static final class Result {
        public final String ip;
        /** 哪一路拿到的：公共回声的域名 / 自定义 / 服务端。 */
        public final String source;
        public final String error;

        Result(String ip, String source, String error) {
            this.ip = ip;
            this.source = source;
            this.error = error;
        }

        public boolean ok() {
            return ip != null && !ip.isEmpty();
        }
    }

    private ExitIpProbe() {
    }

    /**
     * 探测一次出口 IP。
     *
     * @param fallbackProbeUrl 管理台配置的自定义回声地址（可为空）；为空时只用内置公共回声，
     *                         再退到自家服务端的 {@code /whoami}
     */
    public static Result probe(Prefs prefs, String fallbackProbeUrl) {
        if (fallbackProbeUrl != null && !fallbackProbeUrl.trim().isEmpty()) {
            Result custom = fetch(fallbackProbeUrl.trim(), "自定义");
            if (custom.ok()) {
                return custom;
            }
        }
        for (String echo : PUBLIC_ECHOES) {
            Result result = fetch(echo, hostOf(echo));
            if (result.ok()) {
                return result;
            }
        }
        // 最后才问自家服务端：它可能只看到回环/tailnet 地址，但至少能证明链路通。
        String base = prefs.baseUrl();
        if (!base.isEmpty()) {
            return fetch(base + "/api/v1/public/whoami", "服务端");
        }
        return new Result(null, "", "探测失败");
    }

    private static String hostOf(String url) {
        try {
            String host = new URL(url).getHost();
            return host == null ? url : host;
        } catch (Exception error) {
            return url;
        }
    }

    private static Result fetch(String url, String source) {
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(url).openConnection();
            connection.setRequestMethod("GET");
            connection.setConnectTimeout(5000);
            connection.setReadTimeout(5000);
            connection.setUseCaches(false);
            connection.setRequestProperty("Accept", "text/plain, application/json");
            connection.setRequestProperty("User-Agent", "presence-android/0.1");
            int status = connection.getResponseCode();
            if (status < 200 || status >= 300) {
                return new Result(null, source, "HTTP " + status);
            }
            String text = readAll(connection.getInputStream()).trim();
            String ip = text;
            if (text.startsWith("{")) {
                // /whoami 返回 {"ok":true,"ip":"..."}；某些回声服务也回 JSON。
                ip = new JSONObject(text).optString("ip", null);
            }
            if (ip == null || ip.isEmpty() || "null".equals(ip)) {
                return new Result(null, source, "响应里没有 IP");
            }
            if (!com.ciallo.status_online.collect.NetworkMonitor.looksLikeIp(ip)) {
                return new Result(null, source, "响应不是 IP");
            }
            return new Result(ip.trim(), source, "");
        } catch (Exception error) {
            return new Result(null, source, error.getClass().getSimpleName());
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
    }

    private static String readAll(InputStream stream) throws Exception {
        if (stream == null) {
            return "";
        }
        try (InputStream input = stream) {
            ByteArrayOutputStream buffer = new ByteArrayOutputStream();
            byte[] chunk = new byte[2048];
            int read;
            // 回声服务只回几十字节；加个上限，避免被塞大响应。
            while ((read = input.read(chunk)) > 0 && buffer.size() < 8192) {
                buffer.write(chunk, 0, read);
            }
            return new String(buffer.toByteArray(), StandardCharsets.UTF_8);
        }
    }
}
