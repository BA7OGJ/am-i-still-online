package com.ciallo.status_online.screens;

import android.app.Activity;
import android.app.Dialog;
import android.content.Intent;
import android.net.Uri;
import android.provider.Settings;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import androidx.appcompat.widget.SwitchCompat;
import android.widget.TextView;

import com.ciallo.status_online.PresenceApp;
import com.ciallo.status_online.WebActivity;
import com.ciallo.status_online.R;
import com.ciallo.status_online.collect.UsageCollector;
import com.ciallo.status_online.data.Prefs;
import com.ciallo.status_online.data.Store;
import com.ciallo.status_online.ui.AtmosphereView;
import com.ciallo.status_online.ui.BaseScreen;
import com.ciallo.status_online.ui.Palette;
import com.ciallo.status_online.ui.ThemeSpec;
import com.ciallo.status_online.ui.Sheet;
import com.ciallo.status_online.ui.Ui;

import java.util.ArrayList;
import java.util.List;

/**
 * 设置：连接、采集开关、隐私、关于。
 *
 * <p>列表大标题屏：安静的画布 + 34pt 粗体标题 + 四组玻璃列表面板。
 * 令牌永远不显示明文，只显示「已安全保存」。</p>
 */
public class SettingsScreen extends BaseScreen {

    /** 通知权限请求码（由 Activity 代发，结果回来后走 refresh 同步状态）。 */
    private static final int REQUEST_NOTIFY_PERMISSION = 2001;
    /** 选背景图的请求码。 */
    private static final int REQUEST_PICK_BACKDROP = 2002;

    private final Host host;
    private final Prefs prefs;
    private final Store store;

    private Ui.ValueRow serverRow;
    private Ui.ValueRow deviceRow;
    private Ui.ValueRow tokenRow;
    private Ui.ValueRow statusRow;
    private Ui.ValueRow clearRow;
    private Ui.ValueRow versionRow;
    private Ui.ValueRow publicRow;
    private Ui.ValueRow themeRow;
    private Ui.ValueRow backdropRow;
    private SwitchCompat notifySwitch;
    private SwitchCompat tailnetSwitch;
    private Ui.ValueRow tailnetRow2;
    private Ui.ValueRow tailnetKeyRow;
    /** 用户刚点开「网络变化提醒」，正在等通知权限结果。 */
    private boolean pendingNotifyPermission;

    private SwitchCompat foregroundSwitch;
    private SwitchCompat lastInputSwitch;
    private SwitchCompat pausedSwitch;
    private TextView accessNote;
    private boolean updating;

