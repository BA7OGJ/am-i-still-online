package com.ciallo.status_online;

import static org.junit.Assert.assertEquals;

import com.ciallo.status_online.ui.TimeText;

import org.junit.Test;

/** 界面时间文案：大数字旁边的「多久以前」和「累计多久」必须稳定，不能被四舍五入坑到。 */
public class TimeTextTest {

    @Test
    public void relativeHandlesSubMinute() {
        long now = 1_800_000_000_000L;
        assertEquals("刚刚", TimeText.relative(now - 20_000L, now));
        assertEquals("刚刚", TimeText.relative(now - 59_999L, now));
    }

    @Test
    public void relativeMinutesAndHours() {
        long now = 1_800_000_000_000L;
        assertEquals("1 分钟前", TimeText.relative(now - 60_000L, now));
        assertEquals("59 分钟前", TimeText.relative(now - 59L * 60_000L, now));
        assertEquals("1 小时前", TimeText.relative(now - 60L * 60_000L, now));
        assertEquals("2 天前", TimeText.relative(now - 49L * 3600_000L, now));
    }

    @Test
    public void relativeHandlesMissingValue() {
        assertEquals("—", TimeText.relative(0L, 1_800_000_000_000L));
    }

    @Test
    public void durationFormats() {
        assertEquals("0m", TimeText.duration(0L));
        assertEquals("8m", TimeText.duration(8L * 60_000L));
        assertEquals("1h", TimeText.duration(60L * 60_000L));
        assertEquals("1h 20m", TimeText.duration(80L * 60_000L));
    }
}
