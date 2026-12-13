package com.ciallo.status_online.sync;

import android.app.job.JobParameters;
import android.app.job.JobService;

import com.ciallo.status_online.PresenceApp;

/**
 * 周期任务执行体：拿到线程就去同步，做完 {@code jobFinished}。
 *
 * <p>不上报也不失败 —— 队列还在，下一轮继续；JobScheduler 负责在网络可用时再叫醒我们。</p>
 */
public class PeriodicSyncService extends JobService {

    @Override
    public boolean onStartJob(JobParameters params) {
        Reporter reporter = PresenceApp.get(this).reporter();
        new Thread(() -> {
            try {
                reporter.syncBlocking("periodic");
            } finally {
                jobFinished(params, false);
            }
        }, "presence-periodic").start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        // 已写入本地的队列不会丢，不需要重排。
        return false;
    }
}
