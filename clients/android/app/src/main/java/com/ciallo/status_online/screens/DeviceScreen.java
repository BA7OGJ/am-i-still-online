package com.ciallo.status_online.screens;

import android.app.Activity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.ciallo.status_online.PresenceApp;
import com.ciallo.status_online.R;
import com.ciallo.status_online.collect.Collector;
import com.ciallo.status_online.data.Prefs;
import com.ciallo.status_online.data.Store;
import com.ciallo.status_online.ui.AtmosphereView;
import com.ciallo.status_online.ui.BaseScreen;
import com.ciallo.status_online.ui.BatteryChartView;
import com.ciallo.status_online.ui.FigureView;
import com.ciallo.status_online.ui.GlassPanel;
import com.ciallo.status_online.ui.TimeText;
import com.ciallo.status_online.ui.TimelineRibbonView;
import com.ciallo.status_online.ui.Ui;

import java.util.List;

/**
 * 本机：这台手机自己在做什么。
 *
 * <p>Hero 是电量（96pt 数字 + 40% 灰色 %）；下面一块清玻璃面板画 24 小时亮屏时间带，
 * 两枚统计瓦片说明队列与今日上报量；再往下是「立即上报」入口与最近四条上报记录。</p>
 */
public class DeviceScreen extends BaseScreen {

    private final Host host;
    private final Prefs prefs;
    private final Store store;
    private final FigureView figure;
    private final TextView statement;
    private final TextView note;
    private final TimelineRibbonView ribbon;
    private final LinearLayout stampsHolder;
    private final BatteryChartView batteryChart;
    private final LinearLayout batteryStamps;
    private final TextView batteryWindow;
    private final LinearLayout networkRows;
    private final FigureView queueFigure;
    private final FigureView uploadsFigure;
    private final LinearLayout actionHolder;
    private final LinearLayout logRows;
    private final TextView footer;

    private int generation;

    public DeviceScreen(Activity activity, Host host) {
        super(activity, AtmosphereView.SCENIC, 20, 28);
        this.host = host;
        PresenceApp app = PresenceApp.get(activity);
        this.prefs = app.prefs();
        this.store = app.store();

        setPill(R.drawable.ic_phone, "本机", null);
        setCircle(R.drawable.ic_upload, host::syncNow);

        TextView eyebrow = Ui.text(context, "本机电量", 17f, palette.ink2, Ui.MEDIUM);
        addBodyWrap(eyebrow, 0f);

        figure = new FigureView(context, palette);
        figure.set("—", "%", 96f);
        addBodyWrap(figure, 2f);

        statement = Ui.text(context, "正在读取本机状态", 20f, palette.ink, Ui.MEDIUM);
        addBody(statement, 6f);

        note = Ui.text(context, " ", 15f, palette.ink2);
        addBody(note, 3f);

        // 电量面板：24 小时曲线 + 三格印章。清玻璃，和下面那张图表面板区分开。
        GlassPanel batteryPanel = new GlassPanel(activity, palette, 28f, true);
        batteryPanel.setPadding(Ui.dp(activity, 18), Ui.dp(activity, 16),
                Ui.dp(activity, 18), Ui.dp(activity, 16));
        addBody(batteryPanel, 30f);

        LinearLayout batteryHeader = Ui.row(activity);
        batteryHeader.addView(Ui.text(context, "电量", 15f, palette.ink, Ui.MEDIUM));
        View batterySpacer = new View(activity);
        batteryHeader.addView(batterySpacer, new LinearLayout.LayoutParams(0, 1, 1f));
        batteryWindow = Ui.text(context, "最近 24 小时", 15f, palette.ink2);
        batteryHeader.addView(batteryWindow);
        batteryPanel.addView(batteryHeader);

        batteryChart = new BatteryChartView(activity, palette);
        LinearLayout.LayoutParams chartParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(activity, 132));
        chartParams.topMargin = Ui.dp(activity, 10);
        batteryPanel.addView(batteryChart, chartParams);

        batteryStamps = Ui.column(activity);
        LinearLayout.LayoutParams batteryStampsParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        batteryStampsParams.topMargin = Ui.dp(activity, 10);
        batteryPanel.addView(batteryStamps, batteryStampsParams);

