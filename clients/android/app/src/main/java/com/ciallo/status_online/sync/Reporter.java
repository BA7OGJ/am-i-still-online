package com.ciallo.status_online.sync;

import android.content.Context;
import android.util.Log;

import com.ciallo.status_online.collect.AppMap;
import com.ciallo.status_online.collect.Collector;
import com.ciallo.status_online.collect.UsageCollector;
import com.ciallo.status_online.data.Prefs;
import com.ciallo.status_online.data.Store;
import com.ciallo.status_online.net.ApiClient;
import com.ciallo.status_online.net.ApiException;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * 上报核心：采集 → 先写本地队列 → 再按 seq 顺序上传。
 *
 * <p>所有网络与数据库工作都在单线程执行器里做，界面线程只读快照。
 * 错误分类严格按 docs/clients/android.md §4/§6：</p>
 * <ul>
 *   <li>409 视为成功（幂等）；</li>
 *   <li>401 停止上报并要求重新配对，绝不用旧 Token 重试；</li>
 *   <li>422 丢弃该条（请求体本身不合法，重试也没用）；</li>
 *   <li>网络 / 5xx / 429 保留队列，等下一次唤醒。</li>
 * </ul>
 */
public final class Reporter {

    public interface Listener {
        void onReporterChanged();
    }

    private static final String TAG = "Reporter";
    private static final int MAX_BACKFILL = 200;
    private static final int QUEUE_LIMIT = 2880;
    private static final String CLIENT_VERSION = "android-0.1";

    private final Context context;
    private final Prefs prefs;
    private final Store store;
    private final AppMap appMap;
    private final ApiClient api;
    private final ExecutorService io = Executors.newSingleThreadExecutor(runnable -> {
        Thread thread = new Thread(runnable, "presence-reporter");
        thread.setDaemon(true);
        return thread;
    });
    private final List<Listener> listeners = new CopyOnWriteArrayList<>();

    public Reporter(Context context, Prefs prefs, Store store, AppMap appMap) {
        this.context = context.getApplicationContext();
        this.prefs = prefs;
        this.store = store;
        this.appMap = appMap;
        this.api = new ApiClient(prefs, context);
    }

    public void addListener(Listener listener) {
        if (listener != null && !listeners.contains(listener)) {
            listeners.add(listener);
        }
    }

    public void removeListener(Listener listener) {
        listeners.remove(listener);
    }

    /** 请求一次异步同步（界面按钮、网络恢复、事件广播都走这里）。 */
    public void requestSync(String reason) {
        io.execute(() -> {
            try {
                syncBlocking(reason);
            } catch (Throwable error) {
                Log.w(TAG, "同步异常：" + error.getClass().getSimpleName());
            }
        });
    }

    /** 同步入口；可在 JobService 的线程里直接调用。 */
    public synchronized void syncBlocking(String reason) {
        try {
            // 先写后传：即使当前断网也要把这次观测写进本地队列，等网络回来补传。
            if (prefs.paired() && !prefs.needsRepair()) {
                if (!prefs.paused()) {
                    collectAndEnqueue();
                }
                // 暂停状态下队列里可能还有「离线声明」要送出去。
                flush();
            }
            // 顺带处理「定时探测出口 IP」：复用同一个唤醒，不额外起闹钟。
            NetworkWatch.onPeriodicTick(context);
        } catch (Throwable error) {
            Log.w(TAG, "同步失败：" + error.getClass().getSimpleName());
            prefs.setLastResult("同步失败");
        } finally {
            notifyListeners();
        }
    }

    private void collectAndEnqueue() {
        long nowMillis = System.currentTimeMillis();
        long now = nowMillis / 1000L + prefs.serverOffset();
        Collector.Snapshot snapshot = Collector.read(context);
        // 亮屏/灭屏事件：时间带用它，网络事件失败也不影响本地记录。
        store.addScreenEvent(nowMillis, snapshot.screenOn);
        // 电量采样：本机页的曲线用它（节流 60 秒，见 Store#addBatterySample）。
        if (snapshot.batteryPercent >= 0) {
            store.addBatterySample(nowMillis, snapshot.batteryPercent, snapshot.charging);
        }

        try {
            long heartbeatSeq = store.nextSeq();
            store.enqueue(Store.KIND_HEARTBEAT, heartbeatSeq,
                    heartbeatBody(heartbeatSeq, now).toString(), now);
            JSONObject fields = buildFields(snapshot, now);
            if (fields.length() > 0) {
                long fieldsSeq = store.nextSeq();
                JSONObject body = new JSONObject();
                body.put("seq", fieldsSeq);
                body.put("observed_at", now);
                body.put("fields", fields);
                store.enqueue(Store.KIND_FIELDS, fieldsSeq, body.toString(), now);
            }
        } catch (JSONException error) {
            Log.w(TAG, "构造上报载荷失败：" + error.getClass().getSimpleName());
        }
    }

    private JSONObject heartbeatBody(long seq, long now) throws JSONException {
        return new JSONObject()
                .put("seq", seq)
                .put("observed_at", now)
                .put("client_version", CLIENT_VERSION);
    }