    public SettingsScreen(Activity activity, Host host) {
        super(activity, AtmosphereView.QUIET, 16, 12);
        this.host = host;
        PresenceApp app = PresenceApp.get(activity);
        this.prefs = app.prefs();
        this.store = app.store();

        setCircle(R.drawable.ic_info, this::showAbout);

        TextView title = Ui.text(context, "设置", 34f, palette.ink, Ui.BOLD);
        addBodyWrap(title, 0f);

        // ---------------------------------------------------------------- 连接
        addBodyWrap(Ui.sectionLabel(context, palette, "连接"), 20f);
        List<View> connection = new ArrayList<>();
        serverRow = Ui.valueRow(context, palette, R.drawable.ic_server, "服务器", null,
                "未配置", false, false, true, host::openPairing);
        deviceRow = Ui.valueRow(context, palette, R.drawable.ic_phone, "设备", null,
                "未配对", false, false, false, null);
        tokenRow = Ui.valueRow(context, palette, R.drawable.ic_key, "配对令牌", null,
                "未保存", false, false, true, host::openPairing);
        statusRow = Ui.valueRow(context, palette, R.drawable.ic_dot, "连接状态", null,
                "未配对", false, false, false, null);
        connection.add(serverRow.view);
        connection.add(deviceRow.view);
        connection.add(tokenRow.view);
        connection.add(statusRow.view);
        addBody(Ui.listPanel(context, palette, connection), 8f);

        // ---------------------------------------------------------------- 外观
        addBodyWrap(Ui.sectionLabel(context, palette, "外观"), 20f);
        List<View> appearance = new ArrayList<>();
        themeRow = Ui.valueRow(context, palette, R.drawable.ic_palette, "配色", null,
                paletteName(), false, false, true, this::showThemeSheet);
        backdropRow = Ui.valueRow(context, palette, R.drawable.ic_image, "背景", null,
                com.ciallo.status_online.ui.Backdrop.label(context), false, false, true,
                this::showBackdropSheet);
        appearance.add(backdropRow.view);
        appearance.add(themeRow.view);
        appearance.add(Ui.listRow(context, palette, R.drawable.ic_moon, "深色",
                "「暗黑」配色始终深色；其它配色跟随系统",
                ThemeSpec.MIDNIGHT.equals(palette.themeId) ? "固定" : (palette.dark ? "跟随·深" : "跟随·浅"),
                false, false, false, null));
        addBody(Ui.listPanel(context, palette, appearance), 8f);

        // ---------------------------------------------------------------- 网络
        addBodyWrap(Ui.sectionLabel(context, palette, "网络"), 20f);
        List<View> network = new ArrayList<>();
        LinearLayout notifyRow = Ui.switchRow(context, palette, R.drawable.ic_signal,
                "网络变化提醒", "Wi-Fi / 移动数据 / 出口 IP 变化时通知",
                prefs.networkNotify(), true, (button, checked) -> onNotifyToggled(checked));
        notifySwitch = Ui.switchOf(notifyRow);
        network.add(notifyRow);
        network.add(Ui.valueRow(context, palette, R.drawable.ic_link, "出口 IP 探测",
                null, probeModeLabel(), false, false, true,
                this::showProbeModeSheet).view);
        network.add(Ui.listRow(context, palette, R.drawable.ic_info,
                "信号只存本机", null, "仅本地",
                false, false, false, null));
        addBody(Ui.listPanel(context, palette, network), 8f);

        // ---------------------------------------------------------------- 内嵌 tailnet
        addBodyWrap(Ui.sectionLabel(context, palette, "内嵌 Tailnet"), 20f);
        List<View> tailnet = new ArrayList<>();
        LinearLayout tailnetRow = Ui.switchRow(context, palette, R.drawable.ic_link,
                "启用内嵌节点", "App 自己加入 tailnet，不占系统 VPN",
                prefs.tailnetEnabled(), true, (button, checked) -> onTailnetToggled(checked));
        tailnetSwitch = Ui.switchOf(tailnetRow);
        tailnet.add(tailnetRow);
        tailnetKeyRow = Ui.valueRow(context, palette, R.drawable.ic_key, "预授权 key",
                null,
                prefs.hasTailnetAuthKey() ? "已安全保存" : "未设置",
                false, false, true, this::showTailnetKeySheet);
        tailnet.add(tailnetKeyRow.view);
        tailnet.add(Ui.listRow(context, palette, R.drawable.ic_globe, "内嵌浏览",
                "打开 tailnet 群组内的页面", null, false, false, true, this::openWebBrowser));
        tailnetRow2 = Ui.valueRow(context, palette, R.drawable.ic_info, "连接状态",
                null, tailnetStatus(), false, false, false, null);
        tailnet.add(tailnetRow2.view);
        addBody(Ui.listPanel(context, palette, tailnet), 8f);

        // ---------------------------------------------------------------- 采集
        addBodyWrap(Ui.sectionLabel(context, palette, "采集"), 20f);
        List<View> collecting = new ArrayList<>();
        collecting.add(Ui.listRow(context, palette, R.drawable.ic_battery, "电量与充电",
                "系统公开 API，无需权限", "自动", false, false, false, null));
        collecting.add(Ui.listRow(context, palette, R.drawable.ic_wifi, "网络类型",
                "只报类型，不读 SSID", "仅类型", false, false, false, null));
        collecting.add(Ui.listRow(context, palette, R.drawable.ic_screen, "屏幕点亮",
                "PowerManager，无需权限", "自动", false, false, false, null));

        LinearLayout foregroundRow = Ui.switchRow(context, palette, R.drawable.ic_app,
                "前台应用", "需要「使用情况访问」", prefs.collectForeground(), true,
                (button, checked) -> onForegroundToggled(checked));
        foregroundSwitch = Ui.switchOf(foregroundRow);
        collecting.add(foregroundRow);

        LinearLayout lastInputRow = Ui.switchRow(context, palette, R.drawable.ic_clock,
                "最近输入", "弱证据，只报时间戳", prefs.collectLastInput(), true,
                (button, checked) -> onLastInputToggled(checked));
        lastInputSwitch = Ui.switchOf(lastInputRow);
        collecting.add(lastInputRow);
        addBody(Ui.listPanel(context, palette, collecting), 8f);

        accessNote = Ui.text(context,
                "「前台应用」与「最近输入」需要先在系统设置里授予使用情况访问；未授权时其余字段照常上报。",
                13f, palette.ink3);
        accessNote.setPadding(Ui.dp(activity, 18), Ui.dp(activity, 8), 0, 0);
        addBody(accessNote, 2f);

        // ---------------------------------------------------------------- 隐私
        addBodyWrap(Ui.sectionLabel(context, palette, "隐私"), 20f);
        List<View> privacy = new ArrayList<>();
        LinearLayout pausedRow = Ui.switchRow(context, palette, R.drawable.ic_power,
                "暂停上报", "暂停后公开页会显示这台设备离线", prefs.paused(), true,
                (button, checked) -> onPausedToggled(checked));
        pausedSwitch = Ui.switchOf(pausedRow);
        privacy.add(pausedRow);
        clearRow = Ui.valueRow(context, palette, R.drawable.ic_trash, "清除本地缓存",
                "队列与上报记录", "0 条", false, false, true, this::confirmClear);
        privacy.add(clearRow.view);
        privacy.add(Ui.listRow(context, palette, R.drawable.ic_shield, "隐私说明",
                null, null, false, false, true, this::showPrivacy));
        addBody(Ui.listPanel(context, palette, privacy), 8f);

        // ---------------------------------------------------------------- 关于
        addBodyWrap(Ui.sectionLabel(context, palette, "关于"), 20f);
        List<View> about = new ArrayList<>();
        versionRow = Ui.valueRow(context, palette, R.drawable.ic_info, "版本", null,
                versionName(), false, false, false, null);
        about.add(versionRow.view);
        about.add(Ui.valueRow(context, palette, R.drawable.ic_external, "GitHub",
                null, "am-i-still-online", false, false, true, this::openGithub).view);
        publicRow = Ui.valueRow(context, palette, R.drawable.ic_external, "公开页", null,
                "未配置", false, false, true, host::openPublicPage);
        about.add(publicRow.view);
        addBody(Ui.listPanel(context, palette, about), 8f);

        TextView footer = Ui.text(context,
                "设备令牌保存在本机 Android Keystore；日志不含令牌、包名原文与字段原始值。",
                13f, palette.ink3);
        footer.setPadding(0, Ui.dp(activity, 14), 0, 0);
        addBody(footer, 0f);

        refresh();
    }

