package com.ciallo.status_online.ui;

import android.app.Activity;
import android.content.Context;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;

/**
 * 一屏的骨架：氛围背景 + 固定工具条 + 可滚动内容 + 系统栏避让。
 *
 * <p>工具条不跟着内容滚：它是浮在氛围上的两个 44dp 玻璃控件（胶囊 / 圆）。
 * 内容底部预留标签栏的高度，滚动时可以穿到标签栏下面 —— 设计稿要求
 * 「内容在浮动标签栏底下滚」，而不是被一条不透明底栏截断。</p>
 */
public abstract class BaseScreen {

    protected final Activity activity;
    protected final Context context;
    protected final Palette palette;
    protected final FrameLayout root;
    protected final ScrollView scroll;
    protected final LinearLayout body;
    protected final FrameLayout toolbarWrap;
    protected final LinearLayout toolbarRow;

    private final int marginDp;
    private final int bodyTopDp;
    private int topInset;
    private int bottomInset;

    private int pillIcon;
    private String pillText;
    private Runnable pillAction;
    private int circleIcon;
    private Runnable circleAction;
    private android.widget.TextView pillLabelView;

    protected BaseScreen(Activity activity, int atmosphereMode, int marginDp, int bodyTopDp) {
        this.activity = activity;
        this.context = activity;
        this.palette = Palette.of(activity);
        this.marginDp = marginDp;
        this.bodyTopDp = bodyTopDp;

        root = new FrameLayout(activity);
        root.setLayoutParams(new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        root.setClipChildren(false);

        root.addView(new AtmosphereView(activity, palette, atmosphereMode),
                new FrameLayout.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        scroll = new ScrollView(activity);
        scroll.setFillViewport(true);
        scroll.setClipChildren(false);
        scroll.setClipToPadding(false);
        scroll.setVerticalScrollBarEnabled(false);
        scroll.setOverScrollMode(View.OVER_SCROLL_NEVER);
        root.addView(scroll, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        body = Ui.column(activity);
        body.setClipChildren(false);
        scroll.addView(body, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        toolbarWrap = new FrameLayout(activity);
        toolbarRow = Ui.row(activity);
        FrameLayout.LayoutParams rowParams = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(activity, 44));
        rowParams.leftMargin = Ui.dp(activity, marginDp);
        rowParams.rightMargin = Ui.dp(activity, marginDp);
        rowParams.topMargin = Ui.dp(activity, 8);
        toolbarWrap.addView(toolbarRow, rowParams);
        root.addView(toolbarWrap, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
    }

    public View view() {
        return root;
    }

    /** 由 Activity 在窗口 inset 变化时调用：状态栏 / 手势条各自的像素高度。 */
    public void setInsets(int topPx, int bottomPx) {
        this.topInset = topPx;
        this.bottomInset = bottomPx;
        toolbarWrap.setPadding(0, topPx, 0, 0);
        applyBodyPadding();
    }

    protected int topInset() {
        return topInset;
    }

    protected int bottomInset() {
        return bottomInset;
    }

    private void applyBodyPadding() {
        body.setPadding(
                Ui.dp(context, marginDp),
                topInset + Ui.dp(context, 44 + 8 + bodyTopDp),
                Ui.dp(context, marginDp),
                bottomInset + Ui.dp(context, 62 + 20 + 44));
    }

    protected void setPill(int iconRes, String label, Runnable action) {
        this.pillIcon = iconRes;
        this.pillText = label;
        this.pillAction = action;
        rebuildToolbar();
    }

    protected void setCircle(int iconRes, Runnable action) {
        this.circleIcon = iconRes;
        this.circleAction = action;
        rebuildToolbar();
    }

    private void rebuildToolbar() {
        toolbarRow.removeAllViews();
        pillLabelView = null;
        if (pillText != null) {
            LinearLayout pill = Ui.glassPill(context, palette, pillIcon, pillText, pillAction);
            if (pill.getChildCount() > 0
                    && pill.getChildAt(pill.getChildCount() - 1) instanceof android.widget.TextView) {
                pillLabelView = (android.widget.TextView) pill.getChildAt(pill.getChildCount() - 1);
            }
            toolbarRow.addView(pill);
            View spacer = new View(context);
            toolbarRow.addView(spacer, new LinearLayout.LayoutParams(0, 1, 1f));
        } else {
            View spacer = new View(context);
            toolbarRow.addView(spacer, new LinearLayout.LayoutParams(0, 1, 1f));
        }
        if (circleIcon != 0) {
            toolbarRow.addView(Ui.glassCircle(context, palette, circleIcon, circleAction));
        }
    }

    /** 只替换胶囊上的文字（比如拿到公开页昵称后），不重建工具条。 */
    protected void setPillText(String text) {
        if (pillLabelView != null && text != null && !text.isEmpty()) {
            pillLabelView.setText(text);
        }
    }

    // ---------------------------------------------------------------- 内容操作

    protected void clearBody() {
        body.removeAllViews();
    }

    protected void addBody(View view, float topGapDp) {
        body.addView(view, withTopGap(view, topGapDp,
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
    }

    protected void addBodyWrap(View view, float topGapDp) {
        body.addView(view, withTopGap(view, topGapDp,
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));
    }

    /** 保留组件自带的左右外边距（比如分组标签的 18dp 内缩），只追加顶间距。 */
    private LinearLayout.LayoutParams withTopGap(View view, float topGapDp, int width, int height) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(width, height);
        ViewGroup.LayoutParams existing = view.getLayoutParams();
        if (existing instanceof ViewGroup.MarginLayoutParams) {
            ViewGroup.MarginLayoutParams margins = (ViewGroup.MarginLayoutParams) existing;
            params.leftMargin = margins.leftMargin;
            params.rightMargin = margins.rightMargin;
            params.bottomMargin = margins.bottomMargin;
        }
        params.topMargin = Ui.dp(context, topGapDp);
        return params;
    }

    /** 首屏可见、或用户切回来时调用。 */
    public void onShow() {
    }

    /** 数据变化后的重绘；实现必须可重复调用。 */
    public void refresh() {
    }
}
