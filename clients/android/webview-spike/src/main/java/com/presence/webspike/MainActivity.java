package com.presence.webspike;

import android.app.Activity;
import android.content.pm.PackageInfo;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.ConsoleMessage;
import android.webkit.CookieManager;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.webkit.ProxyConfig;
import androidx.webkit.ProxyController;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import java.net.InetSocketAddress;
import java.net.Proxy;
import java.net.ProxySelector;
import java.net.SocketAddress;
import java.net.URI;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.Executor;
import java.util.concurrent.Executors;

/**
 * webspike 的唯一界面：
 *
 *   [URL 输入框] [LOAD] [CTL] [SELFTEST]
 *   模式单选：tsnet+反向代理(推荐) / tsnet+shouldIntercept / 直连反向代理(fixture) / 原生
 *   WebView
 *   状态行：tsnet 状态 + 代理端口 + 反向代理映射 + 拦截计数
 *   日志区：所有证据（同时也进 logcat，TAG=WEBSPIKE）
 *
 * 启动后会自动跑一段脚本（见 {@link #scriptedFlow()}），把四个验证问题依次做完。
 */
public final class MainActivity extends Activity {
    private static final int MODE_REVERSE_TSNET = 1;
    private static final int MODE_INTERCEPT_TSNET = 2;
    private static final int MODE_REVERSE_DIRECT = 3;
    private static final int MODE_PLAIN = 4;
    private static final int MODE_INTERCEPT_FIXTURE = 5;
    private static final int MODE_PROXYCTL = 6;

    private final Handler ui = new Handler(Looper.getMainLooper());

    private EditText etUrl;
    private WebView webView;
    private TextView tvStatus;
    private TextView tvLog;
    private RadioGroup rgMode;

