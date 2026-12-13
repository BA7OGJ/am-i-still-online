package com.ciallo.status_online.sync;

import static org.junit.Assert.assertEquals;


import org.junit.Test;

/**
 * 失败原因的三档分类。
 *
 * <p>这个分类是在修一个真实缺陷时定下来的：原先只要系统不给出
 * `NET_CAPABILITY_INTERNET` 就把发送挡下来，而模拟器 / 内网服务 / `adb reverse`
 * 常被标成 `PARTIAL_CONNECTIVITY`（能力标记不完整但目标可达），
 * 于是「明明能发」的数据被压死在队列里，且界面上只写「网络不可用」。
 * 现在闸门只看「有没有连上任何网络」，失败原因再分三档说清楚。</p>
 */
public class ReporterFailureReasonTest {

    @Test
    public void serverErrorKeepsStatusCode() {
        assertEquals("服务器错误 500", Reporter.failureReason(500, true, true));
        assertEquals("服务器错误 503", Reporter.failureReason(503, false, false));
    }

    @Test
    public void noNetworkAtAll() {
        assertEquals("设备无网络", Reporter.failureReason(0, false, false));
    }

    @Test
    public void connectedButNotValidated() {
        // 模拟器 / 内网 / adb reverse 的典型状态：有网络、能通，但系统不给 VALIDATED。
        assertEquals("网络未验证，服务器不可达", Reporter.failureReason(0, true, false));
    }

    @Test
    public void validatedNetworkStillUnreachable() {
        assertEquals("服务器不可达", Reporter.failureReason(0, true, true));
    }
}