        // 网络面板：传输类型、信号等级/功率、出口 IP、最近变化。全部只在本机。
        TextView networkLabel = Ui.text(context, "网络", 15f, palette.ink2, Ui.MEDIUM);
        LinearLayout.LayoutParams networkLabelParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        networkLabelParams.leftMargin = Ui.dp(activity, 18);
        networkLabel.setLayoutParams(networkLabelParams);
        addBodyWrap(networkLabel, 20f);

        GlassPanel networkPanel = new GlassPanel(activity, palette, 26f);
        networkPanel.setPadding(0, Ui.dp(activity, 4), 0, Ui.dp(activity, 4));
        networkRows = Ui.column(activity);
        networkPanel.addView(networkRows, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        addBody(networkPanel, 8f);

        // 图表面板：清玻璃，让天光从顶部透进来。
        GlassPanel chart = new GlassPanel(activity, palette, 28f, true);
        chart.setPadding(Ui.dp(activity, 18), Ui.dp(activity, 16),
                Ui.dp(activity, 18), Ui.dp(activity, 16));
        addBody(chart, 46f);

        LinearLayout header = Ui.row(activity);
        header.addView(Ui.text(context, "最近活动", 15f, palette.ink, Ui.MEDIUM));
        View spacer = new View(activity);
        header.addView(spacer, new LinearLayout.LayoutParams(0, 1, 1f));
        header.addView(Ui.text(context, "6 小时", 15f, palette.ink2));
        chart.addView(header);

        ribbon = new TimelineRibbonView(activity, palette);
        ribbon.setSurfaceColor(palette.dark ? 0xFF2C2C30 : 0xFFFAFAF9);
        LinearLayout.LayoutParams ribbonParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(activity, 44));
        ribbonParams.topMargin = Ui.dp(activity, 12);
        chart.addView(ribbon, ribbonParams);

        stampsHolder = Ui.column(activity);
        LinearLayout.LayoutParams stampsParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        stampsParams.topMargin = Ui.dp(activity, 12);
        chart.addView(stampsHolder, stampsParams);

