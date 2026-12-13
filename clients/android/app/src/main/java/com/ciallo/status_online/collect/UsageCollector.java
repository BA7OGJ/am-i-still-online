package com.ciallo.status_online.collect;

import android.app.AppOpsManager;
import android.app.usage.UsageEvents;
import android.app.usage.UsageStatsManager;
import android.content.Context;
import android.os.Process;
import android.util.Log;

/**
 * 可选的「前台应用」与「最近输入时间」采集（需要用户在系统设置里授予使用情况访问）。
 *
 * <p>只读 UsageStats 的「哪个包在前台 / 最近一次用户交互是什么时候」，
 * 不读窗口标题、不读通知、不枚举已安装应用。未授权时返回 {@code null}，
 * 上层把对应字段发成 unavailable（docs/clients/android.md §5.2）。</p>
 */
public final class UsageCollector {

    private static final String TAG = "UsageCollector";

    private UsageCollector() {
    }

    public static boolean hasAccess(Context context) {
        try {
            AppOpsManager ops = (AppOpsManager) context.getSystemService(Context.APP_OPS_SERVICE);
            if (ops == null) {
                return false;
            }
            int mode = ops.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS,
                    Process.myUid(), context.getPackageName());
            return mode == AppOpsManager.MODE_ALLOWED;
        } catch (Exception error) {
            Log.w(TAG, "检查使用情况访问失败：" + error.getClass().getSimpleName());
            return false;
        }
    }

    /** 最近 10 分钟内最后一次回到前台的应用包名；自己的包与应用启动器会被忽略。 */
    public static String foregroundPackage(Context context) {
        UsageStatsManager manager =
                (UsageStatsManager) context.getSystemService(Context.USAGE_STATS_SERVICE);
        if (manager == null) {
            return null;
        }
        long now = System.currentTimeMillis();
        String best = null;
        long bestAt = 0L;
        UsageEvents events = manager.queryEvents(now - 10 * 60 * 1000L, now);
        if (events == null) {
            return null;
        }
        UsageEvents.Event event = new UsageEvents.Event();
        while (events.hasNextEvent()) {
            events.getNextEvent(event);
            if (event.getEventType() != UsageEvents.Event.ACTIVITY_RESUMED) {
                continue;
            }
            if (event.getTimeStamp() >= bestAt) {
                best = event.getPackageName();
                bestAt = event.getTimeStamp();
            }
        }
        if (best == null || best.equals(context.getPackageName())) {
            return null;
        }
        return best;
    }

    /** 最近一次用户交互（回到前台 / 从锁屏唤醒）的秒级时间戳；拿不到返回 null。 */
    public static Long lastInteractionSeconds(Context context) {
        UsageStatsManager manager =
                (UsageStatsManager) context.getSystemService(Context.USAGE_STATS_SERVICE);
        if (manager == null) {
            return null;
        }
        long now = System.currentTimeMillis();
        long bestAt = 0L;
        UsageEvents events = manager.queryEvents(now - 6 * 3600 * 1000L, now);
        if (events == null) {
            return null;
        }
        UsageEvents.Event event = new UsageEvents.Event();
        while (events.hasNextEvent()) {
            events.getNextEvent(event);
            int type = event.getEventType();
            if (type != UsageEvents.Event.ACTIVITY_RESUMED
                    && type != UsageEvents.Event.SCREEN_INTERACTIVE
                    && type != UsageEvents.Event.KEYGUARD_HIDDEN) {
                continue;
            }
            if (event.getTimeStamp() > bestAt) {
                bestAt = event.getTimeStamp();
            }
        }
        return bestAt == 0L ? null : bestAt / 1000L;
    }
}
