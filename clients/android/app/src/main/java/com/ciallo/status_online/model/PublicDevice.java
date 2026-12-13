package com.ciallo.status_online.model;

import org.json.JSONObject;

/** 公开页里的一台设备。字段取值全部来自服务端白名单序列化。 */
public final class PublicDevice {

    public String id = "";
    public String name = "";
    public String kind = "other";
    public String platform = "";
    public boolean online;
    public String state = "unknown";
    public String stateLabel = "";
    public String freshness = "unknown";
    public long lastSeenAt;
    public JSONObject fields = new JSONObject();

    public static PublicDevice parse(JSONObject json) {
        PublicDevice device = new PublicDevice();
        device.id = json.optString("id", "");
        device.name = json.optString("display_name", "");
        device.kind = json.optString("kind", "other");
        device.platform = json.optString("platform", "");
        device.online = json.optBoolean("online", false);
        device.state = json.optString("state", "unknown");
        device.stateLabel = json.optString("state_label", "");
        device.freshness = json.optString("freshness", "unknown");
        long lastSeen = json.optLong("last_seen_at", 0L);
        device.lastSeenAt = lastSeen > 0L ? lastSeen * 1000L : 0L;
        JSONObject fields = json.optJSONObject("fields");
        if (fields != null) {
            device.fields = fields;
        }
        return device;
    }

    /** 是否「此刻」在用：唯一允许用琥珀色高亮的那一行。 */
    public boolean isNow() {
        return "active".equals(state) && online;
    }

    public boolean isMuted() {
        return "offline".equals(state) || !online || "unknown".equals(freshness);
    }

    public Integer battery() {
        if (!fields.has("battery_percent")) {
            return null;
        }
        return fields.optInt("battery_percent", -1) >= 0 ? fields.optInt("battery_percent", 0) : null;
    }

    public Boolean charging() {
        return fields.has("charging") ? fields.optBoolean("charging") : null;
    }

    public String network() {
        return fields.optString("network_type", "");
    }

    public Boolean screenOn() {
        return fields.has("screen_on") ? fields.optBoolean("screen_on") : null;
    }

    public Boolean screenLocked() {
        return fields.has("screen_locked") ? fields.optBoolean("screen_locked") : null;
    }

    public Double cpu() {
        return fields.has("cpu_percent") ? fields.optDouble("cpu_percent") : null;
    }

    public Double memory() {
        return fields.has("memory_percent") ? fields.optDouble("memory_percent") : null;
    }

    public Boolean keyboardActive() {
        return fields.has("keyboard_active") ? fields.optBoolean("keyboard_active") : null;
    }

    /**
     * 前台应用的可展示文案：有映射名就显示名字，否则只显示分类；
     * 手机端与公开页都遵守「不发包名原文」的约定。
     */
    public String foregroundLabel() {
        JSONObject foreground = fields.optJSONObject("foreground");
        if (foreground == null) {
            return "";
        }
        String display = foreground.optString("display_name", "");
        if (!display.isEmpty()) {
            return display;
        }
        return categoryLabel(foreground.optString("category", "other"));
    }

    public static String categoryLabel(String category) {
        switch (category) {
            case "work":
                return "工作";
            case "chat":
                return "聊天";
            case "entertainment":
                return "娱乐";
            case "browse":
                return "浏览";
            default:
                return "其他应用";
        }
    }

    public static String kindLabel(String kind) {
        switch (kind) {
            case "phone":
                return "手机";
            case "desktop":
                return "台式机";
            case "laptop":
                return "笔记本";
            case "watch":
                return "手表";
            default:
                return "其他设备";
        }
    }

    public static String networkLabel(String network) {
        switch (network) {
            case "wifi":
                return "Wi-Fi";
            case "wired":
                return "有线";
            case "mobile":
                return "移动网络";
            case "none":
                return "无网络";
            default:
                return "未知网络";
        }
    }
}
