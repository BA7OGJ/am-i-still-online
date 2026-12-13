package com.presence.webspike;

import android.util.Log;

import java.text.SimpleDateFormat;
import java.util.ArrayDeque;
import java.util.Date;
import java.util.Locale;
import java.util.concurrent.CopyOnWriteArraySet;

/**
 * 极简日志总线：同一份内容同时进 logcat（TAG=WEBSPIKE）和界面日志区。
 *
 * 为什么需要它：本 spike 的所有结论都必须能从设备上取证，
 * 所以每条证据都既要在 `adb logcat -s WEBSPIKE` 里，也要能在截图里看到。
 */
public final class LogBus {
    private static final String TAG = "WEBSPIKE";
    private static final int MAX_LINES = 800;
    private static final ArrayDeque<String> LINES = new ArrayDeque<>();
    private static final CopyOnWriteArraySet<Sink> SINKS = new CopyOnWriteArraySet<>();
    private static final SimpleDateFormat FMT = new SimpleDateFormat("HH:mm:ss.SSS", Locale.US);

    public interface Sink {
        void onLine(String line);
    }

    private LogBus() {
    }

    public static void addSink(Sink sink) {
        if (sink != null) SINKS.add(sink);
    }

    public static void removeSink(Sink sink) {
        SINKS.remove(sink);
    }

    public static void log(String tag, String msg) {
        String line;
        synchronized (FMT) {
            line = FMT.format(new Date()) + " [" + tag + "] " + msg;
        }
        Log.i(TAG, "[" + tag + "] " + msg);
        synchronized (LINES) {
            LINES.addLast(line);
            while (LINES.size() > MAX_LINES) LINES.removeFirst();
        }
        for (Sink s : SINKS) {
            try {
                s.onLine(line);
            } catch (Throwable ignored) {
            }
        }
    }

    public static String dump() {
        synchronized (LINES) {
            StringBuilder sb = new StringBuilder(LINES.size() * 60);
            for (String l : LINES) sb.append(l).append('\n');
            return sb.toString();
        }
    }
}
