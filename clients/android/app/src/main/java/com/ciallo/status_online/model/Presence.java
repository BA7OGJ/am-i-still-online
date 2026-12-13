package com.ciallo.status_online.model;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/** 公开状态快照（GET /api/v1/public/presence 的白名单子集）。 */
public final class Presence {

    public String label = "";
    public String level = "unknown";
    public String contactHint = "";
    public String tone = "none";
    public boolean privacyMode;
    public long updatedAt;
    public String nickname = "";
    public String avatarText = "";
    public final List<PublicDevice> devices = new ArrayList<>();

    public int onlineCount() {
        int count = 0;
        for (PublicDevice device : devices) {
            if (device.online) {
                count++;
            }
        }
        return count;
    }

    public PublicDevice device(String id) {
        for (PublicDevice device : devices) {
            if (device.id.equals(id)) {
                return device;
            }
        }
        return null;
    }

    public static Presence parse(JSONObject json) {
        Presence presence = new Presence();
        presence.privacyMode = json.optBoolean("privacy_mode", false);
        presence.updatedAt = json.optLong("updated_at", 0L);
        JSONObject profile = json.optJSONObject("profile");
        if (profile != null) {
            presence.nickname = profile.optString("nickname", "");
            presence.avatarText = profile.optString("avatar_text", "");
        }
        JSONObject summary = json.optJSONObject("presence");
        if (summary != null) {
            presence.label = summary.optString("label", "");
            presence.level = summary.optString("level", "unknown");
            presence.contactHint = summary.optString("contact_hint", "");
            presence.tone = summary.optString("tone", "none");
        }
        JSONArray array = json.optJSONArray("devices");
        if (array != null) {
            for (int i = 0; i < array.length(); i++) {
                JSONObject item = array.optJSONObject(i);
                if (item != null) {
                    presence.devices.add(PublicDevice.parse(item));
                }
            }
        }
        return presence;
    }
}
