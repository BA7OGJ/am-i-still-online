package com.ciallo.status_online.screens;

/** 三个主屏与 Activity 之间的最小契约，避免界面直接互相引用。 */
public interface Host {

    /** 在浏览器里打开公开状态页。 */
    void openPublicPage();

    /** 打开 / 重新配对。 */
    void openPairing();

    /** 立刻拉一次公开状态（概览页的刷新按钮）。 */
    void refreshPublic();

    /** 立刻上报一次本机状态。 */
    void syncNow();

    /** 暂停 / 恢复上报。 */
    void togglePause();
}
