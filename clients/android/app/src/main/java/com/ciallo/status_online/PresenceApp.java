package com.ciallo.status_online;

import android.app.Application;
import android.content.Intent;
import android.content.IntentFilter;

import androidx.core.content.ContextCompat;

import com.ciallo.status_online.collect.AppMap;
import com.ciallo.status_online.data.Prefs;
import com.ciallo.status_online.data.Store;
import com.ciallo.status_online.net.ApiClient;
import com.ciallo.status_online.net.PublicApi;
import com.ciallo.status_online.sync.BatterySampler;
import com.ciallo.status_online.sync.DeviceEventReceiver;
import com.ciallo.status_online.sync.NetworkWatch;
import com.ciallo.status_online.sync.NetworkWatcher;
import com.ciallo.status_online.sync.Reporter;
import com.ciallo.status_online.sync.SyncScheduler;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** 进程级单例：配置、本地库、上报器、公开状态查询。 */
public class PresenceApp extends Application {

    private Prefs prefs;
    private Store store;
    private AppMap appMap;
    private Reporter reporter;
    private PublicApi publicApi;
    private ApiClient apiClient;
    private final ExecutorService background = Executors.newFixedThreadPool(3, runnable -> {
        Thread thread = new Thread(runnable, "presence-bg");
        thread.setDaemon(true);
        return thread;
    });

    @Override
    public void onCreate() {
        super.onCreate();
        prefs = new Prefs(this);
        store = new Store(this);
        appMap = AppMap.load(this);
        reporter = new Reporter(this, prefs, store, appMap);
        publicApi = new PublicApi(prefs);
        apiClient = new ApiClient(prefs);

        SyncScheduler.ensureScheduled(this);
        // 电量曲线独立于上报：每 10 分钟一条，暂停上报也照记。
        BatterySampler.ensureScheduled(this);
        BatterySampler.sampleNow(this);
        NetworkWatcher.register(this);
        NetworkWatch.start(this);
        registerSystemEvents();
        // 用户启用过内嵌 tailnet 才在后台起节点（会加载 19MB native 库，所以必须异步）。
        if (prefs().tailnetEnabled()) {
            com.ciallo.status_online.net.TailnetBridge.startAsync(this);
        }
    }

    /** 亮屏/灭屏/电源事件只能在进程存活时动态注册（隐式广播限制）。 */
    private void registerSystemEvents() {
        IntentFilter filter = new IntentFilter();
        filter.addAction(Intent.ACTION_SCREEN_ON);
        filter.addAction(Intent.ACTION_SCREEN_OFF);
        filter.addAction(Intent.ACTION_POWER_CONNECTED);
        filter.addAction(Intent.ACTION_POWER_DISCONNECTED);
        ContextCompat.registerReceiver(this, new DeviceEventReceiver(), filter,
                ContextCompat.RECEIVER_NOT_EXPORTED);
    }

    public static PresenceApp get(android.content.Context context) {
        return (PresenceApp) context.getApplicationContext();
    }

    public Prefs prefs() {
        return prefs;
    }

    public Store store() {
        return store;
    }

    public AppMap appMap() {
        return appMap;
    }

    public Reporter reporter() {
        return reporter;
    }

    public PublicApi publicApi() {
        return publicApi;
    }

    /** 配对时用来校时/验令牌的一次性客户端；上报器的内部实例不对外。 */
    public ApiClient api() {
        return apiClient;
    }

    /** 界面用的后台线程池（查本地库、拉公开状态），不要拿它做长任务。 */
    public ExecutorService background() {
        return background;
    }

    /**
     * 出口 IP 探测的兜底地址（管理台「界面 → 访客卡」里配的那项）。
     * 目前没有拉取设置的通道，返回空表示只用自家服务端探测。
     */
    public String probeUrl() {
        return "";
    }
}

