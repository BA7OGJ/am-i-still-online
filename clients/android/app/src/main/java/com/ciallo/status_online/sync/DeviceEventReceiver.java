package com.ciallo.status_online.sync;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

import com.ciallo.status_online.PresenceApp;

/**
 * 状态变化即时补报：亮屏 / 灭屏 / 插拔电源。
 *
 * <p>这几个都是**隐式广播**，Android 8 之后清单里声明的接收器收不到，
 * 必须在进程存活期间动态注册（见 {@code PresenceApp}）。代价是「进程不在时」
 * 这几个事件会漏掉 —— 那时靠周期任务在每次唤醒时采样当前屏幕状态补上。</p>
 */
public class DeviceEventReceiver extends BroadcastReceiver {

    @Override
    public void onReceive(Context context, Intent intent) {
        String action = intent.getAction();
        if (action == null) {
            return;
        }
        PresenceApp app;
        try {
            app = PresenceApp.get(context);
        } catch (RuntimeException error) {
            return;
        }
        if (Intent.ACTION_SCREEN_ON.equals(action) || Intent.ACTION_SCREEN_OFF.equals(action)) {
            app.store().addScreenEvent(System.currentTimeMillis(),
                    Intent.ACTION_SCREEN_ON.equals(action));
        }
        app.reporter().requestSync("event");
    }
}
