package com.ciallo.status_online.data;

import android.content.Context;
import android.content.SharedPreferences;

/**
 * 本地配置（DataStore 语义，但用 SharedPreferences 实现，键名与 docs/clients/android.md §7 对齐）。
 *
 * <p>Token **不在**这里：它加密后单独存一条 blob（见 {@link TokenCipher}），
 * 任何界面、日志、崩溃上报都读不到明文。</p>
 */
public final class Prefs {

    private static final String FILE = "presence";
    private static final String KEY_BASE_URL = "server.base_url";
    private static final String KEY_PUBLIC_URL = "web.public_url";
    private static final String KEY_DEVICE_ID = "server.device_id";
    private static final String KEY_THEME = "ui.theme";
    private static final String KEY_NET_NOTIFY = "net.notify";
    private static final String KEY_IP_PROBE_MODE = "net.ip_probe_mode";
    private static final String KEY_IP_PROBE_MINUTES = "net.ip_probe_minutes";
    private static final String KEY_LAST_EXIT_IP = "net.last_exit_ip";
    private static final String KEY_LAST_TRANSPORT = "net.last_transport";
    private static final String KEY_TAILNET_ENABLED = "tailnet.enabled";
    private static final String KEY_TAILNET_AUTHKEY = "tailnet.authkey";
    private static final String KEY_TAILNET_HOSTNAME = "tailnet.hostname";
    private static final String KEY_BACKDROP_KIND = "ui.backdrop_kind";
    private static final String KEY_BACKDROP_SOLID = "ui.backdrop_solid";
    private static final String KEY_BACKDROP_PHOTO = "ui.backdrop_photo";
    private static final String KEY_BACKDROP_DARK = "ui.backdrop_dark";
    private static final String KEY_DEVICE_NAME = "server.device_name";
    private static final String KEY_PAUSED = "reporting.paused";
    private static final String KEY_FOREGROUND = "modules.foreground";
    private static final String KEY_LAST_INPUT = "modules.last_input";
    private static final String KEY_SERVER_OFFSET = "server.offset_seconds";
    private static final String KEY_LAST_SYNC = "sync.last_at";
    private static final String KEY_LAST_RESULT = "sync.last_result";
    private static final String KEY_NEEDS_REPAIR = "sync.needs_repair";
    private static final String KEY_TOKEN = "auth.token_blob";

    private final Context context;
    private final SharedPreferences prefs;

    public Prefs(Context context) {
        this.context = context.getApplicationContext();
        this.prefs = this.context.getSharedPreferences(FILE, Context.MODE_PRIVATE);
    }

    public String baseUrl() {
        return normalizeBase(prefs.getString(KEY_BASE_URL, ""));
    }

    /** 访客看到的公开页地址；没单独配过就退回 API 同源地址。 */
    public String publicUrl() {
        String configured = normalizeBase(prefs.getString(KEY_PUBLIC_URL, ""));
        return configured.isEmpty() ? baseUrl() : configured;
    }

    public String configuredPublicUrl() {
        return normalizeBase(prefs.getString(KEY_PUBLIC_URL, ""));
    }

    public String deviceId() {
        return prefs.getString(KEY_DEVICE_ID, "");
    }

    public String deviceName() {
        String name = prefs.getString(KEY_DEVICE_NAME, "");
        return name.isEmpty() ? "手机" : name;
    }

    public String token() {
        return TokenCipher.read(context, prefs);
    }

    public boolean paired() {
        String token = token();
        return !baseUrl().isEmpty() && !deviceId().isEmpty() && token != null && !token.isEmpty();
    }

    public void savePairing(String baseUrl, String publicUrl, String deviceId, String deviceName,
                            String token) {
        prefs.edit()
                .putString(KEY_BASE_URL, normalizeBase(baseUrl))
                .putString(KEY_PUBLIC_URL, normalizeBase(publicUrl))
                .putString(KEY_DEVICE_ID, deviceId)
                .putString(KEY_DEVICE_NAME, deviceName == null ? "" : deviceName)
                .putBoolean(KEY_NEEDS_REPAIR, false)
                .apply();
        TokenCipher.write(context, prefs, token);
    }

