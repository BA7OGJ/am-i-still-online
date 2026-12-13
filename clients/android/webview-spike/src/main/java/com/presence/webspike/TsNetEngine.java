package com.presence.webspike;

import android.content.Context;
import android.util.Log;

import com.presence.tailnet.Tailnet;

import org.json.JSONObject;

import java.io.File;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * 把 gomobile AAR 里的 tsnet 节点拉起来，并把状态/端口暴露给 UI。
 *
 * 只做三件事：
 *   1. Tailnet.start(filesDir/tsnet, "", "webspike")  —— 没有 authKey，所以会停在
 *      state=started（未登录），代理对任何请求回 503。这正是"请求确实过 Go"的证据。
 *   2. 轮询 Tailnet.status() / Tailnet.proxyPort()，把变化写进日志。
 *   3. 首次成功后把 Go 侧日志尾巴打出来（能看到 proxy: forward / CONNECT 行）。
 */
public final class TsNetEngine {
    private static final AtomicBoolean STARTED = new AtomicBoolean();
    private static volatile int proxyPort;
    private static volatile String statusJson = "";
    private static volatile String summary = "tsnet=starting";
    private static volatile String lastBackend = "";
    private static volatile String lastState = "";
    private static volatile boolean loggedGoTail;

    private TsNetEngine() {
    }

    public static int proxyPort() {
        return proxyPort;
    }

    public static String summary() {
        return summary;
    }

    public static String statusJson() {
        return statusJson;
    }

    public static void startAsync(Context ctx) {
        if (!STARTED.compareAndSet(false, true)) return;
        final Context app = ctx.getApplicationContext();
        Thread t = new Thread(new Runnable() {
            @Override
            public void run() {
                boot(app);
            }
        }, "tsnet-boot");
        t.setDaemon(true);
        t.start();
    }

    private static void boot(Context ctx) {
        File dir = new File(ctx.getFilesDir(), "tsnet");
        try {
            if (!dir.exists() && !dir.mkdirs()) throw new java.io.IOException("mkdir " + dir);
            LogBus.log("TSNET", "load abi=" + android.os.Build.SUPPORTED_ABIS[0]
                    + " uid=" + android.os.Process.myUid() + " dir=" + dir);
            long t0 = System.currentTimeMillis();
            String st = Tailnet.start(dir.getAbsolutePath(), "", "webspike");
            long ms = System.currentTimeMillis() - t0;
            proxyPort = (int) Tailnet.proxyPort();
            statusJson = st;
            LogBus.log("TSNET", "start ms=" + ms + " proxyPort=" + proxyPort + " status=" + st);
            if (proxyPort <= 0) {
                summary = "tsnet=started-but-no-proxy";
                LogBus.log("TSNET", "NO PROXY PORT; go logs=\n" + Tailnet.logs());
            }
        } catch (Throwable t) {
            summary = "tsnet=start-failed";
            LogBus.log("TSNET", "START FAIL " + Log.getStackTraceString(t));
            try {
                LogBus.log("TSNET", "go logs=\n" + Tailnet.logs());
            } catch (Throwable ignored) {
            }
            return;
        }

        while (true) {
            try {
                Thread.sleep(2000);
            } catch (InterruptedException ie) {
                return;
            }
            try {
                if (proxyPort == 0) proxyPort = (int) Tailnet.proxyPort();
                statusJson = Tailnet.status();
                String s = summarize(statusJson, proxyPort);
                summary = s;
                String st = field("state");
                String be = field("backendState");
                if (!st.equals(lastState) || !be.equals(lastBackend)) {
                    lastState = st;
                    lastBackend = be;
                    LogBus.log("TSNET", s);
                }
                if (!loggedGoTail && proxyPort > 0) {
                    loggedGoTail = true;
                    String g = Tailnet.logs();
                    if (g != null && g.length() > 0) {
                        String[] parts = g.split("\n");
                        int from = Math.max(0, parts.length - 12);
                        StringBuilder sb = new StringBuilder();
                        for (int i = from; i < parts.length; i++) sb.append("  go| ").append(parts[i]).append('\n');
                        LogBus.log("TSNET", "go log tail:\n" + sb);
                    }
                }
            } catch (Throwable t) {
                LogBus.log("TSNET", "poll err " + t);
            }
        }
    }

    private static String field(String name) {
        try {
            return new JSONObject(statusJson).optString(name, "");
        } catch (Throwable t) {
            return "";
        }
    }

    private static String summarize(String json, int port) {
        try {
            JSONObject o = new JSONObject(json);
            String state = o.optString("state", "?");
            String backend = o.optString("backendState", "");
            String ips = o.optString("selfIPs", "");
            return "tsnet=" + state
                    + (backend.isEmpty() ? "" : " backend=" + backend)
                    + " proxyPort=" + port
                    + (ips.isEmpty() || ips.equals("[]") ? "" : " selfIPs=" + ips);
        } catch (Throwable t) {
            return "tsnet=? proxyPort=" + port;
        }
    }

    /** 拉一次 Go 侧日志尾巴（供 selftest 取证）。 */
    public static String goLogTail(int n) {
        try {
            String g = Tailnet.logs();
            if (g == null) return "(none)";
            String[] parts = g.split("\n");
            int from = Math.max(0, parts.length - n);
            StringBuilder sb = new StringBuilder();
            for (int i = from; i < parts.length; i++) sb.append("  go| ").append(parts[i]).append('\n');
            return sb.toString();
        } catch (Throwable t) {
            return "(logs failed: " + t + ")";
        }
    }
}
