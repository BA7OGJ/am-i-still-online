package com.ciallo.status_online.collect;

import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.BatteryManager;
import android.os.PowerManager;

/**
 * 必报字段的采集（电量 / 充电 / 网络类型 / 屏幕点亮）。
 *
 * <p>全部是系统公开 API，不需要危险权限；拿不到的字段返回 {@code -1} / {@code unknown}，
 * 由上报层决定丢弃还是发 null —— 绝不编造（agent.md §6.3）。</p>
 */
public final class Collector {

    public static final class Snapshot {
        public int batteryPercent = -1;
        public boolean charging;
        public boolean screenOn;
        public String networkType = "unknown";
    }

    private Collector() {
    }

    public static Snapshot read(Context context) {
        Snapshot snapshot = new Snapshot();
        snapshot.batteryPercent = readBatteryPercent(context);
        snapshot.charging = readCharging(context);
        snapshot.screenOn = isScreenOn(context);
        snapshot.networkType = readNetworkType(context);
        return snapshot;
    }

    public static boolean isScreenOn(Context context) {
        PowerManager power = (PowerManager) context.getSystemService(Context.POWER_SERVICE);
        return power != null && power.isInteractive();
    }

    /**
     * 是否存在**已连接**的网络（不要求系统把它标记成「可访问互联网」）。
     *
     * <p>为什么不能只看 {@code NET_CAPABILITY_INTERNET}：模拟器、内网服务、`adb reverse`
     * 这类路径上系统经常给出 `PARTIAL_CONNECTIVITY`（能力标记不完整但目标完全可达）。
     * 用它当发送闸门会误判成「没网」，把已经能发出去的数据压在队列里。</p>
     */
    public static boolean hasAnyNetwork(Context context) {
        ConnectivityManager manager =
                (ConnectivityManager) context.getSystemService(Context.CONNECTIVITY_SERVICE);
        if (manager == null) {
            return false;
        }
        Network network = manager.getActiveNetwork();
        return network != null && manager.getNetworkCapabilities(network) != null;
    }

    /**
     * 系统是否认为当前网络确实能上网（`NET_CAPABILITY_VALIDATED`）。
     * 只用于把失败原因说清楚，不用于决定发不发。
     */
    public static boolean networkValidated(Context context) {
        ConnectivityManager manager =
                (ConnectivityManager) context.getSystemService(Context.CONNECTIVITY_SERVICE);
        if (manager == null) {
            return false;
        }
        Network network = manager.getActiveNetwork();
        if (network == null) {
            return false;
        }
        NetworkCapabilities caps = manager.getNetworkCapabilities(network);
        return caps != null && caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED);
    }

    private static Intent batteryIntent(Context context) {
        return context.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
    }

    private static int readBatteryPercent(Context context) {
        Intent intent = batteryIntent(context);
        if (intent != null) {
            int level = intent.getIntExtra(BatteryManager.EXTRA_LEVEL, -1);
            int scale = intent.getIntExtra(BatteryManager.EXTRA_SCALE, 100);
            if (level >= 0 && scale > 0) {
                return Math.round(level * 100f / scale);
            }
        }
        BatteryManager manager = (BatteryManager) context.getSystemService(Context.BATTERY_SERVICE);
        if (manager != null) {
            int capacity = manager.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY);
            if (capacity >= 0 && capacity <= 100) {
                return capacity;
            }
        }
        return -1;
    }

    private static boolean readCharging(Context context) {
        Intent intent = batteryIntent(context);
        if (intent == null) {
            return false;
        }
        int status = intent.getIntExtra(BatteryManager.EXTRA_STATUS, BatteryManager.BATTERY_STATUS_UNKNOWN);
        return status == BatteryManager.BATTERY_STATUS_CHARGING
                || status == BatteryManager.BATTERY_STATUS_FULL;
    }

    private static String readNetworkType(Context context) {
        ConnectivityManager manager =
                (ConnectivityManager) context.getSystemService(Context.CONNECTIVITY_SERVICE);
        if (manager == null) {
            return "unknown";
        }
        Network network = manager.getActiveNetwork();
        if (network == null) {
            return "none";
        }
        NetworkCapabilities caps = manager.getNetworkCapabilities(network);
        if (caps == null) {
            return "unknown";
        }
        if (caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) {
            return "wifi";
        }
        if (caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)) {
            return "mobile";
        }
        if (caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)) {
            return "wired";
        }
        return "unknown";
    }
}
