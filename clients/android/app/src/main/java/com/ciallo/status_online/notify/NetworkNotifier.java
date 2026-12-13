package com.ciallo.status_online.notify;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;

import com.ciallo.status_online.MainActivity;
import com.ciallo.status_online.R;

/**
 * 网络变化通知。
 *
 * <p>三条边界：</p>
 * <ul>
 *   <li>只报「变了什么」（Wi-Fi / 移动数据 / 出口 IP），**不报 SSID、不报基站**；</li>
 *   <li>同一内容 60 秒内不重复弹（系统在网络抖动时会连续回调，不节流会刷屏）；</li>
 *   <li>没有 {@code POST_NOTIFICATIONS} 时静默跳过 —— 功能降级，不报错、不引导权限。</li>
 * </ul>
 */
public final class NetworkNotifier {

    private static final String CHANNEL_ID = "net_changes";
    private static final int NOTIFICATION_ID = 4301;
    private static long lastPostAt;

    private NetworkNotifier() {
    }

    public static boolean canNotify(Context context) {
        return context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                == PackageManager.PERMISSION_GRANTED;
    }

    private static void ensureChannel(Context context) {
        NotificationManager manager =
                (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (manager == null || manager.getNotificationChannel(CHANNEL_ID) != null) {
            return;
        }
        NotificationChannel channel = new NotificationChannel(
                CHANNEL_ID, "网络变化", NotificationManager.IMPORTANCE_DEFAULT);
        channel.setDescription("Wi-Fi、移动数据与出口 IP 发生变化时提醒");
        channel.setShowBadge(false);
        manager.createNotificationChannel(channel);
    }

    /**
     * @param title 简短标题，例如「已连接到 Wi-Fi」
     * @param body  一行说明，例如「出口 IP 1.2.3.4」；不传则用空
     */
    public static void notifyChange(Context context, String title, String body) {
        if (!canNotify(context)) {
            return;
        }
        long now = System.currentTimeMillis();
        if (now - lastPostAt < 60_000L) {
            return;
        }
        lastPostAt = now;
        ensureChannel(context);

        Intent intent = new Intent(context, MainActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent pending = PendingIntent.getActivity(context, 0, intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

        Notification.Builder builder = new Notification.Builder(context, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_signal)
                .setContentTitle(title)
                .setContentIntent(pending)
                .setAutoCancel(true)
                .setShowWhen(true);
        if (body != null && !body.isEmpty()) {
            builder.setContentText(body);
            builder.setStyle(new Notification.BigTextStyle().bigText(body));
        }
        NotificationManager manager =
                (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (manager != null) {
            manager.notify(NOTIFICATION_ID, builder.build());
        }
    }
}

