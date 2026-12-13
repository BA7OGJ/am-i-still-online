package com.ciallo.status_online.ui;

import android.content.Context;
import android.graphics.Outline;
import android.view.View;
import android.view.ViewOutlineProvider;
import android.widget.LinearLayout;

/**
 * 玻璃面板容器（纵向排列）。
 *
 * <p>设计稿里「一切内容都在浮动玻璃上」：填充半透明、0.5pt 亮边、
 * 一道很宽很淡的投影（用系统 elevation 近似，见 {@link GlassDrawable}）。
 * 纵向排列是刻意的：列表行、表单行直接 addView 就会往下叠，不会全挤在同一处。</p>
 *
 * <p>圆角只允许 24 / 26 / 28（瓦片、列表、主面板）与胶囊；不要在这里传 12、16。</p>
 */
public class GlassPanel extends LinearLayout {

    private final float radiusPx;

    public GlassPanel(Context context, Palette palette, float radiusDp) {
        this(context, palette, radiusDp, false);
    }

    public GlassPanel(Context context, Palette palette, float radiusDp, boolean clear) {
        super(context);
        this.radiusPx = Ui.dp(context, radiusDp);
        setOrientation(VERTICAL);
        setBaselineAligned(false);
        setBackground(new GlassDrawable(
                clear ? palette.glassClear : palette.glass,
                palette.rimTop, palette.rimBottom, radiusPx));
        setClipToOutline(false);
        // 系统默认阴影太重，会把半透明玻璃的四周压暗；这里把阴影颜色改到设计稿的
        // 0 10 30 rgba(17,17,19,0.07) 量级，并且只保留一层很淡的环境光。
        setOutlineSpotShadowColor(0x12111113);
        setOutlineAmbientShadowColor(0x08111113);
        setElevation(Ui.dp(context, 10));
        setOutlineProvider(new ViewOutlineProvider() {
            @Override
            public void getOutline(View view, Outline outline) {
                outline.setRoundRect(0, 0, view.getWidth(), view.getHeight(), radiusPx);
            }
        });
    }
}
