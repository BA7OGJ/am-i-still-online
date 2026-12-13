package com.ciallo.status_online.sync;

import android.app.job.JobInfo;
import android.app.job.JobScheduler;
import android.content.ComponentName;
import android.content.Context;

/**
 * 周期上报调度。
 *
 * <p>用 JobScheduler 而不是常驻服务或精确闹钟：周期下限 15 分钟、系统统一合并唤醒、
 * 不需要前台服务，也不要求用户关电池优化（docs/clients/android.md §4.1）。
 * 状态变化（亮屏 / 充电 / 网络恢复）由广播接收器立刻补一次，二者互补。</p>
 */
public final class SyncScheduler {

    private static final int JOB_ID = 4711;

    private SyncScheduler() {
    }

    public static void ensureScheduled(Context context) {
        JobScheduler scheduler = (JobScheduler) context.getSystemService(Context.JOB_SCHEDULER_SERVICE);
        if (scheduler == null) {
            return;
        }
        if (scheduler.getPendingJob(JOB_ID) != null) {
            return;
        }
        ComponentName component = new ComponentName(context, PeriodicSyncService.class);
        JobInfo job = new JobInfo.Builder(JOB_ID, component)
                .setPeriodic(15L * 60L * 1000L)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setPersisted(true)
                .build();
        scheduler.schedule(job);
    }
}