    // ---------------------------------------------------------------- 刷新

    @Override
    public void refresh() {
        updating = true;
        serverRow.value.setText(Ui.hostOf(prefs.baseUrl()));
        deviceRow.value.setText(prefs.paired()
                ? prefs.deviceName() + " · " + prefs.deviceId() : "未配对");
        tokenRow.value.setText(prefs.paired() ? "已安全保存" : "未保存");
        statusRow.value.setText(statusText());
        boolean access = UsageCollector.hasAccess(context);
        foregroundSwitch.setChecked(prefs.collectForeground() && access);
        lastInputSwitch.setChecked(prefs.collectLastInput() && access);
        pausedSwitch.setChecked(prefs.paused());
        if (pendingNotifyPermission
                && com.ciallo.status_online.notify.NetworkNotifier.canNotify(context)) {
            prefs.setNetworkNotify(true);
            pendingNotifyPermission = false;
        }
        if (tailnetKeyRow != null) {
            tailnetKeyRow.value.setText(prefs.hasTailnetAuthKey() ? "已安全保存" : "未设置");
        }
        if (tailnetRow2 != null) {
            tailnetRow2.value.setText(tailnetStatus());
        }
        if (notifySwitch != null) {
            notifySwitch.setChecked(prefs.networkNotify()
                    && com.ciallo.status_online.notify.NetworkNotifier.canNotify(context));
        }
        clearRow.value.setText(store.queueCount() + " 条");
        versionRow.value.setText(versionName());
        publicRow.value.setText(Ui.hostOf(prefs.publicUrl()));
        accessNote.setVisibility(access ? View.GONE : View.VISIBLE);
        if (themeRow != null) {
            themeRow.value.setText(paletteName());
        }
        updating = false;
    }

    private String paletteName() {
        return ThemeSpec.byId(palette.themeId).name;
    }

    /** 内嵌 tailnet 的开关：开了才加载 native 库并在后台起节点。 */
    private void onTailnetToggled(boolean checked) {
        if (updating) {
            return;
        }
        if (!checked) {
            com.ciallo.status_online.net.TailnetBridge.stop(activity);
            refresh();
            return;
        }
        if (!prefs.hasTailnetAuthKey()) {
            // 没有 key 就起不来。开关必须先退回关闭：不然用户点开、关掉弹窗，
            // 开关会停在"已启用"而实际什么都没起 —— 这就是之前那个 UI 状态不一致。
            if (tailnetSwitch != null) {
                updating = true;
                tailnetSwitch.setChecked(false);
                updating = false;
            }
            prefs.setTailnetEnabled(false);
            showTailnetKeySheet();
            return;
        }
        prefs.setTailnetEnabled(true);
        com.ciallo.status_online.net.TailnetBridge.startAsync(activity);
        refresh();
    }

    private String tailnetStatus() {
        if (!prefs.tailnetEnabled()) {
            return "未启用";
        }
        return com.ciallo.status_online.net.TailnetBridge.statusText(activity);
    }