    public void clearPairing() {
        prefs.edit()
                .remove(KEY_BASE_URL)
                .remove(KEY_PUBLIC_URL)
                .remove(KEY_DEVICE_ID)
                .remove(KEY_DEVICE_NAME)
                .remove(KEY_TOKEN)
                .putLong(KEY_SERVER_OFFSET, 0L)
                .putBoolean(KEY_NEEDS_REPAIR, false)
                .apply();
        TokenCipher.clear(context);
    }

    public boolean paused() {
        return prefs.getBoolean(KEY_PAUSED, false);
    }

    public void setPaused(boolean paused) {
        prefs.edit().putBoolean(KEY_PAUSED, paused).apply();
    }

    /** 主题 id：amber（默认）/ midnight / bluepink。未知值一律退回默认。 */
    public String theme() {
        String value = prefs.getString(KEY_THEME, "amber");
        if ("midnight".equals(value) || "bluepink".equals(value)) {
            return value;
        }
        return "amber";
    }

    public void setTheme(String id) {
        prefs.edit().putString(KEY_THEME, id).apply();
    }

    // ---------------------------------------------------------------- 网络变化提醒

    public boolean networkNotify() {
        return prefs.getBoolean(KEY_NET_NOTIFY, true);
    }

    public void setNetworkNotify(boolean enabled) {
        prefs.edit().putBoolean(KEY_NET_NOTIFY, enabled).apply();
    }

    /** 出口 IP 探测方式：off（不探测）/ change（仅网络变化时）/ interval（定时 + 变化）。 */
    public String exitIpProbeMode() {
        String value = prefs.getString(KEY_IP_PROBE_MODE, "change");
        if ("off".equals(value) || "interval".equals(value)) {
            return value;
        }
        return "change";
    }

    public void setExitIpProbeMode(String mode) {
        prefs.edit().putString(KEY_IP_PROBE_MODE, mode).apply();
    }

    /** 定时探测的间隔（分钟），只在 interval 模式下生效。 */
    public int exitIpProbeMinutes() {
        int value = prefs.getInt(KEY_IP_PROBE_MINUTES, 15);
        return value < 1 ? 15 : Math.min(value, 720);
    }

    public void setExitIpProbeMinutes(int minutes) {
        prefs.edit().putInt(KEY_IP_PROBE_MINUTES, Math.max(1, Math.min(minutes, 720))).apply();
    }

    public String lastExitIp() {
        return prefs.getString(KEY_LAST_EXIT_IP, "");
    }

    public void setLastExitIp(String ip) {
        prefs.edit().putString(KEY_LAST_EXIT_IP, ip == null ? "" : ip).apply();
    }

    /** 上一次看到的传输类型，用来判断「Wi-Fi → 移动数据」这类切换。 */
    public String lastTransport() {
        return prefs.getString(KEY_LAST_TRANSPORT, "");
    }

    public void setLastTransport(String transport) {
        prefs.edit().putString(KEY_LAST_TRANSPORT, transport == null ? "" : transport).apply();
    }

    // ---------------------------------------------------------------- 背景

    public String backdropKind() {
        String value = prefs.getString(KEY_BACKDROP_KIND, "atmosphere");
        if ("photo".equals(value) || "solid".equals(value)) {
            return value;
        }
        return "atmosphere";
    }

    public void setBackdropKind(String kind) {
        prefs.edit().putString(KEY_BACKDROP_KIND, kind == null ? "atmosphere" : kind).apply();
    }

    public String backdropSolid() {
        return prefs.getString(KEY_BACKDROP_SOLID, "slate");
    }

    public void setBackdropSolid(String id) {
        prefs.edit().putString(KEY_BACKDROP_SOLID, id == null ? "slate" : id).apply();
    }

    public String backdropPhoto() {
        return prefs.getString(KEY_BACKDROP_PHOTO, "");
    }

    public void setBackdropPhoto(String path) {
        prefs.edit().putString(KEY_BACKDROP_PHOTO, path == null ? "" : path).apply();
    }

