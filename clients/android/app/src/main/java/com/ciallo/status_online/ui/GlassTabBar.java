package com.ciallo.status_online.ui;

import android.content.Context;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.animation.DecelerateInterpolator;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * 浮动胶囊标签栏（design prompt §4 Navigation / Tab bar）。
 *
 * <p>整条是玻璃胶囊，选中项背后压一枚 well 色的药丸；切换时药丸在 250ms 内滑过去。</p>
 */
public class GlassTabBar extends FrameLayout {

    public interface Listener {
        void onTabSelected(int index);
    }

    private final Palette palette;
    private final LinearLayout items;
    private final View pill;
    private final ImageView[] icons;
    private final TextView[] labels;
    private final String[] titles;
    private int selected = 0;
    private Listener listener;
    private RefractionPillDrawable pillDrawable;
    private android.animation.ValueAnimator sweepAnimator;

    public GlassTabBar(Context context, Palette palette, String[] titles, int[] iconRes) {
        super(context);
        this.palette = palette;
        this.titles = titles;

        setBackground(new GlassDrawable(palette.glass, palette.rimTop, palette.rimBottom,
                Ui.dp(context, 31)));
        setOutlineSpotShadowColor(0x14111113);
        setOutlineAmbientShadowColor(0x0A111113);
        setElevation(Ui.dp(context, 12));
        setClipToPadding(false);

        pill = new View(context);
        // 选中态是一块「玻璃透镜」，不是一块灰底：镜体渐变 + 左上镜面高光 + 上下缘折射弧。
        pillDrawable = new RefractionPillDrawable(palette, Ui.dp(context, 27),
                context.getResources().getDisplayMetrics().density);
        pill.setBackground(pillDrawable);
        pill.setElevation(Ui.dp(context, 2));
        addView(pill, new LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT));

        items = new LinearLayout(context);
        items.setOrientation(LinearLayout.HORIZONTAL);
        items.setBaselineAligned(false);
        addView(items, new LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT));

        icons = new ImageView[titles.length];
        labels = new TextView[titles.length];
        for (int i = 0; i < titles.length; i++) {
            LinearLayout item = new LinearLayout(context);
            item.setOrientation(LinearLayout.VERTICAL);
            item.setGravity(Gravity.CENTER);
            item.setClickable(true);
            item.setFocusable(true);
            item.setBackgroundColor(0x00000000);

            ImageView icon = new ImageView(context);
            icon.setImageResource(iconRes[i]);
            icon.setColorFilter(palette.ink);
            LinearLayout.LayoutParams iconParams =
                    new LinearLayout.LayoutParams(Ui.dp(context, 24), Ui.dp(context, 24));
            item.addView(icon, iconParams);

            TextView label = Ui.text(context, titles[i], 10f, palette.ink, Ui.MEDIUM);
            label.setGravity(Gravity.CENTER);
            LinearLayout.LayoutParams labelParams =
                    new LinearLayout.LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT);
            labelParams.topMargin = Ui.dp(context, 4);
            item.addView(label, labelParams);

            final int index = i;
            item.setOnClickListener(v -> select(index, true));
            icons[i] = icon;
            labels[i] = label;
            items.addView(item, new LinearLayout.LayoutParams(0, LayoutParams.MATCH_PARENT, 1f));
        }
        applySelectionColors();
    }

    public void setListener(Listener listener) {
        this.listener = listener;
    }

    public int getSelected() {
        return selected;
    }

    /** 选中某一项；notify=false 用于初次布局时的静默定位。 */
    public void select(int index, boolean notify) {
        if (index == selected) {
            applySelectionColors();
            return;
        }
        int oldLeft = pill.getLeft();
        selected = index;
        applySelectionColors();
        layoutPill();
        int newLeft = pill.getLeft();
        if (pill.getWidth() > 0 && oldLeft != newLeft) {
            pill.setTranslationX(oldLeft - newLeft);
            pill.animate().translationX(0f)
                    .setDuration(250)
                    .setInterpolator(new DecelerateInterpolator())
                    .start();
            playRefractionSweep();
        }
        if (notify && listener != null) {
            listener.onTabSelected(index);
        }
    }

    /**
     * 切换时让镜面高光横穿透镜一次：光在移动的玻璃上扫过，是「折射」最容易被眼睛认出的信号。
     * 与胶囊滑动同为 250ms，结束后回到静止位置。
     */
    private void playRefractionSweep() {
        if (pillDrawable == null) {
            return;
        }
        if (sweepAnimator != null) {
            sweepAnimator.cancel();
        }
        sweepAnimator = android.animation.ValueAnimator.ofFloat(0f, 1f);
        sweepAnimator.setDuration(320);
        sweepAnimator.setInterpolator(new android.view.animation.AccelerateDecelerateInterpolator());
        sweepAnimator.addUpdateListener(
                animation -> pillDrawable.setSweep((float) animation.getAnimatedValue()));
        sweepAnimator.addListener(new android.animation.AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(android.animation.Animator animation) {
                // 扫完回到静止位置，否则高光会一直停在被选中的那一侧。
                pillDrawable.setSweep(-1f);
            }
        });
        sweepAnimator.start();
    }

    private void applySelectionColors() {
        for (int i = 0; i < icons.length; i++) {
            boolean active = i == selected;
            icons[i].setColorFilter(active ? palette.tint : palette.ink);
            labels[i].setTextColor(active ? palette.tint : palette.ink);
        }
    }

    private void layoutPill() {
        View item = items.getChildAt(selected);
        if (item == null || item.getWidth() == 0) {
            return;
        }
        // 透镜比图标略大一圈：留出折射弧的厚度，太贴边会看不出玻璃的边。
        int inset = Ui.dp(getContext(), 3);
        int vertical = Ui.dp(getContext(), 4);
        int left = item.getLeft() + inset;
        int right = item.getRight() - inset;
        pill.layout(left, vertical, right, getHeight() - vertical);
    }

    @Override
    protected void onLayout(boolean changed, int left, int top, int right, int bottom) {
        super.onLayout(changed, left, top, right, bottom);
        pill.setTranslationX(0f);
        layoutPill();
    }

    /** 让整条标签栏压在内容之上：胶囊 + 一道淡投影。 */
    public static FrameLayout.LayoutParams barParams(Context context, int bottomInsetPx) {
        FrameLayout.LayoutParams params = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(context, 62));
        params.gravity = Gravity.BOTTOM;
        params.bottomMargin = bottomInsetPx + Ui.dp(context, 20);
        params.leftMargin = Ui.dp(context, 20);
        params.rightMargin = Ui.dp(context, 20);
        return params;
    }
}
