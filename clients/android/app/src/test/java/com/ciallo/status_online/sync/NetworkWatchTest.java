package com.ciallo.status_online.sync;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import com.ciallo.status_online.collect.NetworkMonitor;

import org.junit.Test;

/**
 * 网络相关的两处纯逻辑：IP 形状校验与文案。
 *
 * <p>通知里的 IP 现在**不再打码**（按产品要求），所以这里没有打码用例；
 * 但"看起来像不像 IP"仍然要严，避免把回声服务的错误页当 IP 存下来。</p>
 */
public class NetworkWatchTest {

    @Test
    public void acceptsIpShapes() {
        assertTrue(NetworkMonitor.looksLikeIp("127.0.0.1"));
        assertTrue(NetworkMonitor.looksLikeIp("2001:db8::1"));
        assertTrue(NetworkMonitor.looksLikeIp(" 8.8.8.8 "));
    }

    @Test
    public void rejectsNonIp() {
        assertFalse(NetworkMonitor.looksLikeIp(null));
        assertFalse(NetworkMonitor.looksLikeIp(""));
        assertFalse(NetworkMonitor.looksLikeIp("not-an-ip"));
        assertFalse(NetworkMonitor.looksLikeIp("1.2.3.4; rm -rf /"));
        assertFalse(NetworkMonitor.looksLikeIp("北京"));
    }

    @Test
    public void levelLabels() {
        assertEquals("很强", NetworkMonitor.levelLabel(4));
        assertEquals("弱", NetworkMonitor.levelLabel(1));
        assertEquals("不可用", NetworkMonitor.levelLabel(-1));
    }

    @Test
    public void transportLabels() {
        assertEquals("Wi-Fi", NetworkMonitor.transportLabel("wifi"));
        assertEquals("移动数据", NetworkMonitor.transportLabel("cellular"));
        assertEquals("无网络", NetworkMonitor.transportLabel("none"));
    }
}