    /** 预授权 key：输入框不显示明文，保存后只写 Keystore blob。 */
    private void showTailnetKeySheet() {
        LinearLayout content = Ui.column(activity);
        content.setPadding(Ui.dp(activity, 16), 0, Ui.dp(activity, 16), Ui.dp(activity, 8));
        TextView hint = Ui.text(activity,
                "在 tailnet 管理台生成一个预授权 key（tskey-auth-…）。它只留在本机 Keystore，"
                        + "不会上传、不会显示明文、也不会写日志。",
                14f, palette.ink2);
        hint.setLineSpacing(0f, 1.25f);
        content.addView(hint);

        EditText input = new EditText(activity);
        input.setHint("tskey-auth-…");
        input.setTextSize(16f);
        input.setTextColor(palette.ink);
        input.setHintTextColor(palette.ink3);
        input.setSingleLine(true);
        input.setBackground(null);
        input.setPadding(0, Ui.dp(activity, 8), 0, Ui.dp(activity, 8));
        LinearLayout.LayoutParams inputParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        inputParams.topMargin = Ui.dp(activity, 14);
        content.addView(input, inputParams);
        content.addView(Ui.hairline(activity, palette, 0));

        final Dialog[] holder = new Dialog[1];
        LinearLayout button = Ui.row(activity);
        button.setGravity(android.view.Gravity.CENTER);
        button.setBackground(new com.ciallo.status_online.ui.GlassDrawable(
                palette.glow, palette.rimTop, palette.rimBottom, Ui.dp(activity, 24)));
        button.addView(Ui.text(activity, "保存", 17f, palette.ink, Ui.MEDIUM));
        LinearLayout.LayoutParams buttonParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(activity, 48));
        buttonParams.topMargin = Ui.dp(activity, 20);
        content.addView(button, buttonParams);
        button.setClickable(true);
        button.setOnClickListener(v -> {
            CharSequence text = input.getText();
            // 留空保存 = 清除已存的 key（用户需要有这个出口）。
            prefs.setTailnetAuthKey(text == null ? "" : text.toString());
            // 填完 key 不顺手就开：由用户明确再点一次开关。
            if (holder[0] != null) {
                holder[0].dismiss();
            }
            refresh();
        });
        holder[0] = Sheet.show(activity, palette, "预授权 key", content);
    }

    /** 打开内嵌浏览器（出口走内嵌 tailnet）。 */
    private void openWebBrowser() {
        activity.startActivity(new Intent(activity, WebActivity.class));
    }

    /** 关于 → GitHub。用系统浏览器打开，App 内不留 WebView。 */
    private void openGithub() {
        try {
            activity.startActivity(new Intent(Intent.ACTION_VIEW,
                    Uri.parse("https://github.com/BA7OGJ/am-i-still-online")));
        } catch (RuntimeException ignored) {
            // 没有浏览器就什么都不做，不要在设置页弹错误。
        }
    }

    /** 选背景图的结果：Activity 转发进来。 */
    public void onPickResult(int requestCode, int resultCode, Intent data) {
        if (requestCode != REQUEST_PICK_BACKDROP) {
            return;
        }
        if (resultCode != Activity.RESULT_OK || data == null || data.getData() == null) {
            return;
        }
        if (com.ciallo.status_online.ui.Backdrop.setPhoto(activity, data.getData())) {
            activity.recreate();
        }
    }

    /** 背景：默认氛围 / 四种纯色 / 相册选图。 */
    private void showBackdropSheet() {
        LinearLayout content = Ui.column(activity);
        content.setPadding(Ui.dp(activity, 16), 0, Ui.dp(activity, 16), Ui.dp(activity, 8));
        final Dialog[] holder = new Dialog[1];
        content.addView(makeBackdropRow("默认氛围", null, 0,
                com.ciallo.status_online.ui.Backdrop.KIND_ATMOSPHERE.equals(prefs.backdropKind()),
                () -> {
                    com.ciallo.status_online.ui.Backdrop.reset(activity);
                    activity.recreate();
                }, holder));
        for (int i = 0; i < com.ciallo.status_online.ui.Backdrop.SOLID_IDS.length; i++) {
            final String id = com.ciallo.status_online.ui.Backdrop.SOLID_IDS[i];
            final int color = com.ciallo.status_online.ui.Backdrop.SOLID_COLORS[i];
            boolean active = com.ciallo.status_online.ui.Backdrop.KIND_SOLID.equals(prefs.backdropKind())
                    && id.equals(prefs.backdropSolid());
            content.addView(makeBackdropRow(com.ciallo.status_online.ui.Backdrop.SOLID_NAMES[i],
                    color, 0, active, () -> {
                        com.ciallo.status_online.ui.Backdrop.setSolid(activity, id);
                        activity.recreate();
                    }, holder));
        }
        content.addView(makeBackdropRow("从相册选图", 0, R.drawable.ic_image,
                com.ciallo.status_online.ui.Backdrop.KIND_PHOTO.equals(prefs.backdropKind()),
                () -> {
                    Intent pick = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                    pick.addCategory(Intent.CATEGORY_OPENABLE);
                    pick.setType("image/*");
                    try {
                        activity.startActivityForResult(pick, REQUEST_PICK_BACKDROP);
                    } catch (RuntimeException ignored) {
                        // 没有文件选择器就跳过
                    }
                }, holder));
        holder[0] = Sheet.show(activity, palette, "背景", content);
    }

    private View makeBackdropRow(String label, Integer swatchColor, int iconRes, boolean active,
                                 Runnable action, Dialog[] holder) {
        LinearLayout row = Ui.row(activity);
        row.setBackground(new com.ciallo.status_online.ui.GlassDrawable(
                active ? palette.alpha(palette.tint, 0.10f) : palette.glass,
                palette.rimTop, palette.rimBottom, Ui.dp(activity, 20)));
        row.setPadding(Ui.dp(activity, 14), Ui.dp(activity, 12),
                Ui.dp(activity, 14), Ui.dp(activity, 12));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        params.bottomMargin = Ui.dp(activity, 10);
        row.setLayoutParams(params);
        if (swatchColor != null) {
            View swatch = new View(activity);
            swatch.setBackground(new com.ciallo.status_online.ui.GlassDrawable(
                    swatchColor, palette.rimTop, palette.rimBottom, Ui.dp(activity, 8)));
            LinearLayout.LayoutParams swatchParams =
                    new LinearLayout.LayoutParams(Ui.dp(activity, 34), Ui.dp(activity, 24));
            swatchParams.setMarginEnd(Ui.dp(activity, 12));
            row.addView(swatch, swatchParams);
        } else if (iconRes != 0) {
            row.addView(Ui.icon(activity, iconRes, 20, palette.ink2),
                    new LinearLayout.LayoutParams(Ui.dp(activity, 20), Ui.dp(activity, 20)));
            View gap = new View(activity);
            LinearLayout.LayoutParams gapParams =
                    new LinearLayout.LayoutParams(Ui.dp(activity, 12), 1);
            row.addView(gap, gapParams);
        }
        row.addView(Ui.text(activity, label, 17f, palette.ink,
                        active ? Ui.MEDIUM : Ui.REGULAR),
                new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        if (active) {
            row.addView(Ui.icon(activity, R.drawable.ic_check, 16, palette.tint),
                    new LinearLayout.LayoutParams(Ui.dp(activity, 16), Ui.dp(activity, 16)));
        }
        row.setClickable(true);
        row.setOnClickListener(v -> {
            if (holder[0] != null) {
                holder[0].dismiss();
            }
            action.run();
        });
        return row;
    }

    private String probeModeLabel() {        String mode = prefs.exitIpProbeMode();
        if ("off".equals(mode)) {
            return "已关闭";
        }
        if ("interval".equals(mode)) {
            return "每 " + prefs.exitIpProbeMinutes() + " 分钟";
        }
        return "仅变化时";
    }

    /** 网络提醒：先申请通知权限（API 33+），拿到才打开开关。 */
    private void onNotifyToggled(boolean checked) {
        if (updating) {
            return;
        }
        if (!checked) {
            prefs.setNetworkNotify(false);
            refresh();
            return;
        }
        if (!com.ciallo.status_online.notify.NetworkNotifier.canNotify(activity)
                && android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.TIRAMISU) {
            pendingNotifyPermission = true;
            activity.requestPermissions(
                    new String[] {android.Manifest.permission.POST_NOTIFICATIONS},
                    REQUEST_NOTIFY_PERMISSION);
            return;
        }
        prefs.setNetworkNotify(true);
        refresh();
    }

    /** 出口 IP 探测方式：关闭 / 仅变化 / 定时（定时再选间隔）。 */
    private void showProbeModeSheet() {
        LinearLayout content = Ui.column(activity);
        content.setPadding(Ui.dp(activity, 16), 0, Ui.dp(activity, 16), Ui.dp(activity, 8));
        final Dialog[] holder = new Dialog[1];
        String[][] options = {
                {"off", "关闭探测", "不发任何探测请求"},
                {"change", "仅网络变化时", "换网时才问一次，最省电"},
                {"interval", "定时探测", "另有周期任务会顺带探测"}
        };
        for (String[] option : options) {
            final String id = option[0];
            boolean active = id.equals(prefs.exitIpProbeMode());
            LinearLayout row = Ui.row(activity);
            row.setBackground(new com.ciallo.status_online.ui.GlassDrawable(
                    active ? palette.alpha(palette.tint, 0.10f) : palette.glass,
                    palette.rimTop, palette.rimBottom, Ui.dp(activity, 20)));
            row.setPadding(Ui.dp(activity, 14), Ui.dp(activity, 12),
                    Ui.dp(activity, 14), Ui.dp(activity, 12));
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            params.bottomMargin = Ui.dp(activity, 10);
            content.addView(row, params);
            LinearLayout text = Ui.column(activity);
            row.addView(text, new LinearLayout.LayoutParams(
                    0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
            text.addView(Ui.text(activity, option[1], 17f, palette.ink,
                    active ? Ui.MEDIUM : Ui.REGULAR));
            TextView hint = Ui.text(activity, option[2], 13f, palette.ink2);
            LinearLayout.LayoutParams hintParams = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            hintParams.topMargin = Ui.dp(activity, 2);
            text.addView(hint, hintParams);
            if (active) {
                row.addView(Ui.icon(activity, R.drawable.ic_check, 16, palette.tint),
                        new LinearLayout.LayoutParams(Ui.dp(activity, 16), Ui.dp(activity, 16)));
            }
            row.setClickable(true);
            row.setOnClickListener(v -> {
                prefs.setExitIpProbeMode(id);
                if (holder[0] != null) {
                    holder[0].dismiss();
                }
                if ("interval".equals(id)) {
                    showProbeIntervalSheet();
                }
                refresh();
            });
        }
        holder[0] = Sheet.show(activity, palette, "出口 IP 探测", content);
    }

    private void showProbeIntervalSheet() {
        LinearLayout content = Ui.column(activity);
        content.setPadding(Ui.dp(activity, 16), 0, Ui.dp(activity, 16), Ui.dp(activity, 8));
        final Dialog[] holder = new Dialog[1];
        for (int minutes : new int[] {5, 15, 30, 60}) {
            final int value = minutes;
            boolean active = minutes == prefs.exitIpProbeMinutes();
            LinearLayout row = Ui.row(activity);
            row.setBackground(new com.ciallo.status_online.ui.GlassDrawable(
                    active ? palette.alpha(palette.tint, 0.10f) : palette.glass,
                    palette.rimTop, palette.rimBottom, Ui.dp(activity, 20)));
            row.setPadding(Ui.dp(activity, 16), Ui.dp(activity, 14),
                    Ui.dp(activity, 16), Ui.dp(activity, 14));
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            params.bottomMargin = Ui.dp(activity, 8);
            content.addView(row, params);
            row.addView(Ui.text(activity, "每 " + minutes + " 分钟", 17f, palette.ink,
                    active ? Ui.MEDIUM : Ui.REGULAR),
                    new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
            if (active) {
                row.addView(Ui.icon(activity, R.drawable.ic_check, 16, palette.tint),
                        new LinearLayout.LayoutParams(Ui.dp(activity, 16), Ui.dp(activity, 16)));
            }
            row.setClickable(true);
            row.setOnClickListener(v -> {
                prefs.setExitIpProbeMinutes(value);
                if (holder[0] != null) {
                    holder[0].dismiss();
                }
                refresh();
            });
        }
        holder[0] = Sheet.show(activity, palette, "探测间隔", content);
    }

    /**
     * 主题选择：三种配色各自带一块小预览（画布 + 玻璃 + 一抹色调），
     * 选完直接 recreate —— 所有屏都从 {@link com.ciallo.status_online.ui.Palette} 取色，
     * 重建后自然全部换掉，不需要逐个通知。
     */
    private void showThemeSheet() {
        LinearLayout content = Ui.column(activity);
        content.setPadding(Ui.dp(activity, 16), 0, Ui.dp(activity, 16), Ui.dp(activity, 8));
        final Dialog[] holder = new Dialog[1];
        for (final String id : ThemeSpec.IDS) {
            ThemeSpec spec = ThemeSpec.byId(id);
            Palette preview = Palette.of(activity, id);
            LinearLayout row = Ui.row(activity);
            row.setBackground(new com.ciallo.status_online.ui.GlassDrawable(
                    id.equals(palette.themeId) ? palette.alpha(palette.tint, 0.10f)
                            : palette.glass,
                    palette.rimTop, palette.rimBottom, Ui.dp(activity, 20)));
            row.setPadding(Ui.dp(activity, 14), Ui.dp(activity, 12),
                    Ui.dp(activity, 14), Ui.dp(activity, 12));
            LinearLayout.LayoutParams rowParams = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            rowParams.bottomMargin = Ui.dp(activity, 10);
            content.addView(row, rowParams);

            // 预览：画布 + 玻璃面板 + 色调圆点，一眼看出这套配色的性格。
            FrameLayout swatch = new FrameLayout(activity);
            swatch.setBackground(new com.ciallo.status_online.ui.GlassDrawable(
                    preview.canvas, preview.rimTop, preview.rimBottom, Ui.dp(activity, 12)));
            LinearLayout.LayoutParams swatchParams =
                    new LinearLayout.LayoutParams(Ui.dp(activity, 56), Ui.dp(activity, 40));
            row.addView(swatch, swatchParams);
            View panelDot = new View(activity);
            panelDot.setBackground(new com.ciallo.status_online.ui.GlassDrawable(
                    preview.glass, preview.rimTop, preview.rimBottom, Ui.dp(activity, 7)));
            FrameLayout.LayoutParams dotParams = new FrameLayout.LayoutParams(
                    Ui.dp(activity, 30), Ui.dp(activity, 18));
            dotParams.leftMargin = Ui.dp(activity, 4);
            dotParams.topMargin = Ui.dp(activity, 4);
            swatch.addView(panelDot, dotParams);
            View tintDot = new View(activity);
            tintDot.setBackground(new com.ciallo.status_online.ui.GlassDrawable(
                    preview.tint, 0, 0, Ui.dp(activity, 5)));
            FrameLayout.LayoutParams tintParams = new FrameLayout.LayoutParams(
                    Ui.dp(activity, 10), Ui.dp(activity, 10));
            tintParams.leftMargin = Ui.dp(activity, 36);
            tintParams.topMargin = Ui.dp(activity, 22);
            swatch.addView(tintDot, tintParams);

            LinearLayout text = Ui.column(activity);
            LinearLayout.LayoutParams textParams =
                    new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
            textParams.setMarginStart(Ui.dp(activity, 14));
            row.addView(text, textParams);
            text.addView(Ui.text(activity, spec.name, 17f, palette.ink,
                    id.equals(palette.themeId) ? Ui.MEDIUM : Ui.REGULAR));
            String hint = id.equals(ThemeSpec.MIDNIGHT) ? "近黑画布 · 始终深色"
                    : (id.equals(ThemeSpec.BLUE_PINK) ? "冷白画布 · 蓝与粉" : "暖白画布 · 琥珀");
            TextView hintView = Ui.text(activity, hint, 13f, palette.ink2);
            LinearLayout.LayoutParams hintParams = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            hintParams.topMargin = Ui.dp(activity, 2);
            text.addView(hintView, hintParams);

            if (id.equals(palette.themeId)) {
                row.addView(Ui.icon(activity, R.drawable.ic_check, 16, palette.tint),
                        new LinearLayout.LayoutParams(Ui.dp(activity, 16), Ui.dp(activity, 16)));
            }

            row.setClickable(true);
            row.setOnClickListener(v -> {
                if (!id.equals(palette.themeId)) {
                    prefs.setTheme(id);
                }
                if (holder[0] != null) {
                    holder[0].dismiss();
                }
                activity.recreate();
            });
        }
        holder[0] = Sheet.show(activity, palette, "配色", content);
    }

    private String statusText() {
        if (!prefs.paired()) {
            return "未配对";
        }
        if (prefs.needsRepair()) {
            return "需要重新配对";
        }
        if (prefs.paused()) {
            return "已暂停";
        }
        String result = prefs.lastResult();
        return result.isEmpty() ? "正常" : result;
    }

    private String versionName() {
        try {
            return activity.getPackageManager()
                    .getPackageInfo(activity.getPackageName(), 0).versionName;
        } catch (Exception error) {
            return "0.1";
        }
    }

    // ---------------------------------------------------------------- 交互

    private void onForegroundToggled(boolean checked) {
        if (updating) {
            return;
        }
        if (checked && !UsageCollector.hasAccess(context)) {
            openUsageAccessSettings();
            updating = true;
            foregroundSwitch.setChecked(false);
            updating = false;
            return;
        }
        prefs.setCollectForeground(checked);
        PresenceApp.get(activity).reporter().requestSync("settings");
        refresh();
    }

    private void onLastInputToggled(boolean checked) {
        if (updating) {
            return;
        }
        if (checked && !UsageCollector.hasAccess(context)) {
            openUsageAccessSettings();
            updating = true;
            lastInputSwitch.setChecked(false);
            updating = false;
            return;
        }
        prefs.setCollectLastInput(checked);
        PresenceApp.get(activity).reporter().requestSync("settings");
        refresh();
    }

    private void onPausedToggled(boolean checked) {
        if (updating) {
            return;
        }
        if (checked) {
            PresenceApp.get(activity).reporter().pause();
        } else {
            PresenceApp.get(activity).reporter().resume();
        }
        refresh();
    }

    private void openUsageAccessSettings() {
        try {
            Intent intent = new Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS);
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(intent);
        } catch (Exception error) {
            toast("系统设置里找不到使用情况访问入口");
        }
    }

    private void toast(String message) {
        android.widget.Toast.makeText(activity, message, android.widget.Toast.LENGTH_SHORT).show();
    }

    private void confirmClear() {
        LinearLayout content = Ui.column(activity);
        content.setPadding(Ui.dp(activity, 20), 0, Ui.dp(activity, 20), Ui.dp(activity, 8));
        TextView message = Ui.text(activity,
                "会清掉待发送队列、上报记录与亮屏时间统计；服务器上已有的数据不受影响。",
                15f, palette.ink2);
        message.setLineSpacing(0f, 1.25f);
        content.addView(message);

        final Dialog[] holder = new Dialog[1];
        content.addView(actionButton("清除缓存", palette.error, () -> {
            PresenceApp.get(activity).reporter().clearLocalCache();
            refresh();
            if (holder[0] != null) {
                holder[0].dismiss();
            }
        }), buttonParams(20f));
        content.addView(actionButton("取消", palette.ink2, () -> {
            if (holder[0] != null) {
                holder[0].dismiss();
            }
        }), buttonParams(8f));
        holder[0] = Sheet.show(activity, palette, "清除本地缓存", content);
    }

    private void showPrivacy() {
        LinearLayout content = Ui.column(activity);
        content.setPadding(Ui.dp(activity, 20), 0, Ui.dp(activity, 20), Ui.dp(activity, 12));
        String[] paragraphs = {
                "这个应用只做三件事：读取本机电量、充电、网络类型与屏幕开关；"
                        + "在你授权后读取「前台应用的分类」与「最近输入时间」；把这些值发到你自己配置的服务器。",
                "不会采集：短信、通讯录、通话记录、通知内容、剪贴板、精确定位、Wi-Fi 名称、"
                        + "已安装应用列表、键盘输入内容。",
                "前台应用只上报分类与映射后的显示名，包名原文不出设备；"
                        + "服务端公开接口按白名单序列化，新增字段默认不公开。",
                "设备令牌保存在 Android Keystore 加密后的小文件里，日志与崩溃信息中不出现令牌。",
                "随时可以暂停上报或清除本地缓存；暂停后公开页会显示这台设备离线。"
        };
        for (String paragraph : paragraphs) {
            TextView text = Ui.text(activity, paragraph, 15f, palette.ink2);
            text.setLineSpacing(0f, 1.35f);
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            params.bottomMargin = Ui.dp(activity, 12);
            content.addView(text, params);
        }
        Sheet.show(activity, palette, "隐私说明", content);
    }

    private void showAbout() {
        LinearLayout content = Ui.column(activity);
        content.setPadding(0, 0, 0, Ui.dp(activity, 8));
        content.addView(Ui.infoRow(activity, palette, "应用", "森林状态 · Android 客户端"));
        content.addView(Ui.infoRow(activity, palette, "版本", versionName()));
        content.addView(Ui.infoRow(activity, palette, "协议", "presence v1"));
        content.addView(Ui.infoRow(activity, palette, "设备 ID",
                prefs.paired() ? prefs.deviceId() : "未配对"));
        TextView note = Ui.text(activity,
                "为「个人状态页」项目做的手机端上报器：只上报设备状态，不上报内容。",
                13f, palette.ink3);
        note.setPadding(Ui.dp(activity, 20), Ui.dp(activity, 10), Ui.dp(activity, 20), 0);
        content.addView(note);
        Sheet.show(activity, palette, "关于", content);
    }

    private LinearLayout.LayoutParams buttonParams(float topMarginDp) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(activity, 48));
        params.topMargin = Ui.dp(activity, topMarginDp);
        return params;
    }

    private LinearLayout actionButton(String label, int color, Runnable onClick) {
        LinearLayout button = Ui.row(activity);
        button.setGravity(Gravity.CENTER);
        button.setBackground(new com.ciallo.status_online.ui.GlassDrawable(
                palette.well, palette.rimTop, palette.rimBottom, Ui.dp(activity, 24)));
        button.addView(Ui.text(activity, label, 17f, color, Ui.MEDIUM));
        button.setClickable(true);
        button.setOnClickListener(v -> onClick.run());
        return button;
    }

    /** 打开公开页地址（若配置了单独的网页地址就优先用它）。 */
    public void openPublicUrl() {
        String url = prefs.publicUrl();
        if (url.isEmpty()) {
            return;
        }
        try {
            Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(intent);
        } catch (Exception error) {
            toast("没有可以打开网页的应用");
        }
    }
}