    private FixtureServer fixture;
    private LocalReverseProxy rev;
    private InterceptBridge bridge;
    private volatile boolean flowDone;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        // targetSdk 37 默认 edge-to-edge：不处理 insets 时 URL 行会被状态栏/标题栏盖住。
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(true);
        }
        WebView.setWebContentsDebuggingEnabled(true);
        buildUi();

        LogBus.addSink(new LogBus.Sink() {
            @Override
            public void onLine(final String line) {
                ui.post(new Runnable() {
                    @Override
                    public void run() {
                        appendLog(line);
                    }
                });
            }
        });

        LogBus.log("APP", "webspike start pkg=" + getPackageName()
                + " sdk=" + Build.VERSION.SDK_INT + " abi=" + Build.SUPPORTED_ABIS[0]
                + " webview=" + webViewPackage());

        try {
            fixture = FixtureServer.start();
        } catch (Throwable t) {
            LogBus.log("APP", "fixture start failed: " + t);
        }

        TsNetEngine.startAsync(this);
        startStatusTicker();

        final String preset = getIntent() == null ? null : getIntent().getStringExtra("mode");
        if (preset != null) {
            LogBus.log("APP", "preset mode from intent: " + preset);
            ui.postDelayed(new Runnable() {
                @Override
                public void run() {
                    applyPreset(preset);
                }
            }, 2600);
            return;
        }

        Thread flow = new Thread(new Runnable() {
            @Override
            public void run() {
                scriptedFlow();
            }
        }, "flow");
        flow.setDaemon(true);
        flow.start();
    }

    @Override
    protected void onNewIntent(android.content.Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        String preset = intent == null ? null : intent.getStringExtra("mode");
        if (preset != null) {
            LogBus.log("APP", "onNewIntent preset=" + preset);
            applyPreset(preset);
        }
    }

    /** 用 am start --es mode <x> 直接进某个场景，方便逐条取证。 */
    private void applyPreset(String m) {
        if ("intercept-tsnet".equals(m)) {
            rgMode.check(MODE_INTERCEPT_TSNET);
            etUrl.setText("http://presence-server/");
        } else if ("proxyctl".equals(m)) {
            rgMode.check(MODE_PROXYCTL);
            etUrl.setText("http://presence-server/");
        } else if ("intercept-fixture".equals(m)) {
            rgMode.check(MODE_INTERCEPT_FIXTURE);
            etUrl.setText("http://127.0.0.1:" + (fixture == null ? 0 : fixture.port()) + "/");
        } else if ("reverse-fixture".equals(m)) {
            rgMode.check(MODE_REVERSE_DIRECT);
            etUrl.setText("http://127.0.0.1:" + (fixture == null ? 0 : fixture.port()) + "/");
        } else if ("plain".equals(m)) {
            rgMode.check(MODE_PLAIN);
            etUrl.setText("http://presence-server/");
        } else {
            rgMode.check(MODE_REVERSE_TSNET);
            etUrl.setText("http://presence-server/");
        }
        load();
        if (m.startsWith("intercept")) {
            ui.postDelayed(new Runnable() {
                @Override
                public void run() {
                    postViaJs();
                }
            }, 5000);
        }
    }

    /**
     * 在 intercept 模式下用页面自己的 fetch 发一个带 body 的 POST + gzip + 302，
     * 把 shouldInterceptRequest 的能力边界实测出来（结果走 console.log -> JS 日志）。
     */
    private void postViaJs() {
        String js = "(function(){"
                + "function rep(o){console.log('PROBE '+JSON.stringify(o))}"
                + "var out={};"
                + "fetch('/post',{method:'POST',headers:{'Content-Type':'text/plain','X-Probe':'intercept-fetch'},"
                + "body:'BODYDATA-'+('q'.repeat(300))})"
                + ".then(function(r){return r.text().then(function(t){out.postStatus=r.status;out.postBody=t})})"
                + ".then(function(){return fetch('/gzip')})"
                + ".then(function(r){return r.json().then(function(j){out.gzip='ok payloadLen='+j.payload.length})})"
                + ".then(function(){return fetch('/redirect')})"
                + ".then(function(r){return r.text().then(function(t){out.redirect=r.status+' url='+r.url})})"
                + ".then(function(){rep(out)})"
                + ".catch(function(e){console.log('PROBE ERR '+e)})"
                + "})()";
        LogBus.log("JS", "evaluate intercept probe");
        try {
            webView.evaluateJavascript(js, null);
        } catch (Throwable t) {
            LogBus.log("JS", "eval failed " + t);
        }
    }

    // ------------------------------------------------------------------
    // UI
    // ------------------------------------------------------------------

    private void buildUi() {
        int pad = dp(6);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        final int basePad = pad;
        root.setPadding(pad, pad, pad, pad);
        root.setBackgroundColor(Color.WHITE);
        // targetSdk 37 强制 edge-to-edge，setDecorFitsSystemWindows 已不生效：
        // 手动把 systemBars/cutout 的 inset 加到 padding 上，否则 URL 行会被状态栏/标题栏盖住。
        root.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
            @Override
            public android.view.WindowInsets onApplyWindowInsets(View v, android.view.WindowInsets wi) {
                android.graphics.Insets b = wi.getInsets(
                        android.view.WindowInsets.Type.systemBars()
                                | android.view.WindowInsets.Type.displayCutout());
                v.setPadding(basePad, basePad + b.top, basePad, basePad + b.bottom);
                return wi;
            }
        });

        LinearLayout urlRow = new LinearLayout(this);
        urlRow.setOrientation(LinearLayout.HORIZONTAL);
        urlRow.setGravity(Gravity.CENTER_VERTICAL);

        etUrl = new EditText(this);
        etUrl.setSingleLine(true);
        etUrl.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        etUrl.setText("http://presence-server/");
        LinearLayout.LayoutParams elp = new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        urlRow.addView(etUrl, elp);

        urlRow.addView(button("LOAD", new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                load();
            }
        }));
        urlRow.addView(button("CTL", new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                probeProxyController();
            }
        }));
        urlRow.addView(button("TEST", new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                int fp = fixture == null ? 0 : fixture.port();
                SelfTest.run(fp, TsNetEngine.proxyPort());
            }
        }));
        root.addView(urlRow);

        rgMode = new RadioGroup(this);
        rgMode.setOrientation(RadioGroup.VERTICAL);
        rgMode.addView(radio("A: ProxyController + tsnet (推荐)", MODE_PROXYCTL, true));
        rgMode.addView(radio("B: tsnet + 本地反向代理 (兜底)", MODE_REVERSE_TSNET, false));
        rgMode.addView(radio("C: tsnet + shouldInterceptRequest", MODE_INTERCEPT_TSNET, false));
        rgMode.addView(radio("shouldIntercept -> fixture (对照)", MODE_INTERCEPT_FIXTURE, false));
        rgMode.addView(radio("直连反向代理 -> fixture (对照)", MODE_REVERSE_DIRECT, false));
        rgMode.addView(radio("原生 WebView (不拦截)", MODE_PLAIN, false));
        root.addView(rgMode);

        webView = new WebView(this);
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setLoadsImagesAutomatically(true);
        ws.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        ws.setUserAgentString(ws.getUserAgentString() + " webspike/1.0");
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(webView, true);
        webView.setWebViewClient(new LoggingClient());
        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onConsoleMessage(ConsoleMessage m) {
                LogBus.log("JS", m.message() + " @" + m.sourceId() + ":" + m.lineNumber());
                return true;
            }
        });
        LinearLayout.LayoutParams wlp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f);
        root.addView(webView, wlp);

        tvStatus = new TextView(this);
        tvStatus.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        tvStatus.setTypeface(android.graphics.Typeface.MONOSPACE);
        tvStatus.setTextColor(Color.WHITE);
        tvStatus.setBackgroundColor(Color.rgb(0x20, 0x30, 0x40));
        tvStatus.setPadding(dp(4), dp(3), dp(4), dp(3));
        tvStatus.setText("tsnet=booting…");
        root.addView(tvStatus);

        tvLog = new TextView(this);
        tvLog.setTextSize(TypedValue.COMPLEX_UNIT_SP, 9);
        tvLog.setTypeface(android.graphics.Typeface.MONOSPACE);
        tvLog.setTextColor(Color.rgb(0x10, 0x10, 0x10));
        tvLog.setBackgroundColor(Color.rgb(0xF2, 0xF2, 0xF2));
        tvLog.setPadding(dp(4), dp(3), dp(4), dp(3));
        tvLog.setTextIsSelectable(true);
        ScrollView sv = new ScrollView(this);
        sv.addView(tvLog);
        LinearLayout.LayoutParams llp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 0.55f);
        root.addView(sv, llp);

        setContentView(root);
    }

    private Button button(String label, View.OnClickListener l) {
        Button b = new Button(this);
        b.setText(label);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        b.setPadding(dp(6), 0, dp(6), 0);
        b.setMinimumWidth(0);
        b.setMinimumHeight(0);
        b.setOnClickListener(l);
        return b;
    }

    private RadioButton radio(String label, int mode, boolean checked) {
        RadioButton rb = new RadioButton(this);
        rb.setId(mode);
        rb.setText(label);
        rb.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        rb.setChecked(checked);
        rb.setPadding(0, 0, 0, 0);
        return rb;
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private void appendLog(String line) {
        CharSequence cur = tvLog.getText();
        String next = cur + line + "\n";
        if (next.length() > 60000) next = next.substring(next.length() - 60000);
        tvLog.setText(next);
        View parent = (View) tvLog.getParent();
        if (parent instanceof ScrollView) {
            ((ScrollView) parent).post(new Runnable() {
                @Override
                public void run() {
                    ((ScrollView) tvLog.getParent()).fullScroll(View.FOCUS_DOWN);
                }
            });
        }
    }

    // ------------------------------------------------------------------
    // 状态行
    // ------------------------------------------------------------------

    private void startStatusTicker() {
        ui.postDelayed(new Runnable() {
            @Override
            public void run() {
                StringBuilder sb = new StringBuilder(TsNetEngine.summary());
                if (rev != null) {
                    sb.append("\nrevProxy=http://127.0.0.1:").append(rev.port())
                            .append("/ -> ").append(rev.defaultHostPort())
                            .append("  upstream=").append(rev.upstream().label());
                } else {
                    sb.append("\nrevProxy=(none)");
                }
                if (fixture != null) sb.append("  fixture=:").append(fixture.port());
                if (bridge != null) sb.append("  interceptServed=").append(bridge.servedCount());
                tvStatus.setText(sb.toString());
                ui.postDelayed(this, 1000);
            }
        }, 300);
    }

    // ------------------------------------------------------------------
    // 加载
    // ------------------------------------------------------------------

    private void load() {
        int mode = rgMode.getCheckedRadioButtonId();
        String url = etUrl.getText().toString().trim();
        if (url.isEmpty()) url = "http://presence-server/";
        String authority = authorityOf(url);
        String path = pathOf(url);
        LogBus.log("APP", "load mode=" + mode + " url=" + url + " authority=" + authority + " path=" + path);

        if (rev != null) {
            rev.close();
            rev = null;
        }
        bridge = null;

        if (mode == MODE_PROXYCTL) {
            // A：ProxyController 全局兜住 —— WebView 直接访问原始 URL，域名交给 Go 侧解析。
            // 必须等 override 的回调再 loadUrl（javadoc：网络连接不保证立刻使用新设置）。
            final String target = url;
            webView.setWebViewClient(new LoggingClient());
            probeProxyController(new Runnable() {
                @Override
                public void run() {
                    LogBus.log("PROXYCTL", "loading after override applied: " + target);
                    webView.loadUrl(target);
                }
            });
        } else if (mode == MODE_REVERSE_TSNET) {
            int port = TsNetEngine.proxyPort();
            if (port <= 0) {
                LogBus.log("APP", "tsnet proxy not ready; will retry in 2s");
                ui.postDelayed(new Runnable() {
                    @Override
                    public void run() {
                        load();
                    }
                }, 2000);
                return;
            }
            try {
                rev = LocalReverseProxy.start(LocalReverseProxy.tsnet(port));
                rev.setDefaultHostPort(authority);
                webView.setWebViewClient(new LoggingClient());
                webView.loadUrl("http://127.0.0.1:" + rev.port() + path);
            } catch (Throwable t) {
                LogBus.log("APP", "reverse proxy start failed: " + t);
            }
        } else if (mode == MODE_INTERCEPT_TSNET) {
            bridge = new InterceptBridge(TsNetEngine.proxyPort(), false);
            webView.setWebViewClient(bridge);
            webView.loadUrl(url);
        } else if (mode == MODE_INTERCEPT_FIXTURE) {
            bridge = new InterceptBridge(TsNetEngine.proxyPort(), true);
            webView.setWebViewClient(bridge);
            webView.loadUrl(url);
        } else if (mode == MODE_REVERSE_DIRECT) {
            try {
                rev = LocalReverseProxy.start(LocalReverseProxy.direct());
                rev.setDefaultHostPort(authority);
                webView.setWebViewClient(new LoggingClient());
                webView.loadUrl("http://127.0.0.1:" + rev.port() + path);
            } catch (Throwable t) {
                LogBus.log("APP", "reverse proxy start failed: " + t);
            }
        } else {
            webView.setWebViewClient(new LoggingClient());
            webView.loadUrl(url);
        }
    }

    private static String authorityOf(String url) {
        try {
            URI u = URI.create(url);
            String a = u.getAuthority();
            if (a != null && !a.isEmpty()) return a;
            return u.getHost() == null ? "" : u.getHost();
        } catch (Throwable t) {
            return "";
        }
    }

    private static String pathOf(String url) {
        try {
            URI u = URI.create(url);
            String p = u.getRawPath();
            String q = u.getRawQuery();
            String out = (p == null || p.isEmpty()) ? "/" : p;
            if (q != null && !q.isEmpty()) out += "?" + q;
            return out;
        } catch (Throwable t) {
            return "/";
        }
    }

    // ------------------------------------------------------------------
    // 自动取证脚本
    // ------------------------------------------------------------------

    private void scriptedFlow() {
        sleep(2000);
        LogBus.log("APP", "[1/6] java.net.Proxy / ProxySelector 指向死端口，再让 WebView 直连 fixture");
        ui.post(new Runnable() {
            @Override
            public void run() {
                installJvmProxy();
                webView.setWebViewClient(new LoggingClient());
                int fp = fixture == null ? 0 : fixture.port();
                if (fp > 0) webView.loadUrl("http://127.0.0.1:" + fp + "/");
            }
        });
        sleep(6000);

        LogBus.log("APP", "[2/6] ProxyController.setProxyOverride(tsnet) —— 普通 App 能否用");
        ui.post(new Runnable() {
            @Override
            public void run() {
                probeProxyController();
            }
        });
        sleep(4000);

        LogBus.log("APP", "[3/6] 依旧让 WebView 直接访问 MagicDNS 域名，看代理是否生效");
        ui.post(new Runnable() {
            @Override
            public void run() {
                webView.setWebViewClient(new LoggingClient());
                webView.loadUrl("http://presence-server/");
            }
        });
        sleep(7000);

        LogBus.log("APP", "[4/6] 清掉 ProxyController override");
        ui.post(new Runnable() {
            @Override
            public void run() {
                clearProxyController();
                rgMode.check(MODE_REVERSE_TSNET);
                etUrl.setText("http://presence-server/");
                load();
            }
        });
        sleep(7000);

        LogBus.log("APP", "[5/6] selftest: 反向代理两条出站路径");
        SelfTest.run(fixture == null ? 0 : fixture.port(), TsNetEngine.proxyPort());
        sleep(9000);

        LogBus.log("APP", "[6/6] fixture 页面走反向代理（对照链路），可手动点按钮验证 POST/XHR");
        ui.post(new Runnable() {
            @Override
            public void run() {
                int fp = fixture == null ? 0 : fixture.port();
                if (fp > 0) {
                    rgMode.check(MODE_REVERSE_DIRECT);
                    etUrl.setText("http://127.0.0.1:" + fp + "/");
                    load();
                }
            }
        });
        flowDone = true;
        LogBus.log("APP", "scripted flow done; UI 可手动操作");
    }

    private static void sleep(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException ignored) {
        }
    }

    /** 问题 1b：JVM 级代理设置（java.net.Proxy / 系统属性 / ProxySelector）对 WebView 无效。 */
    private void installJvmProxy() {
        System.setProperty("http.proxyHost", "127.0.0.1");
        System.setProperty("http.proxyPort", "9");
        System.setProperty("https.proxyHost", "127.0.0.1");
        System.setProperty("https.proxyPort", "9");
        ProxySelector.setDefault(new ProxySelector() {
            @Override
            public List<Proxy> select(URI uri) {
                return Collections.singletonList(new Proxy(Proxy.Type.HTTP,
                        new InetSocketAddress("127.0.0.1", 9)));
            }

            @Override
            public void connectFailed(URI uri, SocketAddress sa, java.io.IOException ioe) {
            }
        });
        LogBus.log("JVM", "java proxy -> 127.0.0.1:9 (discard). "
                + "如果 WebView 真的受影响，这一页会加载失败");
        // 对照：同一个 JVM 设置下，process 自己的 HttpURLConnection 确实会走代理
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    java.net.HttpURLConnection c = (java.net.HttpURLConnection)
                            new java.net.URL("http://example.com/").openConnection();
                    c.setConnectTimeout(4000);
                    c.setReadTimeout(4000);
                    int code = c.getResponseCode();
                    LogBus.log("JVM", "sanity: HttpURLConnection via JVM proxy -> " + code);
                } catch (Throwable t) {
                    LogBus.log("JVM", "sanity: HttpURLConnection via JVM proxy -> " + t.getClass().getSimpleName()
                            + " (预期：连不上 127.0.0.1:9，说明 JVM 设置对 Java 代码生效)");
                }
            }
        }, "jvm-proxy-sanity").start();
    }

    private void probeProxyController() {
        probeProxyController(null);
    }

    private void probeProxyController(final Runnable afterApplied) {
        LogBus.log("PROXYCTL", "PROXY_OVERRIDE supported="
                + WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE));
        final int port = TsNetEngine.proxyPort();
        if (port <= 0) {
            LogBus.log("PROXYCTL", "tsnet proxy port not ready, skip");
            if (afterApplied != null) ui.post(afterApplied);
            return;
        }
        try {
            ProxyConfig cfg = new ProxyConfig.Builder()
                    .addProxyRule("127.0.0.1:" + port, ProxyConfig.MATCH_ALL_SCHEMES)
                    .addDirect()
                    .build();
            Executor exec = Executors.newSingleThreadExecutor();
            ProxyController.getInstance().setProxyOverride(cfg, exec, new Runnable() {
                @Override
                public void run() {
                    LogBus.log("PROXYCTL", "callback OK: override applied (port=" + port + ")");
                    if (afterApplied != null) ui.post(afterApplied);
                }
            });
            LogBus.log("PROXYCTL", "setProxyOverride() returned WITHOUT throwing, rule=127.0.0.1:" + port);
        } catch (Throwable t) {
            LogBus.log("PROXYCTL", "setProxyOverride THREW " + t.getClass().getName() + ": " + t.getMessage());
            if (afterApplied != null) ui.post(afterApplied);
        }
    }

    private void clearProxyController() {
        try {
            ProxyController.getInstance().clearProxyOverride(Executors.newSingleThreadExecutor(),
                    new Runnable() {
                        @Override
                        public void run() {
                            LogBus.log("PROXYCTL", "clearProxyOverride callback OK");
                        }
                    });
        } catch (Throwable t) {
            LogBus.log("PROXYCTL", "clearProxyOverride threw " + t);
        }
    }

    private String webViewPackage() {
        try {
            PackageInfo p = WebViewCompat.getCurrentWebViewPackage(this);
            return p == null ? "?" : (p.packageName + " " + p.versionName);
        } catch (Throwable t) {
            return "? (" + t + ")";
        }
    }

    /** 所有模式共用的日志型 WebViewClient：把导航结果、错误码都写进证据链。 */
    private final class LoggingClient extends WebViewClient {
        @Override
        public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) {
            LogBus.log("WV", "page start " + url);
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            LogBus.log("WV", "page finish " + url);
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
            LogBus.log("WV", "ERROR " + err.getErrorCode() + " " + err.getDescription()
                    + " " + (req == null ? "" : req.getUrl()));
        }

        @Override
        public void onReceivedHttpError(WebView view, WebResourceRequest req,
                                        android.webkit.WebResourceResponse resp) {
            LogBus.log("WV", "HTTP " + resp.getStatusCode() + " " + req.getUrl()
                    + " reason=" + resp.getReasonPhrase());
        }
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
            return;
        }
        super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        if (rev != null) rev.close();
        if (fixture != null) fixture.close();
        super.onDestroy();
    }
}
