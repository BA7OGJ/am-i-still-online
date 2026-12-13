package com.ciallo.status_online.ui;

import android.app.Activity;
import android.app.Application;
import android.content.pm.ApplicationInfo;
import android.graphics.Color;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.appcompat.app.AppCompatActivity;

import com.ciallo.status_online.PresenceApp;
import com.ciallo.status_online.R;
import com.ciallo.status_online.data.Prefs;
import com.ciallo.status_online.net.ApiException;

/**
 * 配对 / 重新配对（表单屏）。
 *
 * <p>三个必填项 + 一个可选的公开页地址。提交时先用带鉴权头的 {@code server-time}
 * 校时验证设备 ID 与令牌是否匹配，验证通过才写本地配置；失败会回滚到原来的配对，
 * 不会把用户原来的配置弄丢。</p>
 */
public class PairActivity extends AppCompatActivity {

    private Palette palette;
    private Prefs prefs;
    private EditText baseField;
    private EditText deviceField;
    private EditText tokenField;
    private EditText webField;
    private TextView error;
    private LinearLayout submit;
    private int topInset;
    private int bottomInset;
    private LinearLayout body;
    private FrameLayout toolbar;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        palette = Palette.of(this);
        prefs = PresenceApp.get(this).prefs();
        buildUi();
        edgeToEdge();
    }

    private void edgeToEdge() {
        Window window = getWindow();
        window.setDecorFitsSystemWindows(false);
        window.setStatusBarColor(Color.TRANSPARENT);
        window.setNavigationBarColor(Color.TRANSPARENT);
        window.setStatusBarContrastEnforced(false);
        window.setNavigationBarContrastEnforced(false);
        WindowInsetsController controller = window.getDecorView().getWindowInsetsController();
        if (controller != null) {
            int mask = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                    | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
            controller.setSystemBarsAppearance(Palette.isDark(this) ? 0 : mask, mask);
        }
    }

    private void buildUi() {
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(palette.canvas);
        root.addView(new AtmosphereView(this, palette, AtmosphereView.QUIET),
                new FrameLayout.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setVerticalScrollBarEnabled(false);
        scroll.setClipToPadding(false);
        scroll.addView(buildBody(), new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        root.addView(scroll, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        toolbar = new FrameLayout(this);
        LinearLayout toolbarRow = Ui.row(this);
        FrameLayout.LayoutParams rowParams = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(this, 44));
        rowParams.leftMargin = Ui.dp(this, 20);
        rowParams.rightMargin = Ui.dp(this, 20);
        rowParams.topMargin = Ui.dp(this, 8);
        toolbarRow.addView(Ui.glassCircle(this, palette, R.drawable.ic_close, this::finish),
                new LinearLayout.LayoutParams(Ui.dp(this, 44), Ui.dp(this, 44)));
        toolbar.addView(toolbarRow, rowParams);
        root.addView(toolbar, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        usernamePrefill();

        root.setOnApplyWindowInsetsListener((view, insets) -> {
            topInset = insets.getInsets(WindowInsets.Type.statusBars()).top;
            bottomInset = insets.getInsets(WindowInsets.Type.navigationBars()).bottom;
            toolbar.setPadding(0, topInset, 0, 0);
            body.setPadding(Ui.dp(this, 20), topInset + Ui.dp(this, 44 + 8 + 12),
                    Ui.dp(this, 20), bottomInset + Ui.dp(this, 40));
            return insets;
        });
        setContentView(root);
        root.requestApplyInsets();
    }

    private View buildBody() {
        body = Ui.column(this);

        TextView title = Ui.text(this, "配对这台手机", 34f, palette.ink, Ui.BOLD);
        body.addView(title, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        TextView note = Ui.text(this,
                "从管理台复制设备 ID 与配对令牌。令牌只保存在本机 Keystore，不会出现在日志里。",
                15f, palette.ink2);
        note.setLineSpacing(0f, 1.3f);
        LinearLayout.LayoutParams noteParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        noteParams.topMargin = Ui.dp(this, 8);
        body.addView(note, noteParams);

        GlassPanel panel = new GlassPanel(this, palette, 28f);
        panel.setPadding(Ui.dp(this, 0), Ui.dp(this, 4), 0, Ui.dp(this, 4));
        LinearLayout.LayoutParams panelParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        panelParams.topMargin = Ui.dp(this, 24);
        body.addView(panel, panelParams);

        baseField = Ui.formField(this, palette, "http://192.168.1.10:8765",
                InputType.TYPE_TEXT_VARIATION_URI, prefs.baseUrl());
        deviceField = Ui.formField(this, palette, "dev_1a2b3c4d",
                InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD, prefs.deviceId());
        tokenField = Ui.formField(this, palette, "pst_...",
                InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD, "");
        webField = Ui.formField(this, palette, "同服务器地址",
                InputType.TYPE_TEXT_VARIATION_URI, prefs.configuredPublicUrl());

        panel.addView(Ui.formRow(this, palette, "服务器地址", baseField));
        panel.addView(Ui.hairline(this, palette, 18));
        panel.addView(Ui.formRow(this, palette, "设备 ID", deviceField));
        panel.addView(Ui.hairline(this, palette, 18));
        panel.addView(Ui.formRow(this, palette, "配对令牌", tokenField));
        panel.addView(Ui.hairline(this, palette, 18));
        panel.addView(Ui.formRow(this, palette, "公开页（可选）", webField));

        error = Ui.text(this, "", 15f, palette.error);
        error.setVisibility(View.GONE);
        error.setLineSpacing(0f, 1.25f);
        LinearLayout.LayoutParams errorParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        errorParams.topMargin = Ui.dp(this, 16);
        body.addView(error, errorParams);

        submit = Ui.primaryButton(this, palette, "连接并开始上报", R.drawable.ic_link,
                this::submit);
        LinearLayout.LayoutParams submitParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(this, 50));
        submitParams.topMargin = Ui.dp(this, 20);
        body.addView(submit, submitParams);

        TextView hint = Ui.text(this,
                "地址形如 http://192.168.1.10:8765；公开页留空表示与服务器同源。"
                        + "令牌由管理台「设备」页签发，只显示一次。",
                13f, palette.ink3);
        hint.setLineSpacing(0f, 1.3f);
        LinearLayout.LayoutParams hintParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        hintParams.topMargin = Ui.dp(this, 14);
        body.addView(hint, hintParams);
        return body;
    }

    /** debug 构建里预填模拟器地址，省得每次手输 ip:port。 */
    private void usernamePrefill() {
        boolean debuggable = (getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0;
        if (debuggable && baseField.getText().toString().isEmpty()) {
            baseField.setText("http://10.0.2.2:8765");
        }
    }

    private void submit() {
        hideKeyboard();
        String base = Prefs.normalizeBase(baseField.getText().toString());
        String deviceId = deviceField.getText().toString().trim();
        String token = tokenField.getText().toString().trim();
        String web = Prefs.normalizeBase(webField.getText().toString());

        if (!base.startsWith("http://") && !base.startsWith("https://")) {
            showError("服务器地址要以 http:// 或 https:// 开头");
            return;
        }
        if (!deviceId.startsWith("dev_") || deviceId.length() < 8) {
            showError("设备 ID 形如 dev_1a2b3c4d，从管理台设备详情里复制");
            return;
        }
        if (!token.startsWith("pst_") || token.length() < 16) {
            showError("配对令牌形如 pst_...，只在创建设备时显示一次");
            return;
        }
        if (!web.isEmpty() && !web.startsWith("http://") && !web.startsWith("https://")) {
            showError("公开页地址要以 http:// 或 https:// 开头，或留空");
            return;
        }

        setBusy(true);
        error.setVisibility(View.GONE);

        // 先保存再验证；失败回滚到原配对。
        final String previousBase = prefs.baseUrl();
        final String previousWeb = prefs.configuredPublicUrl();
        final String previousDevice = prefs.deviceId();
        final String previousName = prefs.deviceName();
        final String previousToken = prefs.token();

        prefs.savePairing(base, web, deviceId, "手机", token);
        final PresenceApp app = PresenceApp.get(this);
        app.background().execute(() -> {
            try {
                int offset = app.api().fetchServerOffset();
                prefs.setServerOffset(offset);
                app.reporter().requestSync("pair");
                runOnUiThread(() -> {
                    setResult(Activity.RESULT_OK);
                    finish();
                });
            } catch (ApiException failure) {
                runOnUiThread(() -> {
                    if (previousToken != null && !previousToken.isEmpty()) {
                        prefs.savePairing(previousBase, previousWeb, previousDevice,
                                previousName, previousToken);
                    } else {
                        prefs.clearPairing();
                    }
                    setBusy(false);
                    showError(describe(failure));
                });
            }
        });
    }

    private static String describe(ApiException failure) {
        if (failure.isNetworkError()) {
            return "连不上服务器：检查地址、端口与网络是否可达";
        }
        switch (failure.httpStatus) {
            case 401:
                return "设备 ID 与令牌不匹配，或者令牌已被撤销";
            case 403:
                return "设备已被停用，请先在管理台启用";
            case 404:
                return "服务器上没有这个设备，检查设备 ID";
            case 429:
                return "请求太频繁，等一分钟再试";
            default:
                return "验证失败：HTTP " + failure.httpStatus;
        }
    }

    private void showError(String message) {
        error.setText(message);
        error.setVisibility(View.VISIBLE);
    }

    private void setBusy(boolean busy) {
        submit.setEnabled(!busy);
        submit.setAlpha(busy ? 0.6f : 1f);
        baseField.setEnabled(!busy);
        deviceField.setEnabled(!busy);
        tokenField.setEnabled(!busy);
        webField.setEnabled(!busy);
    }

    private void hideKeyboard() {
        View focus = getCurrentFocus();
        if (focus != null) {
            android.view.inputmethod.InputMethodManager manager =
                    (android.view.inputmethod.InputMethodManager)
                            getSystemService(INPUT_METHOD_SERVICE);
            if (manager != null) {
                manager.hideSoftInputFromWindow(focus.getWindowToken(), 0);
            }
        }
    }

    /** 让 IDE 少报一个未使用字段（topInset/bottomInset 只用于调试查看）。 */
    @SuppressWarnings("unused")
    private int insets() {
        return topInset + bottomInset;
    }
}
