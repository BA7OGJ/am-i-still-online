package com.ciallo.status_online.ui;

import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Date;
import java.util.Locale;

/** 界面上所有时间文案的唯一来源，避免每个屏各写一套「几分钟前」。 */
public final class TimeText {

    private static final SimpleDateFormat CLOCK = new SimpleDateFormat("HH:mm", Locale.getDefault());

    private TimeText() {
    }

    public static String relative(long atMillis) {
        return relative(atMillis, System.currentTimeMillis());
    }

    public static String relative(long atMillis, long nowMillis) {
        if (atMillis <= 0L) {
            return "—";
        }
        long delta = Math.max(0L, nowMillis - atMillis);
        long seconds = delta / 1000L;
        if (seconds < 60L) {
            return "刚刚";
        }
        long minutes = seconds / 60L;
        if (minutes < 60L) {
            return minutes + " 分钟前";
        }
        long hours = minutes / 60L;
        if (hours < 24L) {
            return hours + " 小时前";
        }
        return (hours / 24L) + " 天前";
    }

    public static String clock(long millis) {
        return millis <= 0L ? "—" : CLOCK.format(new Date(millis));
    }

    /** 时长：{@code 1h 20m} / {@code 8m} / {@code 0m}，与设计稿的「大数字 + 小单位」呼应。 */
    public static String duration(long millis) {
        long minutes = Math.max(0L, millis) / 60_000L;
        if (minutes < 60L) {
            return minutes + "m";
        }
        long hours = minutes / 60L;
        long rest = minutes % 60L;
        return rest == 0L ? hours + "h" : hours + "h " + rest + "m";
    }

    public static long startOfToday() {
        Calendar calendar = Calendar.getInstance();
        calendar.set(Calendar.HOUR_OF_DAY, 0);
        calendar.set(Calendar.MINUTE, 0);
        calendar.set(Calendar.SECOND, 0);
        calendar.set(Calendar.MILLISECOND, 0);
        return calendar.getTimeInMillis();
    }
}
