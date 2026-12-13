package com.ciallo.status_online.net;

import com.ciallo.status_online.data.Prefs;

import java.net.HttpURLConnection;
import java.net.URL;

/**
 * 服务器连通性探测：给「概览」页一个能自己刷新、能说出为什么不通的状态。
 *
 * <p>只打 {@code /healthz}（公开、无鉴权、不带 Token），拿往返耗时当延迟。
 * 刻意不用上报端点：那会写库、会消耗 nonce、还会被限流 —— 探测就应该便宜。</p>
 */
public final class ServerProbe {

    public static final class Result {
        public final boolean ok;
        public final int latencyMs;
        public final String detail;
        public final long atMillis;

        Result(boolean ok, int latencyMs, String detail, long atMillis) {
            this.ok = ok;
            this.latencyMs = latencyMs;
            this.detail = detail;
            this.atMillis = atMillis;
        }
    }

    private ServerProbe() {
    }

    public static Result probe(Prefs prefs) {
        long started = System.currentTimeMillis();
        if (prefs.baseUrl().isEmpty()) {
            return new Result(false, -1, "还没有配置服务器", started);
        }
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(prefs.baseUrl() + "/healthz").openConnection();
            connection.setRequestMethod("GET");
            connection.setConnectTimeout(4000);
            connection.setReadTimeout(4000);
            connection.setUseCaches(false);
            int status = connection.getResponseCode();
            int latency = (int) (System.currentTimeMillis() - started);
            if (status >= 200 && status < 300) {
                return new Result(true, latency, "正常", System.currentTimeMillis());
            }
            return new Result(false, latency, "服务器返回 " + status, System.currentTimeMillis());
        } catch (Exception error) {
            // 只留异常类型：地址与响应体不进日志、不上界面（可能含内网信息）。
            return new Result(false, -1, "连不上（" + error.getClass().getSimpleName() + "）",
                    System.currentTimeMillis());
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
    }
}
