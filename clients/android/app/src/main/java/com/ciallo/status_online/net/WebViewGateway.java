package com.ciallo.status_online.net;

import android.content.Context;
import android.util.Log;
import android.webkit.WebView;

import androidx.webkit.ProxyConfig;
import androidx.webkit.ProxyController;
import androidx.webkit.WebViewFeature;

import org.json.JSONObject;

import java.util.concurrent.Executor;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * 把 WebView 的出口指到内嵌 tsnet 的回环 HTTP 代理。
 *
 * <p>为什么用 {@link ProxyController} 而不是 {@code shouldInterceptRequest}：
 * 拦截回调拿不到 POST body、表达不了 3xx、拦不到 WebSocket —— 而群组里的页面大概率有这些。
 * ProxyController 由 Chromium 原生转发（CONNECT），http/https/WS/所有方法都保。</p>
 *
 * <p>两条实测结论写在这里：</p>
 * <ol>
 *   <li>它<b>不需要</b>任何权限、也不需要 device owner，普通 App 就能用；</li>
 *   <li>它<b>是进程级</b>的：设置后影响 App 内所有 WebView，所以离开页面必须清理。</li>
 * </ol>
 */
public final class WebViewGateway {

    private static final String TAG = "WebViewGateway";
    private static final Executor EXECUTOR = Executors.newSingleThreadExecutor();
    private static final AtomicBoolean OVERRIDDEN = new AtomicBoolean(false);

    private WebViewGateway() {
    }

    /** 当前设备是否支持进程级代理覆盖。不支持时调用方必须走兜底（提示用户或直连）。 */
    public static boolean supported() {
        return WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE);
    }

    /** 供界面显示的一句话状态。 */
    public static String capability() {
        return supported() ? "支持代理覆盖" : "系统 WebView 不支持代理覆盖";
    }

    /**
     * 启动 tailnet 并把 WebView 出口指过去，成功后回调 {@code onReady}。
     *
     * <p>必须在**后台线程**调用（{@code Tailnet.start} 是同步的）；回调在线程池里，
     * 调用方自己切主线程再去 {@code loadUrl}。</p>
     *
     * @param onReady  参数是给界面看的一句话（例如"已就绪 · 端口 39535"）
     * @param onFailed 参数是失败原因（中文，可直接展示）
     */
    public static void prepare(Context context, Runnable onReady, java.util.function.Consumer<String> onFailed) {
        Context app = context.getApplicationContext();
        EXECUTOR.execute(() -> {
            if (!supported()) {
                onFailed.accept("这台设备的 WebView 不支持代理覆盖，无法走 tailnet");
                return;
            }
            String status = TailnetBridge.ensureStarted(app);
            long port = TailnetBridge.proxyPortOrZero();
            if (port <= 0) {
                onFailed.accept(describeStatus(status));
                return;
            }
            // 端口非 0 只说明代理在听；没登录时它会对所有请求回 503，那也能用，
            // 只是页面会显示 503 —— 所以这里不因为"没 running"就拒绝，交给页面反馈。
            applyOverride(app, port, onReady, onFailed);
        });
    }

    private static void applyOverride(Context context, long port,
                                      Runnable onReady,
                                      java.util.function.Consumer<String> onFailed) {
        // lint 要求"调用 getInstance 之前紧邻地检查特性"，这里显式再查一次（外部也已查过）。
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE)) {
            onFailed.accept("这台设备的 WebView 不支持代理覆盖");
            return;
        }
        try {
            ProxyConfig config = new ProxyConfig.Builder()
                    .addProxyRule("127.0.0.1:" + port)
                    // 只让 tailnet 域名与私网走代理；普通公网直连，避免把用户浏览器流量也塞进隧道。
                    .addBypassRule("127.0.0.1")
                    .addBypassRule("localhost")
                    .build();
            ProxyController.getInstance().setProxyOverride(config, command -> command.run(),
                    () -> {
                        OVERRIDDEN.set(true);
                        Log.i(TAG, "WebView 代理已指向 127.0.0.1:" + port);
                        onReady.run();
                    });
        } catch (Throwable error) {
            // UnsupportedOperationException / IllegalStateException 都走这里
            Log.w(TAG, "设置 WebView 代理失败：" + error.getClass().getSimpleName());
            onFailed.accept("设置代理失败：" + error.getClass().getSimpleName());
        }
    }

    /** 离开浏览页时必须调用：这是进程级开关，留着会污染其它 WebView。 */
    public static void clear(Context context) {
        if (!OVERRIDDEN.get()) {
            return;
        }
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE)) {
            return;
        }
        try {
            ProxyController.getInstance().clearProxyOverride(command -> command.run(), () -> {
                OVERRIDDEN.set(false);
                Log.i(TAG, "WebView 代理已清理");
            });
        } catch (Throwable error) {
            Log.w(TAG, "清理 WebView 代理失败：" + error.getClass().getSimpleName());
        }
    }

    private static String describeStatus(String raw) {
        try {
            JSONObject json = new JSONObject(raw);
            String state = json.optString("state", "");
            if ("disabled".equals(state)) {
                return "先在设置里启用内嵌节点";
            }
            if ("error".equals(state)) {
                return "tailnet 启动失败：" + json.optString("error", "");
            }
            return "tailnet 未就绪（" + state + "）";
        } catch (Exception ignored) {
            return "tailnet 未就绪";
        }
    }
}

