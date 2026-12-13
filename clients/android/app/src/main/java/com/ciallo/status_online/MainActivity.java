package com.ciallo.status_online;

import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.widget.FrameLayout;

import androidx.appcompat.app.AppCompatActivity;

import com.ciallo.status_online.data.Prefs;
import com.ciallo.status_online.model.Presence;
import com.ciallo.status_online.net.ApiException;
import com.ciallo.status_online.screens.DeviceScreen;
import com.ciallo.status_online.screens.Host;
import com.ciallo.status_online.screens.OverviewScreen;
import com.ciallo.status_online.screens.SettingsScreen;
import com.ciallo.status_online.sync.Reporter;
import com.ciallo.status_online.ui.BaseScreen;
import com.ciallo.status_online.ui.GlassTabBar;
import com.ciallo.status_online.ui.PairActivity;
import com.ciallo.status_online.ui.Palette;
import com.ciallo.status_online.ui.Ui;

/**
 * 单 Activity 外壳：三屏 + 浮动胶囊标签栏。
 *
 * <p>外壳只做四件事：装配屏幕、处理系统栏 inset、在概览页可见时轮询公开状态、
 * 把用户操作转给 {@link Reporter}。具体界面都在 {@code screens/} 下。</p>
 */
public class MainActivity extends AppCompatActivity implements Host {

    private static final int REQUEST_PAIR = 1001;
    private static final long POLL_MS = 15_000L;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final BaseScreen[] screens = new BaseScreen[3];

    private PresenceApp app;
    private Prefs prefs;
    private Palette palette;
    private FrameLayout root;
    private GlassTabBar tabBar;
    private int topInset;
    private int bottomInset;
    private boolean resumed;
    private boolean pairingLaunched;
    private long lastReporterRefreshAt;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        app = PresenceApp.get(this);
        prefs = app.prefs();
        palette = Palette.of(this);

        root = new FrameLayout(this);
        setContentView(root);
        edgeToEdge();

        screens[0] = new OverviewScreen(this, this);
        screens[1] = new DeviceScreen(this, this);
        screens[2] = new SettingsScreen(this, this);
        for (BaseScreen screen : screens) {
            root.addView(screen.view());
        }

        tabBar = new GlassTabBar(this, palette,
                new String[] {"概览", "本机", "设置"},
                new int[] {R.drawable.ic_screen, R.drawable.ic_phone, R.drawable.ic_sliders});
        tabBar.setListener(this::showTab);
        root.addView(tabBar, GlassTabBar.barParams(this, 0));

        root.setOnApplyWindowInsetsListener((view, insets) -> {
            int top = insets.getInsets(WindowInsets.Type.statusBars()).top;
            int bottom = insets.getInsets(WindowInsets.Type.navigationBars()).bottom;
            if (top != topInset || bottom != bottomInset) {
                topInset = top;
                bottomInset = bottom;
                for (BaseScreen screen : screens) {
                    screen.setInsets(top, bottom);
                }
                ViewGroup.MarginLayoutParams params =
                        (ViewGroup.MarginLayoutParams) tabBar.getLayoutParams();
                params.bottomMargin = bottom + Ui.dp(this, 20);
                tabBar.setLayoutParams(params);
            }
            return insets;
        });
        root.requestApplyInsets();

        showTab(0);