        // 两枚统计瓦片。
        LinearLayout tiles = Ui.row(activity);
        queueFigure = new FigureView(activity, palette);
        uploadsFigure = new FigureView(activity, palette);
        GlassPanel queueTile = statTile("待发队列", queueFigure, "条", "本地队列");
        GlassPanel uploadsTile = statTile("今日上报", uploadsFigure, "次", "今天累计");
        LinearLayout.LayoutParams firstTile = new LinearLayout.LayoutParams(
                0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        LinearLayout.LayoutParams secondTile = new LinearLayout.LayoutParams(
                0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        secondTile.setMarginStart(Ui.dp(activity, 14));
        tiles.addView(queueTile, firstTile);
        tiles.addView(uploadsTile, secondTile);
        addBody(tiles, 14f);

        actionHolder = Ui.column(activity);
        addBody(actionHolder, 14f);

        TextView logLabel = Ui.text(context, "最近上报", 15f, palette.ink2, Ui.MEDIUM);
        LinearLayout.LayoutParams logLabelParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        logLabelParams.leftMargin = Ui.dp(activity, 18);
        logLabel.setLayoutParams(logLabelParams);
        addBodyWrap(logLabel, 20f);

        GlassPanel logPanel = new GlassPanel(activity, palette, 26f);
        logPanel.setPadding(0, Ui.dp(activity, 4), 0, Ui.dp(activity, 4));
        logRows = Ui.column(activity);
        logPanel.addView(logRows, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        addBody(logPanel, 8f);

        footer = Ui.text(activity, "", 13f, palette.ink3);
        addBody(footer, 14f);

        buildActionRow();
        refresh();
    }

    private GlassPanel statTile(String label, FigureView figureView, String unit, String meta) {
        GlassPanel tile = new GlassPanel(activity, palette, 24f);
        tile.setPadding(Ui.dp(activity, 18), Ui.dp(activity, 16),
                Ui.dp(activity, 18), Ui.dp(activity, 16));
        LinearLayout content = Ui.column(activity);
        content.addView(Ui.text(context, label, 15f, palette.ink2, Ui.MEDIUM));
        figureView.set("0", unit, 36f);
        LinearLayout.LayoutParams figureParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        figureParams.topMargin = Ui.dp(activity, 6);
        content.addView(figureView, figureParams);
        TextView metaView = Ui.text(context, meta, 15f, palette.ink2);
        LinearLayout.LayoutParams metaParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        metaParams.topMargin = Ui.dp(activity, 1);
        content.addView(metaView, metaParams);
        tile.addView(content);
        return tile;
    }

    // ---------------------------------------------------------------- 刷新

    @Override
    public void refresh() {
        refreshHero();
        queryAsync();
    }

    private void refreshHero() {
        Collector.Snapshot snapshot = Collector.read(context);
        figure.set(snapshot.batteryPercent >= 0 ? String.valueOf(snapshot.batteryPercent) : "—",
                "%", 96f);

        if (!prefs.paired()) {
            statement.setText("尚未配对");
            note.setText("填好服务器地址与设备令牌后，这台手机才会开始上报");
        } else if (prefs.paused()) {
            statement.setText("已暂停上报");
            note.setText("数据只留在本机，公开页会把它显示为离线");
        } else if (prefs.needsRepair()) {
            statement.setText("配对已失效");
            note.setText("令牌被撤销或设备被停用，请重新配对");
        } else {
            statement.setText("正在后台上报");
            note.setText("每 15 分钟一次 · 屏幕与充电变化时立即上报");
        }
        buildActionRow();
    }

    private void buildActionRow() {
        actionHolder.removeAllViews();
        if (prefs.paused()) {
            actionHolder.addView(Ui.singleRowPanel(context, palette, R.drawable.ic_play,
                    "恢复上报", "恢复后立即补传本地队列", host::togglePause));
        } else {
            actionHolder.addView(Ui.singleRowPanel(context, palette, R.drawable.ic_upload,
                    "立即上报", "现在把最新状态发到服务器", host::syncNow));
        }
    }

    private void queryAsync() {
        final long now = System.currentTimeMillis();
        final long dayStart = TimeText.startOfToday();
        final long windowStart = now - 6L * 3600L * 1000L;
        final boolean screenOn = Collector.isScreenOn(context);
        final int current = ++generation;
        PresenceApp.get(activity).background().execute(() -> {
            int queue = store.queueCount();
            int uploads = store.uploadsToday(dayStart);
            List<Store.Log> logs = store.recentLogs(4);
            List<long[]> spans = store.screenSpans(windowStart, now, screenOn);
            List<Store.BatterySample> battery = store.batterySamples(now - 24L * 3600L * 1000L);
            final int livePercent = Collector.read(context).batteryPercent;
            final List<Store.NetEvent> netEvents = store.netEvents(4);
            final String lastIp = prefs.lastExitIp();
            final com.ciallo.status_online.collect.NetworkMonitor.Snapshot signal =
                    com.ciallo.status_online.collect.NetworkMonitor.readSignal(context);
            final int netRows = store.networkRowCount();
            activity.runOnUiThread(() -> {
                if (current != generation) {
                    return;
                }
                applyData(queue, uploads, logs, spans, windowStart, now);
                applyBattery(battery, now, livePercent);
                applyNetwork(signal, lastIp, netEvents, netRows);
            });
        });
    }

    /** 网络面板：当前网络、信号、出口 IP、最近三次变化 + 清空入口。 */
    private void applyNetwork(com.ciallo.status_online.collect.NetworkMonitor.Snapshot signal,
                              String lastIp, List<Store.NetEvent> events, int rowCount) {
        networkRows.removeAllViews();
        boolean cellular = "cellular".equals(signal.transport);
        boolean wifi = "wifi".equals(signal.transport);

        String signalValue;
        if (signal.level >= 0) {
            signalValue = com.ciallo.status_online.collect.NetworkMonitor.levelLabel(signal.level)
                    + (signal.dbm > -1000 ? " · " + signal.dbm + " dBm" : "");
        } else if (!signal.detail.isEmpty()) {
            signalValue = signal.detail;
        } else {
            signalValue = "不可用";
        }

        networkRows.addView(Ui.listRow(context, palette, R.drawable.ic_wifi,
                "当前网络", "信号强度：" + signalValue,
                com.ciallo.status_online.collect.NetworkMonitor.transportLabel(signal.transport),
                wifi || cellular, false, false, null));
        if (signal.wifiAssociated && !wifi) {
            // Wi-Fi 已关联但不是默认网络（比如这个热点没有上行）：单独列一行，别让它的信号消失。
            networkRows.addView(Ui.hairline(context, palette, 60));
            networkRows.addView(Ui.listRow(context, palette, R.drawable.ic_wifi,
                    "Wi-Fi 信号",
                    com.ciallo.status_online.collect.NetworkMonitor.levelLabel(signal.wifiLevel)
                            + (signal.wifiDbm > -1000 ? " · " + signal.wifiDbm + " dBm" : ""),
                    "已连接（非默认网络）", false, false, false, null));
        }
        networkRows.addView(Ui.hairline(context, palette, 60));
        networkRows.addView(Ui.listRow(context, palette, R.drawable.ic_link,
                "出口 IP",
                lastIp == null || lastIp.isEmpty() ? "还没探测到（点一下立即探测）" : lastIp,
                prefs.exitIpProbeMode().equals("off") ? "已关闭" : ("探测：" + probeModeLabel()),
                false, false, true,
                () -> com.ciallo.status_online.sync.NetworkWatch.probeNow(activity)));
        for (int i = 0; i < events.size(); i++) {
            Store.NetEvent event = events.get(i);
            networkRows.addView(Ui.hairline(context, palette, 60));
            String sub = event.exitIp == null || event.exitIp.isEmpty()
                    ? TimeText.relative(event.at)
                    : event.exitIp + " · " + TimeText.relative(event.at);
            networkRows.addView(Ui.listRow(context, palette, R.drawable.ic_signal,
                    com.ciallo.status_online.collect.NetworkMonitor.transportLabel(event.transport),
                    sub, null, false, true, false, null));
        }
        networkRows.addView(Ui.hairline(context, palette, 60));
        networkRows.addView(Ui.listRow(context, palette, R.drawable.ic_trash,
                "清除网络数据", rowCount == 0 ? "暂无本地记录" : ("本地 " + rowCount + " 条，不上传"),
                null, false, false, true, this::confirmClearNetwork));
    }

    private String probeModeLabel() {
        String mode = prefs.exitIpProbeMode();
        if ("interval".equals(mode)) {
            return "每 " + prefs.exitIpProbeMinutes() + " 分钟";
        }
        return "仅网络变化时";
    }

    private void confirmClearNetwork() {
        LinearLayout content = Ui.column(activity);
        content.setPadding(Ui.dp(activity, 20), 0, Ui.dp(activity, 20), Ui.dp(activity, 8));
        TextView message = Ui.text(activity,
                "清空本机的网络变化记录、信号采样与出口 IP。这些数据从来没有上传过，清掉不影响公开页。",
                15f, palette.ink2);
        message.setLineSpacing(0f, 1.25f);
        content.addView(message);
        final android.app.Dialog[] holder = new android.app.Dialog[1];
        LinearLayout button = Ui.row(activity);
        button.setGravity(android.view.Gravity.CENTER);
        button.setBackground(new com.ciallo.status_online.ui.GlassDrawable(
                palette.well, palette.rimTop, palette.rimBottom, Ui.dp(activity, 24)));
        button.addView(Ui.text(activity, "清除", 17f, palette.error, Ui.MEDIUM));
        LinearLayout.LayoutParams buttonParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(activity, 48));
        buttonParams.topMargin = Ui.dp(activity, 20);
        content.addView(button, buttonParams);
        button.setClickable(true);
        button.setOnClickListener(v -> {
            store.clearNetworkData();
            prefs.setLastExitIp("");
            refresh();
            if (holder[0] != null) {
                holder[0].dismiss();
            }
        });
        holder[0] = com.ciallo.status_online.ui.Sheet.show(activity, palette, "清除网络数据", content);
    }

    /** 电量面板：曲线 + 最高/最低/平均 + 充电时长。数据不足时曲线自己会说「正在积累」。 */
    private void applyBattery(List<Store.BatterySample> samples, long now, int livePercent) {
        long window = 24L * 3600L * 1000L;
        batteryWindow.setText(BatteryChartView.windowLabel(window));
        batteryChart.setData(samples, now - window, now, livePercent);

        if (samples.isEmpty()) {
            batteryStamps.removeAllViews();
            TextView hint = Ui.text(context,
                    "每次上报会记一条电量，攒几条就能看出趋势。", 13f, palette.ink3);
            batteryStamps.addView(hint);
            return;
        }
        int min = 100;
        int max = 0;
        long sum = 0L;
        long chargingMillis = 0L;
        for (int i = 0; i < samples.size(); i++) {
            Store.BatterySample sample = samples.get(i);
            min = Math.min(min, sample.percent);
            max = Math.max(max, sample.percent);
            sum += sample.percent;
            if (sample.charging && i + 1 < samples.size()) {
                chargingMillis += samples.get(i + 1).at - sample.at;
            }
        }
        int average = (int) Math.round(sum / (double) samples.size());
        batteryStamps.removeAllViews();
        batteryStamps.addView(Ui.stamps(context, palette,
                new String[] {"最高", "最低", "充电"},
                new String[] {max + "%", min + "%", TimeText.duration(chargingMillis)}));
    }

    private void applyData(int queue, int uploads, List<Store.Log> logs, List<long[]> spans,
                           long windowStart, long now) {
        queueFigure.set(String.valueOf(queue), "条", 36f);
        uploadsFigure.set(String.valueOf(uploads), "次", 36f);

        long total = 0L;
        long first = 0L;
        for (long[] span : spans) {
            total += Math.max(0L, span[1] - span[0]);
            if (first == 0L || span[0] < first) {
                first = span[0];
            }
        }
        stampsHolder.removeAllViews();
        stampsHolder.addView(Ui.stamps(context, palette,
                new String[] {"最早亮屏", "累计亮屏", "最近上报"},
                new String[] {
                        TimeText.clock(first),
                        TimeText.duration(total),
                        TimeText.relative(prefs.lastSyncAt(), now)
                }));

        ribbon.setData(windowStart, now, spans);

        logRows.removeAllViews();
        if (logs.isEmpty()) {
            LinearLayout empty = Ui.row(context);
            empty.setPadding(Ui.dp(activity, 18), 0, Ui.dp(activity, 18), 0);
            empty.setLayoutParams(new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(activity, 54)));
            empty.addView(Ui.icon(context, R.drawable.ic_info, 18, palette.ink2));
            TextView message = Ui.text(context, "还没有上报记录", 15f, palette.ink2);
            LinearLayout.LayoutParams messageParams = new LinearLayout.LayoutParams(
                    0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
            messageParams.setMarginStart(Ui.dp(activity, 12));
            empty.addView(message, messageParams);
            logRows.addView(empty);
        } else {
            for (int i = 0; i < logs.size(); i++) {
                Store.Log log = logs.get(i);
                LinearLayout row = Ui.listRow(context, palette, iconFor(log.kind),
                        kindLabel(log.kind), TimeText.clock(log.at),
                        log.ok ? "成功" : log.detail, false, !log.ok, false, null);
                logRows.addView(row);
                if (i < logs.size() - 1) {
                    logRows.addView(Ui.hairline(context, palette, 60));
                }
            }
        }

        String lastSync = prefs.lastSyncAt() == 0L
                ? "还没有成功同步过"
                : "上次成功同步：" + TimeText.relative(prefs.lastSyncAt(), now);
        footer.setText(lastSync + " · 队列 " + queue + " 条");
    }

    private static int iconFor(String kind) {
        switch (kind) {
            case Store.KIND_FIELDS:
                return R.drawable.ic_upload;
            case Store.KIND_OFFLINE:
                return R.drawable.ic_power;
            case "pause":
            case "resume":
                return R.drawable.ic_clock;
            default:
                return R.drawable.ic_link;
        }
    }

    private static String kindLabel(String kind) {
        switch (kind) {
            case Store.KIND_FIELDS:
                return "字段上报";
            case Store.KIND_OFFLINE:
                return "离线声明";
            case "pause":
                return "暂停上报";
            case "resume":
                return "恢复上报";
            default:
                return "心跳";
        }
    }
}


