package com.ciallo.status_online.net;

import com.ciallo.status_online.data.Prefs;

import android.util.Log;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;

/**
 * 设备上报通道（四个端点共用一套鉴权头）。
 *
 * <p>约定（docs/clients/android.md §3）：</p>
 * <ul>
 *   <li>{@code Authorization: Bearer pst_...}</li>
 *   <li>{@code X-Timestamp}：与本机时钟偏差对齐后的 Unix 秒</li>
 *   <li>{@code X-Nonce}：16 字节随机数的十六进制，60 秒内不复用</li>
 *   <li>请求体上限 16 KB；超限在本地就拒绝，不发出去</li>
 * </ul>
 */
public final class ApiClient {

    private static final int TIMEOUT_MS = 8000;
    private static final int MAX_BODY_BYTES = 16 * 1024;
    private static final String USER_AGENT = "presence-android/0.1";
    private static final String TAG = "ApiClient";

    private final Prefs prefs;
    private final android.content.Context context;
    private final SecureRandom random = new SecureRandom();

    public ApiClient(Prefs prefs) {
        this(prefs, null);
    }

    public ApiClient(Prefs prefs, android.content.Context context) {
        this.prefs = prefs;
        this.context = context;
    }

    public JSONObject post(String kind, String body) throws ApiException {
        byte[] payload = body.getBytes(StandardCharsets.UTF_8);
        if (payload.length > MAX_BODY_BYTES) {
            throw new ApiException(413, "payload_too_large", "上报请求体超过 16 KB", 0);
        }
        HttpURLConnection connection = null;
        try {
            connection = open("POST", deviceUrl(kind));
            connection.setDoOutput(true);
            connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            try (OutputStream output = connection.getOutputStream()) {
                output.write(payload);
            }
            return read(connection);
        } catch (IOException error) {
            // 只记录异常类型：地址与响应体不进日志（可能含 Token 或隐私字段）。
            Log.w(TAG, "POST " + kind + " 网络失败：" + error.getClass().getSimpleName());
            throw new ApiException(0, "network_error", error.getClass().getSimpleName(), 0);
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
    }

    /**
     * 校时：服务端时间减去本机时间，结果是需要加在本机时钟上的秒数。
     * 首次同步或系统时间变化后调用，避免 X-Timestamp 偏差导致 401。
     */
    public int fetchServerOffset() throws ApiException {
        HttpURLConnection connection = null;
        try {
            connection = open("GET", deviceUrl("server-time"));
            JSONObject body = read(connection);
            long serverTime = body.optLong("server_time", -1L);
            if (serverTime <= 0L) {
                throw new ApiException(0, "bad_response", "校时响应缺少 server_time", 0);
            }
            return (int) (serverTime - System.currentTimeMillis() / 1000L);
        } catch (IOException error) {
            Log.w(TAG, "校时网络失败：" + error.getClass().getSimpleName());
            throw new ApiException(0, "network_error", error.getClass().getSimpleName(), 0);
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
    }

    private String deviceUrl(String suffix) {
        return prefs.baseUrl() + "/api/v1/devices/" + prefs.deviceId() + "/" + suffix;
    }

    private HttpURLConnection open(String method, String url) throws IOException {
        // 启用内嵌 tailnet 时，所有服务端请求走它给的**回环 HTTP 代理**：
        // 域名在 Go 侧解析（MagicDNS 才有效），且不占系统 VPN 槽位。
        // 未启用时 proxy 为 null，走原来的直连，行为完全不变。
        java.net.Proxy proxy = context == null ? null : TailnetBridge.proxy(context);
        HttpURLConnection connection = proxy == null
                ? (HttpURLConnection) new URL(url).openConnection()
                : (HttpURLConnection) new URL(url).openConnection(proxy);
        connection.setRequestMethod(method);
        connection.setConnectTimeout(TIMEOUT_MS);
        connection.setReadTimeout(TIMEOUT_MS);
        connection.setUseCaches(false);
        connection.setRequestProperty("Accept", "application/json");
        connection.setRequestProperty("User-Agent", USER_AGENT);
        connection.setRequestProperty("Authorization", "Bearer " + prefs.token());
        connection.setRequestProperty("X-Timestamp", String.valueOf(nowSeconds()));
        connection.setRequestProperty("X-Nonce", nonce());
        return connection;
    }

    private long nowSeconds() {
        return System.currentTimeMillis() / 1000L + prefs.serverOffset();
    }

    private String nonce() {
        byte[] bytes = new byte[16];
        random.nextBytes(bytes);
        StringBuilder builder = new StringBuilder(32);
        for (byte value : bytes) {
            builder.append(Character.forDigit((value >> 4) & 0xF, 16));
            builder.append(Character.forDigit(value & 0xF, 16));
        }
        return builder.toString();
    }

    private JSONObject read(HttpURLConnection connection) throws IOException, ApiException {
        int status = connection.getResponseCode();
        InputStream stream = status >= 400 ? connection.getErrorStream() : connection.getInputStream();
        String text = readAll(stream);
        if (status >= 200 && status < 300) {
            try {
                JSONObject body = text.isEmpty() ? new JSONObject() : new JSONObject(text);
                long serverTime = body.optLong("server_time", -1L);
                if (serverTime > 0L) {
                    prefs.setServerOffset((int) (serverTime - System.currentTimeMillis() / 1000L));
                }
                return body;
            } catch (Exception error) {
                throw new ApiException(status, "bad_response", "响应不是合法 JSON", 0);
            }
        }
        String code = "";
        String message = "HTTP " + status;
        try {
            JSONObject body = new JSONObject(text);
            JSONObject error = body.optJSONObject("error");
            if (error != null) {
                code = error.optString("code", "");
                message = error.optString("message", message);
            }
        } catch (Exception ignored) {
            // 非 JSON 错误体：保留 HTTP 码即可，不要把响应体写进日志。
        }
        int retryAfter = 0;
        try {
            retryAfter = connection.getHeaderFieldInt("Retry-After", 0);
        } catch (Exception ignored) {
            retryAfter = 0;
        }
        throw new ApiException(status, code, message, retryAfter);
    }

    private static String readAll(InputStream stream) throws IOException {
        if (stream == null) {
            return "";
        }
        try (InputStream input = stream) {
            ByteArrayOutputStream buffer = new ByteArrayOutputStream();
            byte[] chunk = new byte[4096];
            int read;
            while ((read = input.read(chunk)) > 0) {
                buffer.write(chunk, 0, read);
            }
            return new String(buffer.toByteArray(), StandardCharsets.UTF_8);
        }
    }
}
