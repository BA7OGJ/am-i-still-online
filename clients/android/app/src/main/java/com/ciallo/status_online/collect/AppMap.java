package com.ciallo.status_online.collect;

import android.content.Context;
import android.util.Log;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Iterator;
import java.util.Map;

/**
 * 包名 → 展示名 + 分类 的本地映射（docs/clients/android.md §5.2）。
 *
 * <p>隐私关键：上报只发 {@code category} 与映射后的 {@code display_name}，
 * **包名原文永远不出设备**。不在映射表里的应用只报 {@code category=other}。</p>
 */
public final class AppMap {

    public static final class Entry {
        public final String display;
        public final String category;

        Entry(String display, String category) {
            this.display = display;
            this.category = category;
        }
    }

    private static final String TAG = "AppMap";

    private final Map<String, Entry> apps = new HashMap<>();
    private boolean showUnmappedName;

    private AppMap() {
    }

    public static AppMap load(Context context) {
        AppMap map = new AppMap();
        try (InputStream input = context.getAssets().open("app_map.json")) {
            ByteArrayOutputStream buffer = new ByteArrayOutputStream();
            byte[] chunk = new byte[4096];
            int read;
            while ((read = input.read(chunk)) > 0) {
                buffer.write(chunk, 0, read);
            }
            JSONObject root = new JSONObject(new String(buffer.toByteArray(), StandardCharsets.UTF_8));
            map.showUnmappedName = root.optBoolean("show_unmapped_name", false);
            JSONObject apps = root.optJSONObject("apps");
            if (apps != null) {
                Iterator<String> keys = apps.keys();
                while (keys.hasNext()) {
                    String packageName = keys.next();
                    JSONObject item = apps.optJSONObject(packageName);
                    if (item == null) {
                        continue;
                    }
                    String display = item.optString("display", "");
                    String category = item.optString("category", "other");
                    map.apps.put(packageName, new Entry(display, category));
                }
            }
        } catch (Exception error) {
            Log.w(TAG, "映射表加载失败，全部按未映射处理：" + error.getClass().getSimpleName());
        }
        return map;
    }

    public Entry lookup(String packageName) {
        return apps.get(packageName);
    }

    public boolean showUnmappedName() {
        return showUnmappedName;
    }
}
