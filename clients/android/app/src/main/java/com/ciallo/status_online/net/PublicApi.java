package com.ciallo.status_online.net;

import com.ciallo.status_online.data.Prefs;
import com.ciallo.status_online.model.Presence;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/**
 * 公开状态查询：只读、无鉴权，靠 ETag 省流量。
 *
 * <p>和网页端读的是同一个白名单接口（{@code GET /api/v1/public/presence}），
 * 因此 App 里看到的就是访客看到的内容 —— 这正是这台手机的主人想确认的事。</p>
 */
public final class PublicApi {

    private final Prefs prefs;
    private volatile String etag;

    public PublicApi(Prefs prefs) {
        this.prefs = prefs;
    }

    /** @return 最新快照；服务端回 304 时返回 null（沿用上一份） */
    public Presence fetch() throws ApiException {
        if (prefs.baseUrl().isEmpty()) {
            throw new ApiException(0, "not_paired", "还没有配置服务器", 0);
        }
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(
                    prefs.baseUrl() + "/api/v1/public/presence").openConnection();
            connection.setRequestMethod("GET");
            connection.setConnectTimeout(8000);
            connection.setReadTimeout(8000);
            connection.setRequestProperty("Accept", "application/json");
            connection.setRequestProperty("User-Agent", "presence-android/0.1");
            if (etag != null) {
                connection.setRequestProperty("If-None-Match", etag);
            }
            int status = connection.getResponseCode();
            if (status == 304) {
                return null;
            }
            String text = readAll(status >= 400
                    ? connection.getErrorStream() : connection.getInputStream());
            if (status < 200 || status >= 300) {
                throw new ApiException(status, "http_error", "公开状态返回 " + status, 0);
            }
            String newEtag = connection.getHeaderField("ETag");
            if (newEtag != null && !newEtag.isEmpty()) {
                etag = newEtag;
            }
            return Presence.parse(new JSONObject(text));
        } catch (IOException error) {
            throw new ApiException(0, "network_error", error.getClass().getSimpleName(), 0);
        } catch (ApiException error) {
            throw error;
        } catch (Exception error) {
            throw new ApiException(0, "bad_response", "响应解析失败", 0);
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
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
