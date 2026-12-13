package com.ciallo.status_online.sync;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

import com.ciallo.status_online.PresenceApp;

/** 开机 / 应用升级后重排周期任务，并补一次上报。 */
public class BootReceiver extends BroadcastReceiver {

    @Override
    public void onReceive(Context context, Intent intent) {
        String action = intent.getAction();
        // 受保护广播也要校验 action，避免被伪造的 Intent 触发。
        if (!Intent.ACTION_BOOT_COMPLETED.equals(action)
                && !Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)) {
            return;
        }
        SyncScheduler.ensureScheduled(context);
        final PendingResult pending = goAsync();
        PresenceApp app = PresenceApp.get(context);
        new Thread(() -> {
            try {
                app.reporter().syncBlocking("boot");
            } finally {
                pending.finish();
            }
        }, "presence-boot").start();
    }
}
