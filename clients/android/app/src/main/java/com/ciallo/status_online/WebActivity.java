package com.ciallo.status_online;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.appcompat.app.AppCompatActivity;

import com.ciallo.status_online.net.WebViewGateway;
import com.ciallo.status_online.ui.GlassDrawable;
import com.ciallo.status_online.ui.Palette;
import com.ciallo.status_online.ui.Ui;

/**
 * 内嵌浏览器：出口默认走应用内嵌的 tsnet（不占系统 VPN）。
 *
 * <p>页面用于访问 tailnet 群组里的服务，所以默认地址留空、由用户填；
 * 顶部一行地址栏 + 一行状态（代理能力 / 就绪端口 / 出错原因），下面是 WebView。</p>
 *
 * <p>生命周期上要紧的是代理清理：{@code ProxyController} 是进程级开关，
 * 离开本页必须清，否则 App 里其它 WebView 也会被塞进隧道。</p>
 */
public class WebActivity extends AppCompatActivity {

    private Palette palette;
    private WebView webView;
    private TextView status;
    private EditText address;
    private LinearLayout progress;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        palette = Palette.of(this);

        LinearLayout root = Ui.column(this);
        root.setBackgroundColor(palette.canvas);
        root.setPadding(Ui.dp(this, 16), Ui.dp(this, 44), Ui.dp(this, 16), 0);

        LinearLayout bar = Ui.row(this);
        TextView close = Ui.text(this, "关闭", 16f, palette.tint, Ui.MEDIUM);
        close.setPadding(Ui.dp(this, 4), Ui.dp(this, 12), Ui.dp(this, 12), Ui.dp(this, 12));
        close.setOnClickListener(v -> finish());
        bar.addView(close);
        address = new EditText(this);
        address.setSingleLine(true);
        address.setTextSize(16f);
        address.setTextColor(palette.ink);
        address.setHintTextColor(palette.ink3);
        address.setHint("tailnet 内的地址，例如 http://host:port/");
        address.setBackground(null);
        address.setInputType(android.text.InputType.TYPE_TEXT_VARIATION_URI);
        bar.addView(address, new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        TextView go = Ui.text(this, "打开", 16f, palette.ink, Ui.MEDIUM);
        go.setPadding(Ui.dp(this, 12), Ui.dp(this, 12), Ui.dp(this, 4), Ui.dp(this, 12));
        go.setOnClickListener(v -> loadTyped());
        bar.addView(go);
        root.addView(bar);

        status = Ui.text(this, "正在准备…", 13f, palette.ink2);
        LinearLayout.LayoutParams statusParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        statusParams.topMargin = Ui.dp(this, 2);
        statusParams.bottomMargin = Ui.dp(this, 8);
        root.addView(status, statusParams);

        progress = Ui.row(this);
        progress.setGravity(Gravity.CENTER);
        root.addView(progress, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(this, 0)));

        webView = new WebView(this);
        webView.setBackgroundColor(Color.TRANSPARENT);
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setSupportZoom(true);
        settings.setTextZoom(100);
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedHttpError(WebView view, WebResourceRequest request,
                                            android.webkit.WebResourceResponse errorResponse) {
                if (request.isForMainFrame()) {
                    showError(errorResponse.getStatusCode() == 503
                            ? "503：tailnet 节点还没登录（代理在，但没拿到连接）"
                            : "HTTP " + errorResponse.getStatusCode());
                }
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request,
                                        WebResourceError error) {
                if (request.isForMainFrame()) {
                    showError("打不开：" + error.getDescription());
                }
            }
        });
        root.addView(webView, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT));

        setContentView(root);
        registerBackHandling();
        WebViewGateway.prepare(this, this::onGatewayReady, this::onGatewayFailed);
    }

    private void onGatewayReady() {
        runOnUiThread(() -> {
            status.setText("出口已走内嵌 tailnet · " + WebViewGateway.capability());
            status.setTextColor(palette.ink2);
            // 地址栏空着时不自动加载，等用户填。
        });
    }

    private void onGatewayFailed(String reason) {
        runOnUiThread(() -> {
            status.setText(reason);
            status.setTextColor(palette.error);
        });
    }

    private void loadTyped() {
        CharSequence text = address.getText();
        String url = text == null ? "" : text.toString().trim();
        if (url.isEmpty()) {
            showError("先填一个地址");
            return;
        }
        if (!url.startsWith("http://") && !url.startsWith("https://")) {
            url = "http://" + url;
        }
        showLoading(url);
        webView.loadUrl(url);
    }

    private void showLoading(String url) {
        status.setText("正在打开 " + url);
        status.setTextColor(palette.ink2);
    }

    private void showError(String message) {
        status.setText(message);
        status.setTextColor(palette.error);
    }

    /** 返回手势：先回退网页历史，再退出页面。用 dispatcher，因为 onBackPressed 在预测式返回下不再被调用。 */
    private void registerBackHandling() {
        getOnBackPressedDispatcher().addCallback(this,
                new androidx.activity.OnBackPressedCallback(true) {
                    @Override
                    public void handleOnBackPressed() {
                        if (webView != null && webView.canGoBack()) {
                            webView.goBack();
                        } else {
                            finish();
                        }
                    }
                });
    }

    @Override
    protected void onDestroy() {
        // 进程级开关必须清理；否则退出本页后其它 WebView 仍然被塞进隧道。
        WebViewGateway.clear(this);
        if (webView != null) {
            webView.stopLoading();
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }
}

