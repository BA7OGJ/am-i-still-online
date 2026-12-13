package com.ciallo.status_online.collect;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.LinkProperties;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.Build;
import android.net.wifi.WifiInfo;
import android.net.wifi.WifiManager;
import android.telephony.CellSignalStrength;
import android.telephony.SignalStrength;

import java.util.List;
import android.telephony.TelephonyManager;
import android.util.Log;

/**
 * 网络状态与信号强度采集。
 *
 * <p><b>隐私边界</b>：只取「传输类型 + 信号强度」，绝不读 SSID / BSSID / 基站标识。
 * 基站 ID（CellIdentity）等价于粗定位，属于项目红线，这里一律不碰 —— 所以也不需要
 * 定位权限。</p>
 *
 * <p><b>权限边界</b>：信号强度通过 {@link NetworkCapabilities#getSignalStrength()}（API 29+）
 * 读取当前活动网络，只需要 {@code ACCESS_NETWORK_STATE}；蜂窝再补一次
 * {@link TelephonyManager#getSignalStrength()}，它在部分机型/版本上会抛
 * {@code SecurityException}，那时就如实返回"不可用"，不降级成编造值。</p>
 */
public final class NetworkMonitor {

    private static final String TAG = "NetworkMonitor";

    /** 传输类型：wifi / cellular / ethernet / none / unknown。 */
    public static final class Snapshot {
        public String transport = "unknown";
        /** 0~4 的等级；-1 表示系统没给。 */
        public int level = -1;
        /** dBm；-1000 表示系统没给。 */
        public int dbm = -1000;
        /** 蜂窝专用：系统是否允许读取（区分"没信号"和"没权限"）。 */
        public boolean cellularReadable;
        /** Wi-Fi 是否已关联（不要求它是默认网络）。 */
        public boolean wifiAssociated;
        /** Wi-Fi 的 dBm；-1000 表示系统没给。 */
        public int wifiDbm = -1000;
        /** Wi-Fi 等级 0~4；-1 表示没给。 */
        public int wifiLevel = -1;
        public String detail = "";

        public boolean hasSignal() {
            return level >= 0 || dbm > -1000;
        }
    }

    private NetworkMonitor() {
    }

    /** 当前传输类型（不需要任何危险权限）。 */
    public static String currentTransport(Context context) {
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
        return caps == null ? "unknown" : transportOf(caps);
    }