    /** 图片背景是否偏暗（保存时算一次，避免每次绘制都算）。 */
    public boolean backdropDark() {
        return prefs.getBoolean(KEY_BACKDROP_DARK, false);
    }

    public void setBackdropDark(boolean dark) {
        prefs.edit().putBoolean(KEY_BACKDROP_DARK, dark).apply();
    }

    // ---------------------------------------------------------------- 内嵌 tailnet

    public boolean tailnetEnabled() {
        return prefs.getBoolean(KEY_TAILNET_ENABLED, false);
    }

    public void setTailnetEnabled(boolean enabled) {
        prefs.edit().putBoolean(KEY_TAILNET_ENABLED, enabled).apply();
    }

    /**
     * 预授权 key。用与服务器令牌同一套 Keystore 加密后再落盘，
     * 界面上永远只显示「已安全保存」。
     */
    public String tailnetAuthKey() {
        String plain = TokenCipher.read(context, prefs, KEY_TAILNET_AUTHKEY);
        return plain == null ? "" : plain;
    }

    public void setTailnetAuthKey(String key) {
        if (key == null || key.isEmpty()) {
            prefs.edit().remove(KEY_TAILNET_AUTHKEY).apply();
            return;
        }
        TokenCipher.write(context, prefs, KEY_TAILNET_AUTHKEY, key.trim());
    }

    public boolean hasTailnetAuthKey() {
        return !prefs.getString(KEY_TAILNET_AUTHKEY, "").isEmpty();
    }

    /** 在 tailnet 里显示的设备名；空则用系统默认。 */
    public String tailnetHostname() {
        String value = prefs.getString(KEY_TAILNET_HOSTNAME, "");
        return value.isEmpty() ? "presence-android" : value;
    }

    public void setTailnetHostname(String hostname) {
        prefs.edit().putString(KEY_TAILNET_HOSTNAME, hostname == null ? "" : hostname.trim()).apply();
    }

    public boolean collectForeground() {
        return prefs.getBoolean(KEY_FOREGROUND, false);
    }

    public void setCollectForeground(boolean enabled) {
        prefs.edit().putBoolean(KEY_FOREGROUND, enabled).apply();
    }

    public boolean collectLastInput() {
        return prefs.getBoolean(KEY_LAST_INPUT, false);
    }

    public void setCollectLastInput(boolean enabled) {
        prefs.edit().putBoolean(KEY_LAST_INPUT, enabled).apply();
    }

    public int serverOffset() {
        return prefs.getInt(KEY_SERVER_OFFSET, 0);
    }

    public void setServerOffset(int offsetSeconds) {
        prefs.edit().putInt(KEY_SERVER_OFFSET, offsetSeconds).apply();
    }

    public long lastSyncAt() {
        return prefs.getLong(KEY_LAST_SYNC, 0L);
    }

    public void setLastSyncAt(long atMillis) {
        prefs.edit().putLong(KEY_LAST_SYNC, atMillis).apply();
    }

    public String lastResult() {
        return prefs.getString(KEY_LAST_RESULT, "");
    }

    public void setLastResult(String result) {
        prefs.edit().putString(KEY_LAST_RESULT, result).apply();
    }

    public boolean needsRepair() {
        return prefs.getBoolean(KEY_NEEDS_REPAIR, false);
    }

    public void setNeedsRepair(boolean needsRepair) {
        prefs.edit().putBoolean(KEY_NEEDS_REPAIR, needsRepair).apply();
    }

    /**
     * 规范化服务端地址：去掉尾部斜杠与误粘贴的 `/api/v1`，只保留 scheme://host[:port]。
     * 客户端自己去拼 `/api/v1/...`，这样管理台给的地址与网页地址都能直接用。
     */
    public static String normalizeBase(String raw) {
        if (raw == null) {
            return "";
        }
        String value = raw.trim();
        while (value.endsWith("/")) {
            value = value.substring(0, value.length() - 1);
        }
        if (value.endsWith("/api/v1")) {
            value = value.substring(0, value.length() - "/api/v1".length());
        }
        while (value.endsWith("/")) {
            value = value.substring(0, value.length() - 1);
        }
        return value;
    }
}



