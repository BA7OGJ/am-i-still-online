package com.ciallo.status_online.screens;

import android.app.Activity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.ciallo.status_online.PresenceApp;
import com.ciallo.status_online.R;
import com.ciallo.status_online.data.Prefs;
import com.ciallo.status_online.model.Presence;
import com.ciallo.status_online.model.PublicDevice;
import com.ciallo.status_online.ui.AtmosphereView;
import com.ciallo.status_online.ui.BaseScreen;
import com.ciallo.status_online.ui.FigureView;
import com.ciallo.status_online.ui.GlassPanel;
import com.ciallo.status_online.ui.Sheet;
import com.ciallo.status_online.ui.TimeText;
import com.ciallo.status_online.ui.Ui;

import java.net.URI;
import java.util.ArrayList;
import java.util.List;

/**
 * 概览：主人自己看一眼「访客现在看到的是什么」。
 *
 * <p>Hero 是一个数字（在线设备数），下面一句状态与一句联系提示；
 * 第一块面板用清玻璃，让顶部的天光透进来；快速操作一行三块玻璃瓦片。</p>
 */
public class OverviewScreen extends BaseScreen {

    private final Host host;
    private final Prefs prefs;
    private final TextView eyebrow;
    private final FigureView figure;
    private final TextView statement;
    private final TextView note;
    private final TextView deviceLabel;
    private final GlassPanel devicePanel;
    private final LinearLayout deviceRows;
    private final LinearLayout quickRow;
    private final TextView footnote;
    private Ui.ValueRow serverRow;
    private Ui.ValueRow syncRow;
    private Ui.ValueRow pingRow;
    private Ui.ValueRow queueRow;
    private com.ciallo.status_online.net.ServerProbe.Result lastProbe;
    private boolean probing;

    private Presence presence;

