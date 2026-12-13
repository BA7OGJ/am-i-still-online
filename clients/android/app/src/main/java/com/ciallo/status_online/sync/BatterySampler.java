package com.ciallo.status_online.sync;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.SystemClock;

import com.ciallo.status_online.PresenceApp;
import com.ciallo.status_online.collect.Collector;

/**
 * 电量定时采样：**和上报解耦**。
 *
 * <p>以前只在"上报"时顺手记一条，于是暂停上报或没配对时电量曲线就断。现在用
 * {@link AlarmManager} 独立闹钟，每 10 分钟采一次，不看上报状态、也不需要联网。</p>
 *
 * <p>用 {@code setInexactRepeating} 而不是精确闹钟：电量曲线的精度不需要跑准时，
 * 也不该为此申请精确闹钟权限（Android 12 起要用户手动开）。系统会把它合并到
 * 低电耗窗口，可能延后几分钟 —— 对曲线无影响。</p>
 */
public final class BatterySampler {

    private static final long INTERVAL_MS = 10L * 60 * 1000;
    private static final int REQUEST_CODE = 7301;
    private static final String ACTION_SAMPLE = "com.ciallo.status_online.BATTERY_SAMPLE";

    private BatterySampler() {
    }

    /** 幂等：重复调用不会堆闹钟。 */
    public static void ensureScheduled(Context context) {
        AlarmManager manager =
                (AlarmManager) context.getSystemService(Context.ALARM_SERVICE);
        if (manager == null) {
            return;
        }
        PendingIntent pending = pending(context, PendingIntent.FLAG_UPDATE_CURRENT);
        manager.setInexactRepeating(AlarmManager.ELAPSED_REALTIME,
                SystemClock.elapsedRealtime() + INTERVAL_MS, INTERVAL_MS, pending);
    }

    public static void cancel(Context context) {
        AlarmManager manager =
                (AlarmManager) context.getSystemService(Context.ALARM_SERVICE);
        if (manager == null) {
            return;
        }
        manager.cancel(pending(context, PendingIntent.FLAG_UPDATE_CURRENT));
    }

    private static PendingIntent pending(Context context, int flags) {
        Intent intent = new Intent(context, Receiver.class).setAction(ACTION_SAMPLE);
        return PendingIntent.getBroadcast(context, REQUEST_CODE, intent,
                flags | PendingIntent.FLAG_IMMUTABLE);
    }

    /** 立刻采一条（启动时、或用户刚进本机页时用，避免曲线开头空一段）。 */
    public static void sampleNow(Context context) {
        try {
            Collector.Snapshot snapshot = Collector.read(context);
            if (snapshot.batteryPercent >= 0) {
                PresenceApp.get(context).store().addBatterySample(
                        System.currentTimeMillis(), snapshot.batteryPercent, snapshot.charging);
            }
        } catch (RuntimeException ignored) {
            // 采样失败不该影响任何主流程。
        }
    }

    /** 闹钟到点：采一条即可，随后系统会按间隔再触发。 */
    public static final class Receiver extends BroadcastReceiver {
        @Override
        public void onReceive(Context context, Intent intent) {
            sampleNow(context.getApplicationContext());
        }
    }
}