    private JSONObject buildFields(Collector.Snapshot snapshot, long now) throws JSONException {
        JSONObject fields = new JSONObject();
        if (snapshot.batteryPercent >= 0) {
            fields.put("battery_percent", snapshot.batteryPercent);
        }
        fields.put("charging", snapshot.charging);
        fields.put("network_type", snapshot.networkType);
        fields.put("screen_on", snapshot.screenOn);

        boolean usageAccess = UsageCollector.hasAccess(context);
        if (prefs.collectForeground() && usageAccess) {
            String packageName = UsageCollector.foregroundPackage(context);
            if (packageName != null) {
                AppMap.Entry entry = appMap.lookup(packageName);
                JSONObject foreground = new JSONObject();
                String category = entry != null ? entry.category : "other";
                foreground.put("category", category);
                if (entry != null && !entry.display.isEmpty()) {
                    // 只报映射后的展示名；包名原文不出设备。
                    foreground.put("display_name", entry.display);
                }
                fields.put("foreground", foreground);
            }
        }
        if (prefs.collectLastInput() && usageAccess) {
            Long last = UsageCollector.lastInteractionSeconds(context);
            if (last != null && last > 0) {
                fields.put("last_user_input_at", last.intValue());
            }
        }
        return fields;
    }

    /** 按 seq 顺序补传；成功即删，失败按错误分类决定丢弃或保留。 */
    private synchronized void flush() {
        if (prefs.needsRepair() || store.queueCount() == 0) {
            return;
        }
        // 闸门只用「有没有连上任何网络」，不用「系统是否认为能上网」：
        // 模拟器 / 内网服务 / adb reverse 常被标成 PARTIAL_CONNECTIVITY，能力标记不完整
        // 但目标完全可达。按 validated 判定会把能发出去的数据压死在队列里。
        if (!Collector.hasAnyNetwork(context)) {
            prefs.setLastResult("设备无网络，已排队");
            return;
        }
        if (prefs.serverOffset() == 0) {
            try {
                prefs.setServerOffset(api.fetchServerOffset());
            } catch (ApiException error) {
                // 校时失败不阻塞上报：服务端会用自己的时间判断新鲜度。
                Log.w(TAG, "校时失败：" + error.getClass().getSimpleName());
            }
        }

        List<Store.Item> items = store.pending(MAX_BACKFILL);
        for (Store.Item item : items) {
            try {
                api.post(item.kind, item.body);
                store.delete(item.id);
                store.log(item.observedAt * 1000L, item.kind, true, "");
                prefs.setLastSyncAt(System.currentTimeMillis());
                prefs.setLastResult("已同步");
            } catch (ApiException error) {
                if (handleError(item, error)) {
                    continue;
                }
                break;
            }
        }
        store.pruneQueue(QUEUE_LIMIT);
    }

    /** @return true 表示可以继续处理后面的队列项 */
    private boolean handleError(Store.Item item, ApiException error) {
        long at = System.currentTimeMillis();
        int status = error.httpStatus;
        switch (status) {
            case 409:
                // 幂等：服务端已经处理过这个 seq，按成功处理。
                store.delete(item.id);
                store.log(at, item.kind, true, "重复 seq（幂等）");
                prefs.setLastResult("已同步");
                return true;
            case 401:
                prefs.setNeedsRepair(true);
                store.log(at, item.kind, false, "令牌失效，需要重新配对");
                prefs.setLastResult("配对失效");
                return false;
            case 422:
                store.delete(item.id);
                store.log(at, item.kind, false, "字段被服务端拒收");
                prefs.setLastResult("字段被拒");
                return true;
            case 403:
                store.log(at, item.kind, false, "设备被停用");
                prefs.setLastResult("设备被停用");
                return false;
            case 429:
                store.log(at, item.kind, false, "被限流，稍后重试");
                prefs.setLastResult("稍后重试");
                return false;
            default:
                store.bumpAttempts(item.id);
                boolean anyNetwork = Collector.hasAnyNetwork(context);
                String reason = failureReason(
                        status, anyNetwork, Collector.networkValidated(context));
                store.log(at, item.kind, false, reason);
                prefs.setLastResult(anyNetwork ? "稍后重试" : "设备无网络，已排队");
                return false;
        }
    }

    /**
     * 把一次失败的传输翻译成人话。纯函数，方便单元测试把三档分类钉死：
     * 服务器报错 / 网络根本没连上 / 连上了但系统没验证（内网、模拟器、adb reverse 常见）。
     */
    static String failureReason(int status, boolean anyNetwork, boolean validated) {
        if (status != 0) {
            return "服务器错误 " + status;
        }
        if (!anyNetwork) {
            return "设备无网络";
        }
        return validated ? "服务器不可达" : "网络未验证，服务器不可达";
    }

    /** 用户按下「暂停上报」：先把离线声明尽量发出去，再停止后续同步。 */
    public void pause() {
        prefs.setPaused(true);
        store.log(System.currentTimeMillis(), "pause", true, "已暂停上报");
        notifyListeners();
        io.execute(() -> {
            try {
                // 离线声明也是「先入队再尽力发送」：断网时留着等周期任务补传。
                if (prefs.paired() && !prefs.needsRepair()) {
                    long now = System.currentTimeMillis() / 1000L + prefs.serverOffset();
                    long seq = store.nextSeq();
                    JSONObject body = new JSONObject();
                    body.put("seq", seq);
                    body.put("reason", "manual");
                    store.enqueue(Store.KIND_OFFLINE, seq, body.toString(), now);
                    flush();
                }
            } catch (Throwable error) {
                Log.w(TAG, "发送离线声明失败：" + error.getClass().getSimpleName());
            } finally {
                notifyListeners();
            }
        });
    }

    public void resume() {
        prefs.setPaused(false);
        store.log(System.currentTimeMillis(), "resume", true, "恢复上报");
        notifyListeners();
        requestSync("resume");
    }

    public void clearLocalCache() {
        store.clearLocal();
        notifyListeners();
    }

    public ExecutorService executor() {
        return io;
    }

    private void notifyListeners() {
        for (Listener listener : listeners) {
            try {
                listener.onReporterChanged();
            } catch (Throwable ignored) {
                // 界面异常不能影响上报线程。
            }
        }
    }
}

