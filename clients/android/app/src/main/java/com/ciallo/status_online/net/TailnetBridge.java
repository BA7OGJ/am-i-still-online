package com.ciallo.status_online.net;

import android.content.Context;
import android.util.Log;

import com.ciallo.status_online.PresenceApp;
import com.ciallo.status_online.data.Prefs;
import com.presence.tailnet.Tailnet;

import org.json.JSONObject;

import java.io.File;
import java.net.InetSocketAddress;
import java.net.Proxy;

/**
 * 内嵌 tailnet（tsnet）的门面。<b>默认关闭</b>，只有用户设置里启用、并且填了预授权 key
 * 才会真正触碰 {@link Tailnet} —— 这样没启用的人既不会加载 19MB 的 native 库，
 * 也不会多一次启动开销。
 *
 * <p>三条实测结论写在这里，避免以后重新踩：</p>
 * <ol>
 *   <li>{@code Tailnet.start} 是同步的（API 37 上 145~960ms），**必须在后台线程调**；</li>
 *   <li>节点起来 ≠ 能用，要看 status 里的 state 是不是 running；</li>
 *   <li>绝不能用 SOCKS —— Java 会在本地解析域名，MagicDNS 必然失败。这里只给
 *       {@code Proxy.Type.HTTP}，域名由 Go 侧解析。</li>
 * </ol>
 */
public final class TailnetBridge {

    private static final String TAG = "TailnetBridge";
    private static final String STATE_SUBDIR = "tsnet";

    private static volatile boolean starting;
    private static volatile String lastStatus = "";
    private static volatile String lastError = "";

    private TailnetBridge() {
    }

    /** 是否已启用（用户意图），不代表已经连上。 */
    public static boolean enabled(Context context) {
        return new Prefs(context).tailnetEnabled();
    }

    /** 已连上（state == running）。 */
    public static boolean running() {
        try {
            JSONObject status = new JSONObject(lastStatus);
            return "running".equals(status.optString("state"));
        } catch (Exception ignored) {
            return false;
        }
    }

    public static String statusText(Context context) {
        if (!enabled(context)) {
            return "未启用";
        }
        if (starting) {
            return "正在连接…";
        }
        if (!lastStatus.isEmpty()) {
            try {
                JSONObject status = new JSONObject(lastStatus);
                String state = status.optString("state", "");
                String authUrl = status.optString("authURL", "");
                if ("running".equals(state)) {
                    return "已连接";
                }
                if (!authUrl.isEmpty()) {
                    return "等待浏览器授权";
                }
                if ("started".equals(state)) {
                    // 节点起来了但还没登录（key 无效或未授权）。
                    return "已启动 · 未登录";
                }
                if ("error".equals(state)) {
                    String reason = status.optString("error", "");
                    return reason.isEmpty() ? "启动失败" : "启动失败：" + reason;
                }
                return state.isEmpty() ? "未连接" : state;
            } catch (Exception error) {
                return "状态未知";
            }
        }
        return lastError.isEmpty() ? "未连接" : lastError;
    }

    /**
     * 取一个指向回环代理的 {@link Proxy}；没启用或没连上时返回 {@code null}
     * （调用方据此退回直连）。
     */
    public static Proxy proxy(Context context) {
        if (!enabled(context)) {
            return null;
        }
        long port = proxyPortQuietly();
        if (port <= 0) {
            return null;
        }
        return new Proxy(Proxy.Type.HTTP, new InetSocketAddress("127.0.0.1", (int) port));
    }

    /** 代理端口；未启用/没起来时返回 0（不抛异常）。 */
    public static long proxyPortOrZero() {
        return proxyPortQuietly();
    }

    private static long proxyPortQuietly() {
        try {
            return Tailnet.proxyPort();
        } catch (Throwable error) {
            return 0L;
        }
    }

    /**
     * 确保节点已启动。**只能在后台线程调用**（启动是同步的）。
     *
     * @return 状态 JSON；失败时是带 error 字段的 JSON
     */
    public static String ensureStarted(Context context) {
        Prefs prefs = new Prefs(context);
        if (!prefs.tailnetEnabled()) {
            return "{\"state\":\"disabled\"}";
        }
        if (starting) {
            return lastStatus.isEmpty() ? "{\"state\":\"starting\"}" : lastStatus;
        }
        starting = true;
        try {
            File dir = new File(context.getFilesDir(), STATE_SUBDIR);
            if (!dir.exists() && !dir.mkdirs()) {
                lastError = "无法创建状态目录";
                return "{\"state\":\"error\",\"error\":\"" + lastError + "\"}";
            }
            String hostname = prefs.tailnetHostname();
            String authKey = prefs.tailnetAuthKey();
            long began = System.currentTimeMillis();
            String raw = Tailnet.start(dir.getAbsolutePath(), authKey, hostname);
            lastStatus = raw;
            Log.i(TAG, "tsnet start 用时 " + (System.currentTimeMillis() - began) + "ms");
            // 只记录状态字段（state / authURL 是否存在），不打印 nodekey 等内容。
            try {
                JSONObject status = new JSONObject(raw);
                Log.i(TAG, "tsnet state=" + status.optString("state")
                        + " authURL=" + (status.optString("authURL").isEmpty() ? "无" : "有")
                        + " ips=" + status.optString("ips"));
            } catch (Exception ignored) {
                Log.i(TAG, "tsnet 返回的不是 JSON");
            }
            return raw;
        } catch (Throwable error) {
            // native 库加载失败 / 初始化异常都在这里兜住，绝不让它拖垮上报链路。
            lastError = error.getClass().getSimpleName();
            lastStatus = "";
            Log.w(TAG, "tsnet 启动失败：" + error.getClass().getSimpleName());
            return "{\"state\":\"error\",\"error\":\"" + lastError + "\"}";
        } finally {
            starting = false;
        }
    }

    /** 后台启动（供界面调用，不阻塞主线程）。 */
    public static void startAsync(Context context) {
        PresenceApp app = PresenceApp.get(context);
        app.background().execute(() -> ensureStarted(context));
    }

    public static void stop(Context context) {
        try {
            Tailnet.stop();
        } catch (Throwable ignored) {
            // 停不下来也不需要处理；状态目录还在，下次能复用 nodekey。
        }
        lastStatus = "";
        new Prefs(context).setTailnetEnabled(false);
    }

    public static String rawStatus() {
        return lastStatus;
    }
}

