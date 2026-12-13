package com.ciallo.status_online.ui;

import android.app.Activity;
import android.app.Dialog;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;

import com.ciallo.status_online.R;

/**
 * 底部玻璃面板（design prompt §4 Sheets）。
 *
 * <p>顶部 28pt 圆角、36×5pt 抓握条、内容与列表行复用同一套组件；
 * 高度不超过屏幕 60%，超出可滚动。</p>
 */
public final class Sheet {

    private Sheet() {
    }

    public static Dialog show(Activity activity, Palette palette, String title, View content) {
        Dialog dialog = new Dialog(activity);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);

        LinearLayout container = new LinearLayout(activity);
        container.setOrientation(LinearLayout.VERTICAL);
        float radius = Ui.dp(activity, 28);
        container.setBackground(new GlassDrawable(palette.glassStrong, palette.rimTop,
                palette.rimBottom, new float[] {radius, radius, radius, radius, 0f, 0f, 0f, 0f}));
        int bottomPad = Ui.dp(activity, 28);
        container.setPadding(0, 0, 0, bottomPad);

        View grabber = new View(activity);
        grabber.setBackground(new GlassDrawable(palette.alpha(palette.ink3, 0.9f), 0, 0,
                Ui.dp(activity, 2.5f)));
        LinearLayout.LayoutParams grabberParams = new LinearLayout.LayoutParams(
                Ui.dp(activity, 36), Ui.dp(activity, 5));
        grabberParams.gravity = Gravity.CENTER_HORIZONTAL;
        grabberParams.topMargin = Ui.dp(activity, 10);
        container.addView(grabber, grabberParams);

        LinearLayout titleRow = Ui.row(activity);
        titleRow.setPadding(Ui.dp(activity, 20), 0, Ui.dp(activity, 20), 0);
        LinearLayout.LayoutParams titleRowParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(activity, 44));
        titleRowParams.topMargin = Ui.dp(activity, 6);
        container.addView(titleRow, titleRowParams);

        android.widget.TextView titleView = Ui.text(activity, title, 17f, palette.ink, Ui.MEDIUM);
        titleView.setGravity(Gravity.CENTER_VERTICAL);
        titleRow.addView(titleView,
                new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        android.widget.ImageView close = Ui.icon(activity, R.drawable.ic_close, 18, palette.ink2);
        LinearLayout.LayoutParams closeParams = new LinearLayout.LayoutParams(
                Ui.dp(activity, 18), Ui.dp(activity, 18));
        closeParams.setMarginStart(Ui.dp(activity, 12));
        close.setOnClickListener(v -> dialog.dismiss());
        titleRow.addView(close, closeParams);

        ScrollView scroll = new ScrollView(activity);
        scroll.setVerticalScrollBarEnabled(false);
        scroll.setOverScrollMode(View.OVER_SCROLL_NEVER);
        scroll.setClipToPadding(false);
        int maxHeight = (int) (activity.getResources().getDisplayMetrics().heightPixels * 0.62f);
        scroll.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        scroll.addView(content, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        scroll.post(() -> {
            if (scroll.getChildAt(0) != null && scroll.getChildAt(0).getHeight() > maxHeight) {
                ViewGroup.LayoutParams params = scroll.getLayoutParams();
                params.height = maxHeight;
                scroll.setLayoutParams(params);
            }
        });
        container.addView(scroll);

        dialog.setContentView(container, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        Window window = dialog.getWindow();
        if (window != null) {
            window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            window.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
            WindowManager.LayoutParams params = window.getAttributes();
            params.width = ViewGroup.LayoutParams.MATCH_PARENT;
            params.height = ViewGroup.LayoutParams.WRAP_CONTENT;
            params.gravity = Gravity.BOTTOM;
            params.dimAmount = 0.35f;
            window.setAttributes(params);
        }
        dialog.setOnShowListener(ignored -> {
            container.setTranslationY(Ui.dp(activity, 60));
            container.setAlpha(0f);
            container.animate().translationY(0f).alpha(1f).setDuration(240).start();
        });
        dialog.show();
        return dialog;
    }
}
