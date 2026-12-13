package com.ciallo.status_online.sync;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.util.Log;

import com.ciallo.status_online.PresenceApp;
import com.ciallo.status_online.collect.NetworkMonitor;
import com.ciallo.status_online.notify.NetworkNotifier;
import com.ciallo.status_online.data.Prefs;
import com.ciallo.status_online.data.Store;
import com.ciallo.status_online.net.ExitIpProbe;

/**
 * 网络变化识别 + 出口 IP 探测 + 通知。
 *
 * <p>一次「变化」的处理顺序：认传输类型 → 和上次比较（不同才算变化）→ 落本地事件 →
 * 采一条信号 → 按设置决定是否探出口 IP（探测到不同才提醒）→ 弹通知。</p>
 *
 * <p>线程：{@link ConnectivityManager.NetworkCallback} 的回调在系统线程，数据库与网络都在
 * 这里同步做（都是短操作），不碰主线程。</p>
 */
public final class NetworkWatch {

    private static final String TAG = "NetworkWatch";
    /** 定时探测模式的节流：进程内记录上次探测时间。 */
    private static volatile long lastIntervalProbeAt;

    private NetworkWatch() {
    }

    public static void start(Context context) {
        ConnectivityManager manager =
                (ConnectivityManager) context.getSystemService(Context.CONNECTIVITY_SERVICE);
        if (manager == null) {
            return;
        }
        try {
            manager.registerDefaultNetworkCallback(new ConnectivityManager.NetworkCallback() {
                @Override
                public void onCapabilitiesChanged(Network network, NetworkCapabilities caps) {
                    handle(context.getApplicationContext(), transportOf(caps));
                }

                @Override
                public void onLost(Network network) {
                    handle(context.getApplicationContext(), "none");
                }
            });
        } catch (RuntimeException error) {
            // 个别定制系统限制注册；忽略即可，周期任务仍会采样。
            Log.w(TAG, "注册网络回调失败：" + error.getClass().getSimpleName());
        }
    }

    private static String transportOf(NetworkCapabilities caps) {
        if (caps == null) {
            return "unknown";
        }
        if (caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) {
            return "wifi";
        }
        if (caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)) {
            return "cellular";
        }
        if (caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)) {
            return "ethernet";
        }
        return "other";
    }

    /** 网络（或能力）变化时的统一入口；同一传输类型重复回调会被去重。 */
    public static void handle(Context context, String transport) {
        PresenceApp app = PresenceApp.get(context);
        Prefs prefs = app.prefs();
        Store store = app.store();
        String previous = prefs.lastTransport();
        prefs.setLastTransport(transport);

        long now = System.currentTimeMillis();
        boolean changed = !transport.equals(previous) && !"unknown".equals(transport);

        // 每次回调都采一条信号（表内有 60 秒节流），但只有变化才记事件。
        NetworkMonitor.Snapshot signal = NetworkMonitor.readSignal(context);
        if (signal.hasSignal() || signal.level >= 0) {
            store.addRssiSample(now, transport, signal.level, signal.dbm);
        }
        if (!changed) {
            return;
        }

        String exitIp = maybeProbeExitIp(context, prefs, true, false);
        store.addNetEvent(now, transport, exitIp);

        if (prefs.networkNotify()) {
            notifyTransport(context, prefs, previous, transport, exitIp);
        }
        // 网络变了，把队列里的东西推一次（复用原有的补传逻辑）。
        app.reporter().requestSync("network-change");
    }

    /** 周期任务里调用：interval 模式到点了就探一次出口 IP。 */
    public static void onPeriodicTick(Context context) {
        PresenceApp app = PresenceApp.get(context);
        Prefs prefs = app.prefs();
        if (!"interval".equals(prefs.exitIpProbeMode())) {
            return;
        }
        long intervalMs = prefs.exitIpProbeMinutes() * 60_000L;
        long now = System.currentTimeMillis();
        if (lastIntervalProbeAt != 0 && now - lastIntervalProbeAt < intervalMs) {
            return;
        }
        lastIntervalProbeAt = now;
        maybeProbeExitIp(context, prefs, false, false);
    }

    /**
     * 按设置探测出口 IP；变了就记一条事件并（可选）提醒。
     *
     * @param fromChange true 表示这次是网络变化触发的（change 模式下才允许）
     * @return 本次探测到的 IP；未探测或失败时返回 null
     */
    private static String maybeProbeExitIp(Context context, Prefs prefs, boolean fromChange,
                                                 boolean force) {
        String mode = prefs.exitIpProbeMode();
        // 手动"立即探测"要无视设置里的模式（否则在「仅变化时」下点它什么都不发生）。
        if ("off".equals(mode) && !force) {
            return null;
        }
        if (force) {
            mode = "forced";
        }
        if (force) {
            // 手动探测不参与 interval 的节奏
        } else if (fromChange && "interval".equals(mode)) {
            // 定时模式也关心变化，但不去打断 interval 的节奏
            lastIntervalProbeAt = System.currentTimeMillis();
        }
        if (!force && !fromChange && !"interval".equals(mode)) {
            return null;
        }
        PresenceApp app = PresenceApp.get(context);
        ExitIpProbe.Result result = ExitIpProbe.probe(prefs, app.probeUrl());
        if (!result.ok()) {
            return null;
        }
        String previous = prefs.lastExitIp();
        prefs.setLastExitIp(result.ip);
        if (previous == null || previous.isEmpty()) {
            return result.ip;
        }
        if (!previous.equals(result.ip)) {
            app.store().addNetEvent(System.currentTimeMillis(),
                    NetworkMonitor.currentTransport(context), result.ip);
            if (prefs.networkNotify()) {
                NetworkNotifier.notifyChange(context, "出口 IP 已变化",
                        "从 " + previous + " 变为 " + result.ip);
            }
        }
        return result.ip;
    }

    private static void notifyTransport(Context context, Prefs prefs, String previous,
                                        String current, String exitIp) {
        String title;
        if ("wifi".equals(current)) {
            title = "已连接到 Wi-Fi";
        } else if ("cellular".equals(current)) {
            title = "已切换到移动数据";
        } else if ("ethernet".equals(current)) {
            title = "已连接到有线网络";
        } else if ("none".equals(current)) {
            title = "网络已断开";
        } else {
            title = "网络已变化";
        }
        StringBuilder body = new StringBuilder();
        if (!previous.isEmpty() && !previous.equals(current)) {
            body.append("从 ").append(NetworkMonitor.transportLabel(previous))
                    .append(" 切到 ").append(NetworkMonitor.transportLabel(current));
        } else {
            body.append(NetworkMonitor.transportLabel(current));
        }
        if (exitIp != null && !exitIp.isEmpty()) {
            body.append(" · 出口 ").append(exitIp);
        }
        NetworkNotifier.notifyChange(context, title, body.toString());
    }


    /** 立刻探一次出口 IP（本机页的「立即探测」按钮用）。 */
    public static void probeNow(Context context) {
        PresenceApp app = PresenceApp.get(context);
        app.background().execute(() -> maybeProbeExitIp(context, app.prefs(), false, true));
    }
}




