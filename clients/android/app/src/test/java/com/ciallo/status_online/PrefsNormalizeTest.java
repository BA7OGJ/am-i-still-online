package com.ciallo.status_online;

import static org.junit.Assert.assertEquals;

import com.ciallo.status_online.data.Prefs;

import org.junit.Test;

/**
 * 服务端地址规范化：管理台复制出来的地址可能带尾斜杠、带 /api/v1，甚至带空格。
 * 解析错会导致所有请求打到错误路径，所以单独钉住行为。
 */
public class PrefsNormalizeTest {

    @Test
    public void trimsTrailingSlash() {
        assertEquals("http://192.168.1.10:8765", Prefs.normalizeBase("http://192.168.1.10:8765/"));
    }

    @Test
    public void stripsApiPrefix() {
        assertEquals("https://status.example.com",
                Prefs.normalizeBase("https://status.example.com/api/v1"));
        assertEquals("https://status.example.com",
                Prefs.normalizeBase("https://status.example.com/api/v1/"));
    }

    @Test
    public void trimsSpaces() {
        assertEquals("http://10.0.2.2:8765", Prefs.normalizeBase("  http://10.0.2.2:8765  "));
    }

    @Test
    public void handlesEmpty() {
        assertEquals("", Prefs.normalizeBase(null));
        assertEquals("", Prefs.normalizeBase(""));
    }

    @Test
    public void keepsHttpsPathPrefix() {
        // 子路径部署时不能把路径吃掉，只去掉结尾的 /api/v1。
        assertEquals("https://example.com/presence",
                Prefs.normalizeBase("https://example.com/presence/api/v1"));
    }
}
