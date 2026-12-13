package com.ciallo.status_online.ui;

import android.content.Context;
import android.content.res.Configuration;

import com.ciallo.status_online.R;
import com.ciallo.status_online.data.Prefs;

/**
 * Native 设计令牌的运行时视图。
 *
 * <p>颜色来源有两条：默认的「琥珀」主题读 {@code res/values/colors.xml}（深色由
 * {@code values-night} 覆盖）；其余主题读 {@link ThemeSpec} 里的显式令牌。
 * 这样换主题只换一整套令牌，界面代码一行都不用改 —— 所有屏都只认 {@link Palette} 的字段。</p>
 *
 * <p>界面里仍然只允许取 {@code tint} 与 {@code glow}，不允许自造颜色。</p>
 */
public final class Palette {

    /** 当前主题的 id（{@link ThemeSpec#IDS} 之一）。 */
    public final String themeId;
    public final boolean dark;
    public final int canvas;
    public final int well;
    public final int hairline;
    public final int ink;
    public final int ink2;
    public final int ink3;
    public final int tint;
    public final int glow;
    public final int mist;
    public final int scenicMid;
    public final int cream;
    public final int error;
    public final int success;
    public final int ripple;

    /** 玻璃填充（面板）；clear 是叠在氛围上的「清玻璃」。 */
    public final int glass;
    public final int glassClear;
    /** 没有系统材质时的不透明兜底（用于对话框等会被系统合成的位置）。 */
    public final int glassStrong;
    /** 面板 0.5pt 描边：上亮下暗。 */
    public final int rimTop;
    public final int rimBottom;

    private Palette(Context context, ThemeSpec spec, boolean systemNight) {
        // 深色背景（墨黑纯色 / 偏暗的照片）要连带把令牌切深色，否则深字压深底读不出来。
        dark = spec.useDark(systemNight) || Backdrop.isDark(context);
        themeId = spec.id;
        if (spec.fromResources) {
            canvas = color(context, R.color.canvas);
            well = color(context, R.color.well);
            hairline = color(context, R.color.hairline);
            ink = color(context, R.color.ink);
            ink2 = color(context, R.color.ink_2);
            ink3 = color(context, R.color.ink_3);
            tint = color(context, R.color.tint);
            glow = color(context, R.color.glow);
            mist = color(context, R.color.mist);
            scenicMid = color(context, R.color.scenic_mid);
            cream = color(context, R.color.cream);
        } else {
            canvas = pick(dark, spec.canvasLight, spec.canvasDark);
            well = pick(dark, spec.wellLight, spec.wellDark);
            hairline = pick(dark, spec.hairlineLight, spec.hairlineDark);
            ink = pick(dark, spec.inkLight, spec.inkDark);
            ink2 = pick(dark, spec.ink2Light, spec.ink2Dark);
            ink3 = pick(dark, spec.ink3Light, spec.ink3Dark);
            tint = pick(dark, spec.tintLight, spec.tintDark);
            glow = pick(dark, spec.glowLight, spec.glowDark);
            mist = pick(dark, spec.mistLight, spec.mistDark);
            scenicMid = pick(dark, spec.scenicMidLight, spec.scenicMidDark);
            cream = pick(dark, spec.creamLight, spec.creamDark);
        }
        error = dark ? 0xFFE4836C : 0xFFC2452D;
        success = dark ? 0xFF79B78F : 0xFF3F7D58;
        ripple = dark ? 0x22FFFFFF : 0x14111113;
        int glassFill = dark ? 0x992C2C30 : 0xB8FFFFFF;
        int clearFill = dark ? 0x662C2C30 : 0x80FFFFFF;
        if (ThemeSpec.BLUE_PINK.equals(spec.id) && !dark) {
            // 蓝粉白是更冷的一档，玻璃也跟着冷一点，否则面板在冷白画布上会发黄。
            glassFill = 0xB8FBFDFF;
            clearFill = 0x80FBFDFF;
        }
        glass = glassFill;
        glassClear = clearFill;
        glassStrong = dark ? 0xE62C2C30 : 0xE8FFFFFF;
        rimTop = dark ? 0x2EFFFFFF : 0xF2FFFFFF;
        rimBottom = dark ? 0x0AFFFFFF : 0x40FFFFFF;
    }

    public static Palette of(Context context) {
        return new Palette(context, currentSpec(context), Palette.isDark(context));
    }

    /** 不读配置、直接用某套主题构造（设置页预览用）。 */
    public static Palette of(Context context, String themeId) {
        return new Palette(context, ThemeSpec.byId(themeId), Palette.isDark(context));
    }

    public static String currentThemeId(Context context) {
        return new Prefs(context).theme();
    }

    private static ThemeSpec currentSpec(Context context) {
        return ThemeSpec.byId(new Prefs(context).theme());
    }

    public static boolean isDark(Context context) {
        return (context.getResources().getConfiguration().uiMode
                & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
    }

    /** 用给定不透明度重写颜色的 alpha 通道（RGB 不变）。 */
    public int alpha(int color, float alpha) {
        float clamped = Math.max(0f, Math.min(1f, alpha));
        return (color & 0x00FFFFFF) | (Math.round(clamped * 255f) << 24);
    }

    private static int pick(boolean dark, int light, int darkColor) {
        return dark ? darkColor : light;
    }

    private static int color(Context context, int resId) {
        return context.getColor(resId);
    }
}


