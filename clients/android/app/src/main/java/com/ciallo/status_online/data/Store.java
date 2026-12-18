package com.ciallo.status_online.data;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;

import java.util.ArrayList;
import java.util.List;

/**
 * 本地库：先写队列再上传（docs/clients/android.md §6）。
 *
 * <p>三张表：</p>
 * <ul>
 *   <li>{@code queue} 待上报项（心跳 / 字段 / 离线），按 seq 顺序补传；</li>
 *   <li>{@code report_log} 最近上报结果，只留 200 条给界面展示；</li>
 *   <li>{@code screen_events} 亮屏/灭屏事件，用来画「今日活动」时间带。</li>
 * </ul>
 *
 * <p>所有方法都是同步的，调用方负责放到后台线程（{@code Reporter} / {@code PresenceApp.io()}）。</p>
 */
public final class Store extends SQLiteOpenHelper {

    public static final String KIND_HEARTBEAT = "heartbeat";
    public static final String KIND_FIELDS = "fields";
    public static final String KIND_OFFLINE = "offline";

    private static final String DB_NAME = "presence_local.db";
    /** v2：battery_samples；v3：net_events / rssi_samples（网络变化与信号，纯本地）。 */
    private static final int DB_VERSION = 3;
    private static final String KEY_SEQ = "seq";

    public static final class Item {
        public final long id;
        public final String kind;
        public final long seq;
        public final String body;
        public final long observedAt;

        Item(long id, String kind, long seq, String body, long observedAt) {
            this.id = id;
            this.kind = kind;
            this.seq = seq;
            this.body = body;
            this.observedAt = observedAt;
        }
    }

    public static final class Log {
        public final long at;
        public final String kind;
        public final boolean ok;
        public final String detail;

        Log(long at, String kind, boolean ok, String detail) {
            this.at = at;
            this.kind = kind;
            this.ok = ok;
            this.detail = detail;
        }
    }

    public Store(Context context) {
        super(context, DB_NAME, null, DB_VERSION);
    }