    public OverviewScreen(Activity activity, Host host) {
        super(activity, AtmosphereView.SCENIC, 20, 28);
        this.host = host;
        this.prefs = PresenceApp.get(activity).prefs();

        setPill(R.drawable.ic_dot, "森林", host::openPublicPage);
        setCircle(R.drawable.ic_refresh, host::refreshPublic);

        eyebrow = Ui.text(context, "公开状态", 17f, palette.ink2, Ui.MEDIUM);
        addBodyWrap(eyebrow, 0f);

        figure = new FigureView(context, palette);
        figure.set("—", "台在线", 96f);
        addBodyWrap(figure, 2f);

        statement = Ui.text(context, "正在读取状态", 20f, palette.ink, Ui.MEDIUM);
        addBody(statement, 6f);

        note = Ui.text(context, " ", 15f, palette.ink2);
        addBody(note, 3f);

        deviceLabel = Ui.text(context, "设备", 15f, palette.ink2, Ui.MEDIUM);
        LinearLayout.LayoutParams labelParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        labelParams.leftMargin = Ui.dp(activity, 18);
        deviceLabel.setLayoutParams(labelParams);
        addBodyWrap(deviceLabel, 46f);

        devicePanel = new GlassPanel(activity, palette, 28f, true);
        devicePanel.setPadding(0, Ui.dp(activity, 4), 0, Ui.dp(activity, 4));
        deviceRows = Ui.column(activity);
        devicePanel.addView(deviceRows, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        addBody(devicePanel, 8f);

        quickRow = Ui.row(activity);
        addBody(quickRow, 14f);

        TextView connectLabel = Ui.text(context, "连接", 15f, palette.ink2, Ui.MEDIUM);
        LinearLayout.LayoutParams connectLabelParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        connectLabelParams.leftMargin = Ui.dp(activity, 18);
        connectLabel.setLayoutParams(connectLabelParams);
        addBodyWrap(connectLabel, 20f);

        List<View> connection = new ArrayList<>();
        serverRow = Ui.valueRow(context, palette, R.drawable.ic_server, "服务器", null,
                "未配置", false, false, true, host::openPairing);
        syncRow = Ui.valueRow(context, palette, R.drawable.ic_clock, "最近同步", null,
                "—", false, false, false, null);
        pingRow = Ui.valueRow(context, palette, R.drawable.ic_signal, "通信状态", null,
                "检测中…", false, false, false, host::refreshPublic);
        queueRow = Ui.valueRow(context, palette, R.drawable.ic_upload, "待发队列", null,
                "0 条", false, false, false, null);
        connection.add(serverRow.view);
        connection.add(pingRow.view);
        connection.add(syncRow.view);
        connection.add(queueRow.view);
        addBody(Ui.listPanel(context, palette, connection), 8f);

        footnote = Ui.text(activity, "", 13f, palette.ink3);
        addBody(footnote, 14f);

        buildQuickActions();
        refresh();
    }

    // ---------------------------------------------------------------- 数据入口

    public void showPresence(Presence data) {
        this.presence = data;
        if (data.nickname != null && !data.nickname.isEmpty()) {
            setPillText(data.nickname);
        }
        buildDeviceRows();
        refresh();
    }

    /** 拉不到公开状态时：保留已有内容，只在没有旧数据时把话说清楚。 */
    public void showError(String message) {
        if (presence == null) {
            figure.set("—", "台在线", 96f);
            statement.setText("暂时读不到公开状态");
            note.setText(message);
            showDeviceMessage(R.drawable.ic_warning, message);
        } else {
            note.setText("上次更新：" + TimeText.relative(presence.updatedAt) + " · 刷新失败");
        }
        updateFootnote();
    }

    @Override
    public void refresh() {
        buildQuickActions();
        serverRow.value.setText(Ui.hostOf(prefs.baseUrl()));
        syncRow.value.setText(prefs.lastSyncAt() == 0L
                ? "—" : TimeText.relative(prefs.lastSyncAt()));
        probeAsync();
        if (prefs.paused()) {
            statement.setText("已暂停上报");
            note.setText("这台手机不再上报，公开页会把它显示为离线");
        } else if (!prefs.paired()) {
            statement.setText("还没有配对");
            note.setText("去「设置」填入服务器地址与设备令牌，才会开始上报");
        } else if (prefs.needsRepair()) {
            statement.setText("配对已失效");
            note.setText("令牌被撤销或设备被停用，请重新配对");
        } else if (presence != null) {
            figure.set(String.valueOf(presence.onlineCount()), "台在线", 96f);
            statement.setText(presence.privacyMode
                    ? "隐私模式：暂不展示详细状态" : presence.label);
            String hint = presence.contactHint;
            note.setText(hint == null || hint.isEmpty()
                    ? "更新于 " + TimeText.relative(presence.updatedAt) : hint);
        }
        updateFootnote();
    }

    private void updateFootnote() {
        if (!prefs.paired()) {
            footnote.setText("尚未配置服务器");
            return;
        }
        String host = hostOf(prefs.baseUrl());
        footnote.setText("数据来自 " + host + " · 每 15 秒刷新");
    }

    /**
     * 通信状态：后台打一次 /healthz，拿延迟与可达性。
     *
     * <p>面板里那一行是「唯一」允许用琥珀的地方 —— 通了用 tint 点，不通保持灰。</p>
     */
    private void probeAsync() {
        if (probing) {
            return;
        }
        probing = true;
        PresenceApp app = PresenceApp.get(activity);
        app.background().execute(() -> {
            com.ciallo.status_online.net.ServerProbe.Result result =
                    com.ciallo.status_online.net.ServerProbe.probe(prefs);
            int queued = app.store().queueCount();
            activity.runOnUiThread(() -> {
                probing = false;
                lastProbe = result;
                applyProbe(result, queued);
            });
        });
    }

    /** 工具栏刷新按钮的即时反馈：先把它标成「刷新中」，结果回来再覆盖。 */
    public void markRefreshing() {
        if (pingRow != null) {
            pingRow.value.setText("刷新中…");
            pingRow.value.setTextColor(palette.ink2);
        }
    }

    private void applyProbe(com.ciallo.status_online.net.ServerProbe.Result result, int queued) {
        boolean ok = result.ok;
        pingRow.value.setText(ok
                ? ("正常 · " + result.latencyMs + " ms")
                : result.detail);
        // 通了用琥珀（这是本屏的「现在」那一处），不通保持灰 —— 不用红绿，设计稿不允许。
        pingRow.value.setTextColor(ok ? palette.tint : palette.ink2);
        queueRow.value.setText(queued == 0 ? "0 条" : queued + " 条待发");
        queueRow.value.setTextColor(queued == 0 ? palette.ink2 : palette.tint);
    }

    private static String hostOf(String baseUrl) {
        try {
            URI uri = new URI(baseUrl);
            String host = uri.getHost();
            int port = uri.getPort();
            return host == null ? baseUrl : (port > 0 ? host + ":" + port : host);
        } catch (Exception ignored) {
            return baseUrl;
        }
    }

    private void buildQuickActions() {
        quickRow.removeAllViews();
        addQuickTile(Ui.quickTile(context, palette, R.drawable.ic_refresh, "刷新", false,
                host::refreshPublic), 0);
        addQuickTile(Ui.quickTile(context, palette, R.drawable.ic_external, "公开页", false,
                host::openPublicPage), 12);
        boolean paused = prefs.paused();
        addQuickTile(Ui.quickTile(context, palette,
                paused ? R.drawable.ic_play : R.drawable.ic_power,
                paused ? "恢复" : "暂停", true, host::togglePause), 12);
    }

    private void addQuickTile(View tile, int marginStartDp) {
        LinearLayout.LayoutParams params =
                new LinearLayout.LayoutParams(0, Ui.dp(activity, 76), 1f);
        params.setMarginStart(Ui.dp(activity, marginStartDp));
        quickRow.addView(tile, params);
    }

    // ---------------------------------------------------------------- 设备行

    private void buildDeviceRows() {
        deviceRows.removeAllViews();
        if (presence == null) {
            return;
        }
        List<PublicDevice> devices = presence.devices;
        if (devices.isEmpty()) {
            showDeviceMessage(R.drawable.ic_info, "还没有公开设备");
            return;
        }
        boolean currentUsed = false;
        for (int i = 0; i < devices.size(); i++) {
            PublicDevice device = devices.get(i);
            Integer battery = device.battery();
            // 设计稿：一个列表里最多一行算「现在」。多台设备同时活跃时只高亮第一台。
            boolean current = device.isNow() && !currentUsed;
            currentUsed |= current;
            LinearLayout row = Ui.listRow(context, palette, iconFor(device.kind),
                    device.name, deviceSub(device),
                    battery == null ? null : battery + "%",
                    current, device.isMuted(), true,
                    () -> showDeviceSheet(device));
            deviceRows.addView(row);
            if (i < devices.size() - 1) {
                deviceRows.addView(Ui.hairline(context, palette, 60));
            }
        }
    }

    private void showDeviceMessage(int iconRes, String text) {
        deviceRows.removeAllViews();
        LinearLayout row = Ui.row(context);
        row.setPadding(Ui.dp(activity, 18), 0, Ui.dp(activity, 18), 0);
        row.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(activity, 54)));
        row.addView(Ui.icon(context, iconRes, 18, palette.ink2));
        TextView message = Ui.text(context, text, 15f, palette.ink2);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        params.setMarginStart(Ui.dp(activity, 12));
        row.addView(message, params);
        deviceRows.addView(row);
    }

    private static int iconFor(String kind) {
        switch (kind) {
            case "phone":
                return R.drawable.ic_phone;
            case "watch":
                return R.drawable.ic_watch;
            case "desktop":
            case "laptop":
                return R.drawable.ic_laptop;
            default:
                return R.drawable.ic_app;
        }
    }

    private static String deviceSub(PublicDevice device) {
        StringBuilder builder = new StringBuilder(
                device.stateLabel == null || device.stateLabel.isEmpty() ? "状态未知" : device.stateLabel);
        if (device.lastSeenAt > 0L) {
            builder.append(" · ").append(TimeText.relative(device.lastSeenAt));
        } else if (!device.online) {
            builder.append(" · 离线");
        }
        return builder.toString();
    }

    // ---------------------------------------------------------------- 设备详情

    private void showDeviceSheet(PublicDevice device) {
        LinearLayout content = Ui.column(activity);
        content.setPadding(0, 0, 0, Ui.dp(activity, 4));

        content.addView(Ui.infoRow(context, palette, "状态",
                device.stateLabel.isEmpty() ? "状态未知" : device.stateLabel));
        content.addView(Ui.infoRow(context, palette, "类型",
                PublicDevice.kindLabel(device.kind) + " · " + device.platform));
        content.addView(Ui.infoRow(context, palette, "数据新鲜度", freshnessLabel(device.freshness)));

        Integer battery = device.battery();
        if (battery != null) {
            Boolean charging = device.charging();
            content.addView(Ui.infoRow(context, palette, "电量",
                    battery + "%" + (charging != null && charging ? " · 充电中" : "")));
        }
        if (!device.network().isEmpty()) {
            content.addView(Ui.infoRow(context, palette, "网络",
                    PublicDevice.networkLabel(device.network())));
        }
        Boolean screenOn = device.screenOn();
        if (screenOn != null) {
            content.addView(Ui.infoRow(context, palette, "屏幕", screenOn ? "点亮" : "熄灭"));
        }
        Boolean locked = device.screenLocked();
        if (locked != null) {
            content.addView(Ui.infoRow(context, palette, "锁屏", locked ? "已锁定" : "未锁定"));
        }
        String foreground = device.foregroundLabel();
        if (!foreground.isEmpty()) {
            content.addView(Ui.infoRow(context, palette, "前台", foreground));
        }
        Double cpu = device.cpu();
        if (cpu != null) {
            content.addView(Ui.infoRow(context, palette, "CPU",
                    Math.round(cpu) + "%"));
        }
        Double memory = device.memory();
        if (memory != null) {
            content.addView(Ui.infoRow(context, palette, "内存",
                    Math.round(memory) + "%"));
        }
        Boolean keyboard = device.keyboardActive();
        if (keyboard != null) {
            content.addView(Ui.infoRow(context, palette, "键盘", keyboard ? "有输入" : "无输入"));
        }
        if (device.lastSeenAt > 0L) {
            content.addView(Ui.infoRow(context, palette, "最近在线",
                    TimeText.clock(device.lastSeenAt)));
        }

        TextView footer = Ui.text(context,
                "只展示服务端白名单允许公开的字段；未上报的字段不会用旧值顶替。",
                13f, palette.ink3);
        footer.setPadding(Ui.dp(activity, 20), Ui.dp(activity, 10), Ui.dp(activity, 20),
                Ui.dp(activity, 8));
        content.addView(footer);

        Sheet.show(activity, palette, device.name, content);
    }

    private static String freshnessLabel(String freshness) {
        switch (freshness) {
            case "fresh":
                return "新鲜";
            case "stale":
                return "已过期";
            default:
                return "未知";
        }
    }
}



