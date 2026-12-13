package com.presence.app;

import android.content.Context;
import android.util.Log;

import com.presence.tailnet.Tailnet;

import org.json.JSONObject;

import java.io.File;
import java.net.InetSocketAddress;
import java.net.Proxy;
import java.net.URL;
import java.net.URLConnection;

/**
 * App 侧唯一需要新增的类：把 gomobile AAR 包成「一个 Proxy + 一个状态机」。
 *
 * 设计要点（都是本 spike 实测踩出来的）：
 *  1. Tailnet.start() 是**同步**的（实测 Android API 37 上 145~960ms），
 *     会建 netstack + magicsock，但不等登录完成。所以可以放心在后台线程调。
 *  2. 节点起来 ≠ 能用。必须等 Status().state == "running" 才有数据面；
 *     没登录时 backendState 是 NeedsLogin，此时 Tailnet 会把代理请求快速
 *     失败成 HTTP 503，而不是挂住（我们在 Go 侧做了这个门控）。
 *  3. 千万不要用 Proxy.Type.SOCKS —— Java 会在本地解析域名，
 *     MagicDNS 名字必然 UnknownHostException。见 go/proxy.go 顶部注释。
 *  4. 明文 http:// 会在 targetSdk>=28 上被平台的 cleartext 策略拦掉
 *     （即使走代理也一样），所以上报地址应该是 https://。
 *  5. 进程被杀后 tsnet 状态还在 filesDir 里，下次 Start 会复用 nodekey，
 *     不需要重新登录。所以 dir 必须用 filesDir，不要用 cacheDir。
 */
public final class PresenceTailnet {

    private static final String TAG = "PresenceTailnet";

    /** 节点状态目录。放在 filesDir 下，随 App 卸载一起清掉；不要用 cacheDir（会被系统回收）。 */
    private static final String STATE_SUBDIR = "tsnet";

    /** 门面单例。 */
    private static volatile Proxy sProxy;

    private PresenceTailnet() {
    }

    /**
     * 幂等启动。建议在 Application.onCreate 或上报线程第一次用到时调用
     * （必须在**非主线程**，见下面 sample）。
     *
     * @param authKey tailnet 预授权 key（tskey-auth-...）。为空则走交互式登录，
     *                拿状态里的 authURL 让用户去浏览器批准。
     * @return 原始状态 JSON；失败返回错误描述。
     */
    public static synchronized String ensureStarted(Context ctx, String authKey, String hostname) {
        if (sProxy != null) {
            return Tailnet.status();
        }
        File dir = new File(ctx.getFilesDir(), STATE_SUBDIR);
        // Go 侧也会 MkdirAll，这里建一次只是为了早失败。
        if (!dir.exists() && !dir.mkdirs()) {
            return "{\"state\":\"error\",\"lastError\":\"cannot create " + dir + "\"}";
        }
        try {
            String st = Tailnet.start(dir.getAbsolutePath(), authKey, hostname);
            long port = Tailnet.proxyPort();
            if (port > 0) {
                // 关键：Type.HTTP，不是 SOCKS。
                sProxy = new Proxy(Proxy.Type.HTTP, new InetSocketAddress("127.0.0.1", (int) port));
            }
            Log.i(TAG, "started port=" + port + " status=" + st);
            return st;
        } catch (Exception e) {
            Log.e(TAG, "start failed", e);
            return "{\"state\":\"error\",\"lastError\":\"" + e.getMessage() + "\"}";
        }
    }

    /** 当前是否已有可用的数据面。上报器在发请求前判断它，避免无意义的 503。 */
    public static boolean isRunning() {
        try {
            return "running".equals(new JSONObject(Tailnet.status()).optString("state"));
        } catch (Exception e) {
            return false;
        }
    }

    /** 交互式登录链接；已登录或还没要登录时返回 null。 */
    public static String authUrl() {
        try {
            String u = new JSONObject(Tailnet.status()).optString("authURL", "");
            return u.isEmpty() ? null : u;
        } catch (Exception e) {
            return null;
        }
    }

    /** 拿到要传给 HttpURLConnection.openConnection() 的代理；未启动返回 null。 */
    public static Proxy proxy() {
        return sProxy;
    }

    /**
     * 给已有上报器用的最小改法：把原来的 conn = (HttpURLConnection) url.openConnection()
     * 换成这一行。
     */
    public static URLConnection open(URL url, int connectTimeoutMs, int readTimeoutMs)
            throws Exception {
        Proxy p = sProxy;
        URLConnection c = (p == null) ? url.openConnection() : url.openConnection(p);
        c.setConnectTimeout(connectTimeoutMs);
        c.setReadTimeout(readTimeoutMs);
        return c;
    }

    /** 退出时（或用户关掉"内嵌 tailnet"开关时）调用。可重复调用。 */
    public static synchronized void shutdown() {
        sProxy = null;
        try {
            Tailnet.stop();
        } catch (Exception e) {
            Log.w(TAG, "stop", e);
        }
    }

    /* ------------------------------------------------------------------
     * 典型调用顺序：

       // 1) 后台线程
       new Thread(() -> {
           PresenceTailnet.ensureStarted(ctx, BuildConfig.TS_AUTHKEY, "presence-" + deviceId);
           // 2) 轮询到 running，最长等 ~30s；没 authKey 的话这里会一直 false，
           //    同时 PresenceTailnet.authUrl() 会给出一条登录链接。
           for (int i = 0; i < 60 && !PresenceTailnet.isRunning(); i++) {
               try { Thread.sleep(500); } catch (InterruptedException ignored) {}
           }
           // 3) 之后每次上报都走代理，主机名由 Go 侧 MagicDNS 解析
           HttpURLConnection c = (HttpURLConnection)
               PresenceTailnet.open(new URL("https://presence-server/api/report"), 15000, 20000);
           c.getResponseCode();
       }).start();

     * 需要额外声明的 manifest 项：
     *   <uses-permission android:name="android.permission.INTERNET"/>          （通常已有）
     *   <uses-permission android:name="android.permission.ACCESS_NETWORK_STATE"/> （建议）
     * 不需要 VpnService、不需要任何 VPN 权限、不会触发系统 VPN 图标。
     * ------------------------------------------------------------------ */
}