    @Override
    public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE meta (key TEXT PRIMARY KEY NOT NULL, value TEXT NOT NULL)");
        db.execSQL("CREATE TABLE queue ("
                + "id INTEGER PRIMARY KEY AUTOINCREMENT,"
                + "kind TEXT NOT NULL,"
                + "seq INTEGER NOT NULL,"
                + "body TEXT NOT NULL,"
                + "observed_at INTEGER NOT NULL,"
                + "created_at INTEGER NOT NULL,"
                + "attempts INTEGER NOT NULL DEFAULT 0)");
        db.execSQL("CREATE TABLE report_log ("
                + "id INTEGER PRIMARY KEY AUTOINCREMENT,"
                + "at INTEGER NOT NULL,"
                + "kind TEXT NOT NULL,"
                + "ok INTEGER NOT NULL,"
                + "detail TEXT)");
        db.execSQL("CREATE TABLE screen_events ("
                + "id INTEGER PRIMARY KEY AUTOINCREMENT,"
                + "at INTEGER NOT NULL,"
                + "screen_on INTEGER NOT NULL)");
        db.execSQL("CREATE INDEX idx_screen_at ON screen_events(at)");
        db.execSQL("CREATE TABLE battery_samples ("
                + "id INTEGER PRIMARY KEY AUTOINCREMENT,"
                + "at INTEGER NOT NULL,"
                + "percent INTEGER NOT NULL,"
                + "charging INTEGER NOT NULL)");
        db.execSQL("CREATE INDEX idx_battery_at ON battery_samples(at)");
        createNetworkTables(db);
    }

    @Override
    public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
        // 只做增量：不删表、不重建，避免白丢本机队列。
        if (oldVersion < 2) {
            db.execSQL("CREATE TABLE IF NOT EXISTS battery_samples ("
                    + "id INTEGER PRIMARY KEY AUTOINCREMENT,"
                    + "at INTEGER NOT NULL,"
                    + "percent INTEGER NOT NULL,"
                    + "charging INTEGER NOT NULL)");
            db.execSQL("CREATE INDEX IF NOT EXISTS idx_battery_at ON battery_samples(at)");
        }
        if (oldVersion < 3) {
            createNetworkTables(db);
        }
    }

    private void createNetworkTables(SQLiteDatabase db) {
        // 网络变化事件：只记传输类型与时间，不记 SSID/BSSID（隐私红线）。
        db.execSQL("CREATE TABLE IF NOT EXISTS net_events ("
                + "id INTEGER PRIMARY KEY AUTOINCREMENT,"
                + "at INTEGER NOT NULL,"
                + "transport TEXT NOT NULL,"
                + "exit_ip TEXT)");
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_net_events_at ON net_events(at)");
        // 信号采样：level(0~4) 与 dBm，用 -1000 表示"系统没给"。
        db.execSQL("CREATE TABLE IF NOT EXISTS rssi_samples ("
                + "id INTEGER PRIMARY KEY AUTOINCREMENT,"
                + "at INTEGER NOT NULL,"
                + "transport TEXT NOT NULL,"
                + "level INTEGER NOT NULL,"
                + "dbm INTEGER NOT NULL)");
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_rssi_at ON rssi_samples(at)");
    }

    // ---------------------------------------------------------------- seq

    /** 取下一个全局单调递增 seq（心跳 / 字段 / 离线共享同一条序列）。 */
    public synchronized long nextSeq() {
        SQLiteDatabase db = getWritableDatabase();
        db.beginTransaction();
        try {
            long current = 0L;
            try (Cursor cursor = db.rawQuery("SELECT value FROM meta WHERE key = ?",
                    new String[] {KEY_SEQ})) {
                if (cursor.moveToFirst()) {
                    current = Long.parseLong(cursor.getString(0));
                }
            }
            long next = current + 1;
            ContentValues values = new ContentValues();
            values.put("key", KEY_SEQ);
            values.put("value", String.valueOf(next));
            db.insertWithOnConflict("meta", null, values, SQLiteDatabase.CONFLICT_REPLACE);
            db.setTransactionSuccessful();
            return next;
        } finally {
            db.endTransaction();
        }
    }

    // ---------------------------------------------------------------- 队列

    public synchronized void enqueue(String kind, long seq, String body, long observedAt) {
        ContentValues values = new ContentValues();
        values.put("kind", kind);
        values.put("seq", seq);
        values.put("body", body);
        values.put("observed_at", observedAt);
        values.put("created_at", System.currentTimeMillis());
        getWritableDatabase().insert("queue", null, values);
    }

    public synchronized List<Item> pending(int limit) {
        List<Item> items = new ArrayList<>();
        try (Cursor cursor = getReadableDatabase().rawQuery(
                "SELECT id, kind, seq, body, observed_at FROM queue ORDER BY seq ASC LIMIT ?",
                new String[] {String.valueOf(limit)})) {
            while (cursor.moveToNext()) {
                items.add(new Item(cursor.getLong(0), cursor.getString(1), cursor.getLong(2),
                        cursor.getString(3), cursor.getLong(4)));
            }
        }
        return items;
    }

    public synchronized void delete(long id) {
        getWritableDatabase().delete("queue", "id = ?", new String[] {String.valueOf(id)});
    }

    public synchronized void bumpAttempts(long id) {
        getWritableDatabase().execSQL(
                "UPDATE queue SET attempts = attempts + 1 WHERE id = ?",
                new Object[] {id});
    }

    /** 队列上限：溢出时先丢最旧的心跳，保证离线事件与最新字段不被挤掉。 */
    public synchronized void pruneQueue(int maxItems) {
        SQLiteDatabase db = getWritableDatabase();
        try (Cursor cursor = db.rawQuery("SELECT COUNT(*) FROM queue", null)) {
            if (!cursor.moveToFirst() || cursor.getLong(0) <= maxItems) {
                return;
            }
        }
        db.execSQL("DELETE FROM queue WHERE id IN ("
                + "SELECT id FROM queue WHERE kind = 'heartbeat' ORDER BY seq ASC LIMIT 200)");
        db.execSQL("DELETE FROM queue WHERE id IN ("
                + "SELECT id FROM queue WHERE id NOT IN ("
                + "SELECT id FROM queue ORDER BY seq DESC LIMIT " + maxItems + "))");
    }

    public synchronized int queueCount() {
        try (Cursor cursor = getReadableDatabase().rawQuery("SELECT COUNT(*) FROM queue", null)) {
            return cursor.moveToFirst() ? cursor.getInt(0) : 0;
        }
    }

    // ---------------------------------------------------------------- 日志

    public synchronized void log(long at, String kind, boolean ok, String detail) {
        ContentValues values = new ContentValues();
        values.put("at", at);
        values.put("kind", kind);
        values.put("ok", ok ? 1 : 0);
        values.put("detail", detail == null ? "" : detail);
        getWritableDatabase().insert("report_log", null, values);
        getWritableDatabase().execSQL(
                "DELETE FROM report_log WHERE id NOT IN ("
                        + "SELECT id FROM report_log ORDER BY id DESC LIMIT 200)");
    }

    public synchronized List<Log> recentLogs(int limit) {
        List<Log> logs = new ArrayList<>();
        try (Cursor cursor = getReadableDatabase().rawQuery(
                "SELECT at, kind, ok, detail FROM report_log ORDER BY id DESC LIMIT ?",
                new String[] {String.valueOf(limit)})) {
            while (cursor.moveToNext()) {
                logs.add(new Log(cursor.getLong(0), cursor.getString(1),
                        cursor.getInt(2) == 1, cursor.getString(3)));
            }
        }
        return logs;
    }

    /** 今日（本地 0 点起）成功上报的条数，用于统计瓦片。 */
    public synchronized int uploadsToday(long dayStartMillis) {
        try (Cursor cursor = getReadableDatabase().rawQuery(
                "SELECT COUNT(*) FROM report_log WHERE ok = 1 AND at >= ?",
                new String[] {String.valueOf(dayStartMillis)})) {
            return cursor.moveToFirst() ? cursor.getInt(0) : 0;
        }
    }

    // ---------------------------------------------------------------- 电量采样

    public static final class BatterySample {
        public final long at;
        public final int percent;
        public final boolean charging;

        BatterySample(long at, int percent, boolean charging) {
            this.at = at;
            this.percent = percent;
            this.charging = charging;
        }
    }

    /**
     * 记一条电量采样。
     *
     * <p>节流 60 秒：周期任务是 15 分钟一次，但亮屏/充电事件也会触发上报，
     * 不节流的话同一次插拔能写进好几条，曲线会抖成一团。</p>
     */
    public synchronized void addBatterySample(long atMillis, int percent, boolean charging) {
        if (percent < 0 || percent > 100) {
            return;
        }
        try (Cursor cursor = getReadableDatabase().rawQuery(
                "SELECT at FROM battery_samples ORDER BY at DESC LIMIT 1", null)) {
            if (cursor.moveToFirst() && atMillis - cursor.getLong(0) < 60_000L) {
                // 同一分钟内的多次采样只更新状态，不新增点。
                ContentValues values = new ContentValues();
                values.put("percent", percent);
                values.put("charging", charging ? 1 : 0);
                getWritableDatabase().update("battery_samples", values, "at = ("
                                + "SELECT at FROM battery_samples ORDER BY at DESC LIMIT 1)",
                        null);
                return;
            }
        }
        ContentValues values = new ContentValues();
        values.put("at", atMillis);
        values.put("percent", percent);
        values.put("charging", charging ? 1 : 0);
        getWritableDatabase().insert("battery_samples", null, values);
        getWritableDatabase().execSQL("DELETE FROM battery_samples WHERE at < ?",
                new Object[] {atMillis - 7L * 24 * 3600 * 1000});
    }

    /** 取窗口内的电量采样，按时间升序。 */
    public synchronized List<BatterySample> batterySamples(long fromMillis) {
        List<BatterySample> samples = new ArrayList<>();
        try (Cursor cursor = getReadableDatabase().rawQuery(
                "SELECT at, percent, charging FROM battery_samples WHERE at >= ? ORDER BY at ASC",
                new String[] {String.valueOf(fromMillis)})) {
            while (cursor.moveToNext()) {
                samples.add(new BatterySample(cursor.getLong(0), cursor.getInt(1),
                        cursor.getInt(2) == 1));
            }
        }
        return samples;
    }

    // ---------------------------------------------------------------- 网络事件与信号

    public static final class NetEvent {
        public final long at;
        public final String transport;
        public final String exitIp;

        NetEvent(long at, String transport, String exitIp) {
            this.at = at;
            this.transport = transport;
            this.exitIp = exitIp;
        }
    }

    public static final class RssiSample {
        public final long at;
        public final String transport;
        public final int level;
        public final int dbm;

        RssiSample(long at, String transport, int level, int dbm) {
            this.at = at;
            this.transport = transport;
            this.level = level;
            this.dbm = dbm;
        }
    }

    /** 记一次网络变化（传输类型）；出口 IP 变化时由调用方再更新最后一条。 */
    public synchronized long addNetEvent(long atMillis, String transport, String exitIp) {
        ContentValues values = new ContentValues();
        values.put("at", atMillis);
        values.put("transport", transport == null ? "unknown" : transport);
        values.put("exit_ip", exitIp);
        long id = getWritableDatabase().insert("net_events", null, values);
        getWritableDatabase().execSQL("DELETE FROM net_events WHERE at < ?",
                new Object[] {atMillis - 7L * 24 * 3600 * 1000});
        return id;
    }

    public synchronized List<NetEvent> netEvents(int limit) {
        List<NetEvent> events = new ArrayList<>();
        try (Cursor cursor = getReadableDatabase().rawQuery(
                "SELECT at, transport, exit_ip FROM net_events ORDER BY at DESC LIMIT ?",
                new String[] {String.valueOf(limit)})) {
            while (cursor.moveToNext()) {
                events.add(new NetEvent(cursor.getLong(0), cursor.getString(1),
                        cursor.isNull(2) ? null : cursor.getString(2)));
            }
        }
        return events;
    }

    /** 最近一条出口 IP（用于判断是否变化）。 */
    public synchronized String lastExitIp() {
        try (Cursor cursor = getReadableDatabase().rawQuery(
                "SELECT exit_ip FROM net_events WHERE exit_ip IS NOT NULL "
                        + "ORDER BY at DESC LIMIT 1", null)) {
            return cursor.moveToFirst() ? cursor.getString(0) : null;
        }
    }

    /** 信号采样；同一传输类型 60 秒内只留一条，避免刷屏与写放大。 */
    public synchronized void addRssiSample(long atMillis, String transport, int level, int dbm) {
        try (Cursor cursor = getReadableDatabase().rawQuery(
                "SELECT at FROM rssi_samples WHERE transport = ? ORDER BY at DESC LIMIT 1",
                new String[] {transport})) {
            if (cursor.moveToFirst() && atMillis - cursor.getLong(0) < 60_000L) {
                ContentValues values = new ContentValues();
                values.put("level", level);
                values.put("dbm", dbm);
                getWritableDatabase().update("rssi_samples", values,
                        "transport = ? AND at = (SELECT MAX(at) FROM rssi_samples WHERE transport = ?)",
                        new String[] {transport, transport});
                return;
            }
        }
        ContentValues values = new ContentValues();
        values.put("at", atMillis);
        values.put("transport", transport);
        values.put("level", level);
        values.put("dbm", dbm);
        getWritableDatabase().insert("rssi_samples", null, values);
        getWritableDatabase().execSQL("DELETE FROM rssi_samples WHERE at < ?",
                new Object[] {atMillis - 3L * 24 * 3600 * 1000});
    }

    public synchronized List<RssiSample> rssiSamples(String transport, long fromMillis) {
        List<RssiSample> samples = new ArrayList<>();
        try (Cursor cursor = getReadableDatabase().rawQuery(
                "SELECT at, transport, level, dbm FROM rssi_samples "
                        + "WHERE transport = ? AND at >= ? ORDER BY at ASC",
                new String[] {transport, String.valueOf(fromMillis)})) {
            while (cursor.moveToNext()) {
                samples.add(new RssiSample(cursor.getLong(0), cursor.getString(1),
                        cursor.getInt(2), cursor.getInt(3)));
            }
        }
        return samples;
    }

    /** 「清除网络缓存」：只清网络相关的两张表，不动上报队列与电量历史。 */
    public synchronized void clearNetworkData() {
        SQLiteDatabase db = getWritableDatabase();
        db.delete("net_events", null, null);
        db.delete("rssi_samples", null, null);
    }

    public synchronized int networkRowCount() {
        try (Cursor cursor = getReadableDatabase().rawQuery(
                "SELECT (SELECT COUNT(*) FROM net_events) + (SELECT COUNT(*) FROM rssi_samples)",
                null)) {
            return cursor.moveToFirst() ? cursor.getInt(0) : 0;
        }
    }

    // ---------------------------------------------------------------- 亮屏事件

    public synchronized void addScreenEvent(long atMillis, boolean screenOn) {
        ContentValues values = new ContentValues();
        values.put("at", atMillis);
        values.put("screen_on", screenOn ? 1 : 0);
        getWritableDatabase().insert("screen_events", null, values);
        getWritableDatabase().execSQL(
                "DELETE FROM screen_events WHERE at < ?",
                new Object[] {System.currentTimeMillis() - 7L * 24 * 3600 * 1000});
    }

    /**
     * 把亮屏事件折成区间。
     *
     * @return 每项 {开始毫秒, 结束毫秒}
     */
    public synchronized List<long[]> screenSpans(long fromMillis, long toMillis, boolean currentlyOn) {
        List<long[]> spans = new ArrayList<>();
        Long open = null;
        long lastOn = 0L;
        // 窗口之前最后一次事件决定起点是否已经亮着。
        try (Cursor cursor = getReadableDatabase().rawQuery(
                "SELECT screen_on, at FROM screen_events WHERE at < ? ORDER BY at DESC LIMIT 1",
                new String[] {String.valueOf(fromMillis)})) {
            if (cursor.moveToFirst() && cursor.getInt(0) == 1) {
                open = fromMillis;
                lastOn = fromMillis;
            }
        }
        try (Cursor cursor = getReadableDatabase().rawQuery(
                "SELECT at, screen_on FROM screen_events WHERE at >= ? AND at <= ? ORDER BY at ASC",
                new String[] {String.valueOf(fromMillis), String.valueOf(toMillis)})) {
            while (cursor.moveToNext()) {
                long at = cursor.getLong(0);
                boolean on = cursor.getInt(1) == 1;
                if (on) {
                    if (open == null) {
                        open = at;
                    }
                    lastOn = at;
                } else if (open != null) {
                    spans.add(new long[] {open, at});
                    open = null;
                }
            }
        }
        if (open != null) {
            // 只对「有观测证据」的时间段负责：最后一次采样后最多再延伸 20 分钟，
            // 避免进程被杀后在图上伪造出一整晚都亮着屏。
            long end = Math.min(toMillis, lastOn + 20L * 60L * 1000L);
            if (end > open) {
                spans.add(new long[] {open, end});
            }
        }
        return spans;
    }

    // ---------------------------------------------------------------- 清理

    public synchronized void clearLocal() {
        SQLiteDatabase db = getWritableDatabase();
        db.delete("queue", null, null);
        db.delete("report_log", null, null);
        db.delete("screen_events", null, null);
        db.delete("battery_samples", null, null);
        db.delete("net_events", null, null);
        db.delete("rssi_samples", null, null);
    }

    public synchronized void clearQueue() {
        getWritableDatabase().delete("queue", null, null);
    }
}
