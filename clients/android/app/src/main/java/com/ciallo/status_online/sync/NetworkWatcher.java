package com.ciallo.status_online.sync;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.Network;

import com.ciallo.status_online.PresenceApp;

/**
 * 网络恢复即补传：默认网络可用时请求一次同步。
 *
 * <p>加 15 秒节流，避免在弱网里反复触发；应用存活期间注册，不需要注销。</p>
 */
public final class NetworkWatcher {

    private static final long THROTTLE_MS = 15_000L;
    private static long lastRequestAt;

    private NetworkWatcher() {
    }

    public static void register(Context context) {
        ConnectivityManager manager =
                (ConnectivityManager) context.getSystemService(Context.CONNECTIVITY_SERVICE);
        if (manager == null) {
            return;
        }
        try {
            manager.registerDefaultNetworkCallback(new ConnectivityManager.NetworkCallback() {
                @Override
                public void onAvailable(Network network) {
                    long now = System.currentTimeMillis();
                    if (now - lastRequestAt < THROTTLE_MS) {
                        return;
                    }
                    lastRequestAt = now;
                    PresenceApp.get(context).reporter().requestSync("network");
                }
            });
        } catch (RuntimeException error) {
            // 某些定制系统会限制网络回调注册；忽略即可，周期任务仍然有效。
        }
    }
}