        if (!prefs.paired()) {
            pairingLaunched = true;
            openPairing();
        }
    }

    // ---------------------------------------------------------------- 外壳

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

    private void showTab(int index) {
        for (int i = 0; i < screens.length; i++) {
            screens[i].view().setVisibility(i == index ? View.VISIBLE : View.GONE);
        }
        tabBar.select(index, false);
        screens[index].onShow();
        if (index == 0) {
            startPolling();
        } else {
            stopPolling();
        }
    }

    private OverviewScreen overview() {
        return (OverviewScreen) screens[0];
    }

    // ---------------------------------------------------------------- 生命周期

    @Override
    protected void onStart() {
        super.onStart();
        app.reporter().addListener(reporterListener);
        app.reporter().requestSync("launch");
    }

    @Override
    protected void onResume() {
        super.onResume();
        resumed = true;
        if (tabBar != null && tabBar.getSelected() == 0) {
            startPolling();
        }
        if (tabBar != null) {
            screens[tabBar.getSelected()].onShow();
        }
        if (prefs.needsRepair() && !pairingLaunched) {
            pairingLaunched = true;
            openPairing();
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        resumed = false;
        stopPolling();
    }

    @Override
    protected void onStop() {
        super.onStop();
        app.reporter().removeListener(reporterListener);
    }

    // ---------------------------------------------------------------- 公开状态轮询

    private void startPolling() {
        handler.removeCallbacks(pollTask);
        handler.post(pollTask);
    }

    private void stopPolling() {
        handler.removeCallbacks(pollTask);
    }

    private final Runnable pollTask = new Runnable() {
        @Override
        public void run() {
            if (!resumed || tabBar == null || tabBar.getSelected() != 0) {
                return;
            }
            final PresenceApp application = PresenceApp.get(MainActivity.this);
            application.background().execute(() -> {
                try {
                    Presence presence = application.publicApi().fetch();
                    if (presence != null) {
                        runOnUiThread(() -> overview().showPresence(presence));
                    }
                } catch (ApiException failure) {
                    final String message = failure.isNetworkError()
                            ? "连不上服务器，检查网络与地址"
                            : "读取失败：HTTP " + failure.httpStatus;
                    runOnUiThread(() -> overview().showError(message));
                }
            });
            handler.postDelayed(this, POLL_MS);
        }
    };

    // ---------------------------------------------------------------- 上报事件 → 刷新界面

    private final Reporter.Listener reporterListener = () -> {
        long now = SystemClock.elapsedRealtime();
        if (now - lastReporterRefreshAt < 700L) {
            return;
        }
        lastReporterRefreshAt = now;
        runOnUiThread(() -> {
            screens[1].refresh();
            screens[2].refresh();
            if (tabBar != null && tabBar.getSelected() == 0) {
                screens[0].refresh();
            }
        });
    };

    // ---------------------------------------------------------------- Host

    @Override
    public void openPublicPage() {
        String url = prefs.publicUrl();
        if (url.isEmpty()) {
            openPairing();
            return;
        }
        try {
            Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            startActivity(intent);
        } catch (Exception error) {
            android.widget.Toast.makeText(this, "没有可以打开网页的应用",
                    android.widget.Toast.LENGTH_SHORT).show();
        }
    }

    @Override
    public void openPairing() {
        Intent intent = new Intent(this, PairActivity.class);
        startActivityForResult(intent, REQUEST_PAIR);
    }


    @Override
    public void refreshPublic() {
        // 立即拉一次，不受"只在概览页才轮询"的限制；并且给用户可见的反馈。
        overview().markRefreshing();
        final PresenceApp application = PresenceApp.get(this);
        application.background().execute(() -> {
            try {
                Presence presence = application.publicApi().fetch();
                runOnUiThread(() -> {
                    if (presence != null) {
                        overview().showPresence(presence);
                    }
                });
            } catch (ApiException failure) {
                final String message = failure.isNetworkError()
                        ? "连不上服务器，检查网络与地址"
                        : "读取失败：HTTP " + failure.httpStatus;
                runOnUiThread(() -> overview().showError(message));
            }
        });
        screens[1].refresh();
        screens[2].refresh();
        startPolling();
    }

    @Override
    public void syncNow() {
        app.reporter().requestSync("manual");
    }

    @Override
    public void togglePause() {
        if (prefs.paused()) {
            app.reporter().resume();
        } else {
            app.reporter().pause();
        }
        screens[0].refresh();
        screens[1].refresh();
        screens[2].refresh();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        // 选背景图的结果交给设置页处理（它持有 Prefs 与重建逻辑）。
        ((SettingsScreen) screens[2]).onPickResult(requestCode, resultCode, data);
        if (requestCode == REQUEST_PAIR) {
            pairingLaunched = false;
            for (BaseScreen screen : screens) {
                screen.refresh();
            }
            if (resultCode == RESULT_OK && tabBar != null && tabBar.getSelected() == 0) {
                startPolling();
            }
        }
    }

    @SuppressWarnings("unused")
    private int insets() {
        return topInset + bottomInset;
    }
}


