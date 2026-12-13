package com.presence.tsspike;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.util.Log;
import android.widget.ScrollView;
import android.widget.TextView;

import com.presence.tailnet.Tailnet;

import java.io.BufferedReader;
import java.io.File;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.InetSocketAddress;
import java.net.Proxy;
import java.net.Socket;
import java.net.URL;

/**
 * 最小可用性验证宿主。
 *
 * 目的：在**真实 app UID**（受 NETLINK_ROUTE / /proc/net 限制）下，
 * 验证 gomobile 出来的 tsnet 能否 Start()、代理能否 listen、以及
 * HttpURLConnection + Proxy.Type.HTTP 这条链路是否按预期工作。
 *
 * 所有输出都走 Log.i(TAG)，所以只要 adb logcat 就能拿到结论：
 *     adb logcat -s TSNETSPIKE
 *
 * 可选 Intent extras：
 *     authkey : tskey-auth-...   （不给就走交互式登录，状态停在 NeedsLogin）
 *     target  : presence-server  （tailnet 内的 MagicDNS 名字，给了就顺手访问一下）
 */
public class MainActivity extends Activity {
    private static final String TAG = "TSNETSPIKE";

    private TextView tv;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        tv = new TextView(this);
        tv.setTextSize(10f);
        ScrollView sv = new ScrollView(this);
        sv.addView(tv);
        setContentView(sv);
        final Intent it = getIntent();
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    runSpike(it);
                } catch (Throwable t) {
                    log("FATAL " + Log.getStackTraceString(t));
                }
            }
        }, "tsnet-spike").start();
    }

    private void log(String s) {
        Log.i(TAG, s);
        final String line = s;
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                tv.append(line + "\n");
            }
        });
    }

    private void runSpike(Intent it) throws Exception {
        String authKey = it.getStringExtra("authkey");
        if (authKey == null) authKey = "";
        String target = it.getStringExtra("target");

        log("DEVICE sdk=" + android.os.Build.VERSION.SDK_INT
                + " abi=" + android.os.Build.SUPPORTED_ABIS[0]
                + " uid=" + android.os.Process.myUid());

        // 1) 先确认动态库能加载（goruntime 会在这步初始化）。
        long t0 = System.currentTimeMillis();
        try {
            Tailnet.touch();
            log("LOAD_OK ms=" + (System.currentTimeMillis() - t0));
        } catch (Throwable t) {
            log("LOAD_FAIL " + Log.getStackTraceString(t));
            return;
        }

        // 2) 起节点。这一步在 Android 上是最可能挂的地方：
        //    netmon.New() -> net.Interfaces() -> netlinkrib: permission denied。
        File dir = new File(getFilesDir(), "tsnet");
        if (!dir.exists() && !dir.mkdirs()) {
            log("MKDIR_FAIL " + dir);
            return;
        }
        t0 = System.currentTimeMillis();
        String st;
        try {
            st = Tailnet.start(dir.getAbsolutePath(), authKey, "presence-spike-emu");
        } catch (Throwable t) {
            log("START_FAIL ms=" + (System.currentTimeMillis() - t0) + " " + Log.getStackTraceString(t));
            log("--- go logs ---\n" + safeLogs());
            return;
        }
        log("START_OK ms=" + (System.currentTimeMillis() - t0) + " status=" + st);

        int port = (int) Tailnet.proxyPort();
        log("PROXY_PORT=" + port);
        if (port == 0) {
            log("PROXY_DEAD logs=" + safeLogs());
            return;
        }

        // 3) 观察状态机 15 秒。
        for (int i = 0; i < 8; i++) {
            Thread.sleep(2000);
            log("STATUS[" + i + "]=" + Tailnet.status());
        }

        // 4) 裸 CONNECT 一次，确认代理协议层在设备上是对的。
        log("RAW_CONNECT=" + rawConnect(port, "goproxy.cn:443"));

        // 5) Java 侧真实用法：HttpURLConnection + Proxy.Type.HTTP。
        //    https 会走 CONNECT，http 会走 absolute-URI。
        log("FETCH_HTTPS=" + fetch(port, "https://goproxy.cn/"));
        log("FETCH_HTTP=" + fetch(port, "http://example.com/"));
        if (target != null && target.length() > 0) {
            log("FETCH_TARGET_HTTP=" + fetch(port, "http://" + target + "/"));
            log("FETCH_TARGET_HTTPS=" + fetch(port, "https://" + target + "/"));
        }

        log("--- go logs ---\n" + safeLogs());
        log("DONE");
    }

    private String safeLogs() {
        try {
            return Tailnet.logs();
        } catch (Throwable t) {
            return "(logs failed: " + t + ")";
        }
    }

    /** 手写 CONNECT，确认回环代理的协议层（与 Go 侧桌面测试对齐）。 */
    private String rawConnect(int port, String target) {
        Socket s = null;
        try {
            s = new Socket("127.0.0.1", port);
            s.setSoTimeout(20000);
            OutputStream os = s.getOutputStream();
            os.write(("CONNECT " + target + " HTTP/1.1\r\nHost: " + target + "\r\n\r\n").getBytes("UTF-8"));
            os.flush();
            InputStream is = s.getInputStream();
            BufferedReader br = new BufferedReader(new InputStreamReader(is, "UTF-8"));
            String line = br.readLine();
            return "resp=" + line;
        } catch (Throwable t) {
            return "ERR " + t;
        } finally {
            if (s != null) try { s.close(); } catch (Exception ignored) {}
        }
    }

    /** 完全按 App 里已有的 HttpURLConnection 写法，只是加一个 HTTP proxy。 */
    private String fetch(int port, String urlStr) {
        HttpURLConnection c = null;
        try {
            Proxy proxy = new Proxy(Proxy.Type.HTTP, new InetSocketAddress("127.0.0.1", port));
            URL u = new URL(urlStr);
            c = (HttpURLConnection) u.openConnection(proxy);
            c.setConnectTimeout(15000);
            c.setReadTimeout(20000);
            c.setRequestMethod("GET");
            int code = c.getResponseCode();
            int n = 0;
            InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
            if (in != null) {
                byte[] buf = new byte[4096];
                int r;
                while ((r = in.read(buf)) > 0 && n < 65536) n += r;
                in.close();
            }
            return "code=" + code + " bytes=" + n;
        } catch (Throwable t) {
            return "ERR " + t;
        } finally {
            if (c != null) c.disconnect();
        }
    }
}