    public static String transportOf(NetworkCapabilities caps) {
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

    /**
     * 读当前活动网络的信号强度。
     *
     * <p>Wi-Fi：{@link NetworkCapabilities#getSignalStrength()} 直接给 0~4 的等级，
     * 只需要 {@code ACCESS_NETWORK_STATE}，不需要定位权限 —— 这是本项目能接受的那条路。</p>
     *
     * <p>蜂窝：先试同一来源；拿不到再用 {@link TelephonyManager#getSignalStrength()}
     * 取等级与 dBm。它在部分机型/版本上会抛 {@code SecurityException}（需要
     * READ_PHONE_STATE），这时如实返回"系统限制读取"，不申请权限绕过。</p>
     */
    public static Snapshot readSignal(Context context) {
        Snapshot snapshot = new Snapshot();
        snapshot.transport = currentTransport(context);
        if ("none".equals(snapshot.transport) || "unknown".equals(snapshot.transport)) {
            return snapshot;
        }
        ConnectivityManager manager =
                (ConnectivityManager) context.getSystemService(Context.CONNECTIVITY_SERVICE);
        Network network = manager == null ? null : manager.getActiveNetwork();
        NetworkCapabilities caps =
                network == null || manager == null ? null : manager.getNetworkCapabilities(network);
        if (caps != null) {
            try {
                int level = caps.getSignalStrength();
                if (level >= 0 && level <= 4) {
                    snapshot.level = level;
                }
            } catch (RuntimeException error) {
                Log.w(TAG, "NetworkCapabilities.getSignalStrength 失败："
                        + error.getClass().getSimpleName());
            }
        }
        if ("cellular".equals(snapshot.transport) && snapshot.dbm <= -1000) {
            applyTelephony(context, snapshot);
        }
        // Wi-Fi 是默认网络时，即使拿不到 dBm（Android 16 无定位权限会抛 SecurityException），
        // NetworkCapabilities 仍会给出 0~4 的等级 —— 有等级就照样显示，只是不显示 dBm。
        if ("wifi".equals(snapshot.transport) && snapshot.level >= 0) {
            snapshot.wifiAssociated = true;
            snapshot.wifiLevel = Math.max(snapshot.wifiLevel, snapshot.level);
        }
        // Wi-Fi 单独采一次：它可能已关联但不是默认网络（例如这个 AP 没有上行），
        // 那种情况下 getActiveNetwork() 看到的是蜂窝，不该因此丢掉 Wi-Fi 的信号。
        applyWifi(context, snapshot);
        return snapshot;
    }

    /**
     * 读已关联 Wi-Fi 的 RSSI。
     *
     * <p>这是本机唯一"可能被系统拒绝"的读取：Android 12 起 {@code getConnectionInfo()} 已废弃，
     * SSID/BSSID 需要定位权限。我们**不读 SSID**，只取 dBm，并且用 try/catch 兜住
     * {@code SecurityException} —— 拿不到就保持 -1000，界面显示"不可用"，绝不申请定位权限。</p>
     */
    private static void applyWifi(Context context, Snapshot snapshot) {
        WifiManager manager = (WifiManager) context.getApplicationContext()
                .getSystemService(Context.WIFI_SERVICE);
        if (manager == null) {
            return;
        }
        try {
            WifiInfo info = manager.getConnectionInfo();
            if (info == null) {
                return;
            }
            int rssi = info.getRssi();
            // -127 / 0 表示未关联或系统脱敏。
            if (rssi < 0 && rssi > -127) {
                snapshot.wifiAssociated = true;
                snapshot.wifiDbm = rssi;
                snapshot.wifiLevel = WifiManager.calculateSignalLevel(rssi, 5) - 1;
                if ("wifi".equals(snapshot.transport) && snapshot.dbm <= -1000) {
                    snapshot.dbm = rssi;
                    snapshot.level = Math.max(snapshot.level, snapshot.wifiLevel);
                }
            }
        } catch (SecurityException error) {
            // 没有定位权限时的正常结果：不重试、不引导授权。
            Log.i(TAG, "Wi-Fi RSSI 被系统拒绝：" + error.getClass().getSimpleName());
        } catch (RuntimeException error) {
            Log.w(TAG, "读 Wi-Fi 信号失败：" + error.getClass().getSimpleName());
        }
    }

    private static void applyTelephony(Context context, Snapshot snapshot) {
        TelephonyManager telephony =
                (TelephonyManager) context.getSystemService(Context.TELEPHONY_SERVICE);
        if (telephony == null) {
            snapshot.detail = "无 TelephonyManager";
            return;
        }
        try {
            SignalStrength strength = telephony.getSignalStrength();
            if (strength == null) {
                snapshot.detail = "系统未返回信号";
                return;
            }
            snapshot.cellularReadable = true;
            int level = strength.getLevel();
            if (level >= 0 && level <= 4) {
                snapshot.level = Math.max(snapshot.level, level);
            }
            List<CellSignalStrength> cells = strength.getCellSignalStrengths();
            if (cells != null) {
                for (CellSignalStrength cell : cells) {
                    if (cell == null) {
                        continue;
                    }
                    int dbm = cell.getDbm();
                    if (dbm > -1000 && dbm < 0) {
                        snapshot.dbm = dbm;
                        break;
                    }
                }
            }
        } catch (SecurityException error) {
            // 没有 READ_PHONE_STATE/定位权限时的正常结果：如实说不可用，不申请权限绕过。
            snapshot.cellularReadable = false;
            snapshot.detail = "系统限制读取";
            Log.i(TAG, "蜂窝信号被系统拒绝：" + error.getClass().getSimpleName());
        } catch (RuntimeException error) {
            snapshot.detail = error.getClass().getSimpleName();
            Log.w(TAG, "读蜂窝信号失败：" + error.getClass().getSimpleName());
        }
    }
    /** 给界面用的等级文案。 */
    public static String levelLabel(int level) {
        switch (level) {
            case 0:
                return "很弱";
            case 1:
                return "弱";
            case 2:
                return "中";
            case 3:
                return "强";
            case 4:
                return "很强";
            default:
                return "不可用";
        }
    }

    /** 传输类型的中文名。 */
    public static String transportLabel(String transport) {
        switch (transport) {
            case "wifi":
                return "Wi-Fi";
            case "cellular":
                return "移动数据";
            case "ethernet":
                return "有线";
            case "none":
                return "无网络";
            default:
                return "其它网络";
        }
    }

    /** 出口 IPv4 是否可展示（只做结构判断，不做地理/归属解析）。 */
    public static boolean looksLikeIp(String value) {
        if (value == null) {
            return false;
        }
        String trimmed = value.trim();
        if (trimmed.isEmpty() || trimmed.length() > 45) {
            return false;
        }
        return trimmed.matches("[0-9a-fA-F.:]+");
    }

    /** 供 LinkProperties 调试用（当前未使用，保留扩展点）。 */
    static String describe(LinkProperties properties) {
        return properties == null ? "" : properties.toString();
    }
}





