package com.ciallo.status_online.ui;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.RippleDrawable;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.appcompat.widget.SwitchCompat;

import com.ciallo.status_online.R;

import java.util.List;

/**
 * 视图工厂。
 *
 * <p>界面刻意用代码搭而不是 XML：设计令牌（Palette）与组件尺寸都在同一处，
 * 避免「布局里的 12dp 圆角」这种违反设计稿的情况再出现。所有尺寸都取自
 * design prompt 的组件规格，调用方不需要也不想再传颜色。</p>
 */
public final class Ui {

    public static final Typeface REGULAR = Typeface.create("sans-serif", Typeface.NORMAL);
    public static final Typeface MEDIUM = Typeface.create("sans-serif-medium", Typeface.NORMAL);
    public static final Typeface BOLD = Typeface.create("sans-serif", Typeface.BOLD);

    private static final String VALUE_TAG = "ui.row.value";

    /** 行 + 尾随值的引用，供设置页做局部更新。 */
    public static final class ValueRow {
        public final LinearLayout view;
        public final TextView value;

        ValueRow(LinearLayout view, TextView value) {
            this.view = view;
            this.value = value;
        }
    }

    private Ui() {
    }

    public static int dp(Context context, float value) {
        return Math.round(value * context.getResources().getDisplayMetrics().density);
    }

    // ---------------------------------------------------------------- 基础文本

    public static TextView text(Context context, CharSequence content, float sizeSp, int color,
                                Typeface typeface) {
        TextView view = new TextView(context);
        view.setText(content);
        view.setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp);
        view.setTextColor(color);
        view.setTypeface(typeface);
        view.setIncludeFontPadding(false);
        view.setLineSpacing(0f, 1.06f);
        return view;
    }

    public static TextView text(Context context, CharSequence content, float sizeSp, int color) {
        return text(context, content, sizeSp, color, REGULAR);
    }

    /** 表格数字：行、印章、图表标签里的数值必须等宽。 */
    public static TextView tabular(TextView view) {
        view.setFontFeatureSettings("tnum");
        return view;
    }

    public static View space(Context context, float heightDp) {
        View view = new View(context);
        view.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(context, heightDp)));
        return view;
    }

    public static View hairline(Context context, Palette palette, float startInsetDp) {
        View view = new View(context);
        view.setBackgroundColor(palette.hairline);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(context, 0.5f)));
        params.leftMargin = dp(context, startInsetDp);
        view.setLayoutParams(params);
        return view;
    }

    public static void margins(View view, float left, float top, float right, float bottom, Context context) {
        ViewGroup.LayoutParams raw = view.getLayoutParams();
        if (!(raw instanceof ViewGroup.MarginLayoutParams)) {
            return;
        }
        ViewGroup.MarginLayoutParams params = (ViewGroup.MarginLayoutParams) raw;
        params.leftMargin = dp(context, left);
        params.topMargin = dp(context, top);
        params.rightMargin = dp(context, right);
        params.bottomMargin = dp(context, bottom);
        view.setLayoutParams(params);
    }

    // ---------------------------------------------------------------- 图标与布局

    public static ImageView icon(Context context, int resId, float sizeDp, int color) {
        ImageView view = new ImageView(context);
        view.setImageResource(resId);
        if (color != 0) {
            view.setColorFilter(color);
        }
        view.setLayoutParams(new LinearLayout.LayoutParams(dp(context, sizeDp), dp(context, sizeDp)));
        return view;
    }

    public static LinearLayout column(Context context) {
        LinearLayout view = new LinearLayout(context);
        view.setOrientation(LinearLayout.VERTICAL);
        view.setClipChildren(false);
        view.setClipToPadding(false);
        return view;
    }

    public static LinearLayout row(Context context) {
        LinearLayout view = new LinearLayout(context);
        view.setOrientation(LinearLayout.HORIZONTAL);
        view.setGravity(Gravity.CENTER_VERTICAL);
        view.setBaselineAligned(false);
        return view;
    }

    // ---------------------------------------------------------------- 玻璃容器

    /** 内容面板：28dp 圆角、18dp 内边距。列表不要用这个，用 {@link #listPanel}。 */
    public static GlassPanel panel(Context context, Palette palette, float radiusDp, boolean clear) {
        GlassPanel panel = new GlassPanel(context, palette, radiusDp, clear);
        int pad = dp(context, 18);
        panel.setPadding(pad, dp(context, 16), pad, dp(context, 16));
        return panel;
    }

    /** 列表面板：26dp 圆角，纵向 4dp 内边距，行自带 18dp 横向内边距。 */
    public static GlassPanel listPanel(Context context, Palette palette, List<View> rows) {
        GlassPanel panel = new GlassPanel(context, palette, 26);
        panel.setPadding(0, dp(context, 4), 0, dp(context, 4));
        for (int i = 0; i < rows.size(); i++) {
            panel.addView(rows.get(i));
            if (i < rows.size() - 1) {
                panel.addView(hairline(context, palette, 60));
            }
        }
        return panel;
    }

    // ---------------------------------------------------------------- 列表行

    /**
     * 一行（design prompt §4 List Row）。
     *
     * @param current 唯一一行「现在 / 下一个 / 进行中」时为 true：图标与副行用琥珀、标题 600
     * @param muted   过去 / 失效行：图标 Ink 3、标题与值 Ink 2
     */
    public static LinearLayout listRow(Context context, Palette palette, int iconRes,
                                       CharSequence title, CharSequence sub, CharSequence value,
                                       boolean current, boolean muted, boolean chevron,
                                       Runnable onClick) {
        LinearLayout row = row(context);
        int height = (sub == null || sub.length() == 0) ? 54 : 66;
        row.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(context, height)));
        row.setPadding(dp(context, 18), 0, dp(context, 18), 0);
        row.setBackground(new RippleDrawable(ColorStateList.valueOf(palette.ripple), null, null));

        FrameLayout iconBox = new FrameLayout(context);
        iconBox.setLayoutParams(new LinearLayout.LayoutParams(dp(context, 30), dp(context, 30)));
        ImageView glyph = icon(context, iconRes, 18,
                current ? palette.tint : (muted ? palette.ink3 : palette.ink2));
        iconBox.addView(glyph, new FrameLayout.LayoutParams(dp(context, 18), dp(context, 18), Gravity.CENTER));
        row.addView(iconBox);

        LinearLayout textColumn = column(context);
        LinearLayout.LayoutParams textParams =
                new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        textParams.setMarginStart(dp(context, 12));
        row.addView(textColumn, textParams);

        TextView titleView = text(context, title, 17f,
                muted ? palette.ink2 : palette.ink, current ? MEDIUM : REGULAR);
        textColumn.addView(titleView);
        if (sub != null && sub.length() > 0) {
            TextView subView = text(context, sub, 15f, current ? palette.tint : palette.ink2);
            LinearLayout.LayoutParams subParams =
                    new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,
                            ViewGroup.LayoutParams.WRAP_CONTENT);
            subParams.topMargin = dp(context, 2);
            textColumn.addView(subView, subParams);
        }

        if (value != null) {
            TextView valueView = tabular(text(context, value, 17f,
                    current ? palette.ink : palette.ink2, current ? MEDIUM : REGULAR));
            valueView.setGravity(Gravity.END);
            valueView.setTag(VALUE_TAG);
            LinearLayout.LayoutParams valueParams =
                    new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,
                            ViewGroup.LayoutParams.WRAP_CONTENT);
            valueParams.setMarginStart(dp(context, 8));
            row.addView(valueView, valueParams);
        }

        if (chevron) {
            ImageView chevronView = icon(context, R.drawable.ic_chevron, 16, palette.ink3);
            LinearLayout.LayoutParams chevronParams =
                    new LinearLayout.LayoutParams(dp(context, 16), dp(context, 16));
            chevronParams.setMarginStart(dp(context, 8));
            row.addView(chevronView, chevronParams);
        }

        if (onClick != null) {
            row.setClickable(true);
            row.setFocusable(true);
            row.setOnClickListener(v -> onClick.run());
        }
        return row;
    }

    /** 带开关的行；开关只有一个（尾随），颜色只用琥珀与 well。 */
    public static LinearLayout switchRow(Context context, Palette palette, int iconRes,
                                         CharSequence title, CharSequence sub,
                                         boolean checked, boolean enabled,
                                         android.widget.CompoundButton.OnCheckedChangeListener listener) {
        LinearLayout row = listRow(context, palette, iconRes, title, sub, null,
                false, false, false, null);
        row.setClickable(false);
        SwitchCompat toggle = new SwitchCompat(context);
        toggle.setChecked(checked);
        toggle.setEnabled(enabled);
        toggle.setShowText(false);
        toggle.setThumbTintList(new ColorStateList(
                new int[][] {new int[] {android.R.attr.state_checked}, new int[] {}},
                new int[] {palette.glow, palette.dark ? palette.ink2 : Color.WHITE}));
        toggle.setTrackTintList(new ColorStateList(
                new int[][] {new int[] {android.R.attr.state_checked}, new int[] {}},
                new int[] {palette.alpha(palette.glow, 0.55f), palette.well}));
        toggle.setOnCheckedChangeListener(listener);
        LinearLayout.LayoutParams params =
                new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,
                        ViewGroup.LayoutParams.WRAP_CONTENT);
        params.setMarginStart(dp(context, 8));
        row.addView(toggle, params);
        row.setTag(toggle);
        return row;
    }

    /** 取出 {@link #switchRow} 里的开关（设置页刷新时用）。 */
    public static SwitchCompat switchOf(View row) {
        Object tag = row.getTag();
        return tag instanceof SwitchCompat ? (SwitchCompat) tag : null;
    }

    /** 与 {@link #listRow} 相同，但同时把尾随值暴露出来，便于局部更新。 */
    public static ValueRow valueRow(Context context, Palette palette, int iconRes,
                                    CharSequence title, CharSequence sub, CharSequence value,
                                    boolean current, boolean muted, boolean chevron,
                                    Runnable onClick) {
        LinearLayout row = listRow(context, palette, iconRes, title, sub, value,
                current, muted, chevron, onClick);
        TextView valueView = row.findViewWithTag(VALUE_TAG);
        return new ValueRow(row, valueView);
    }

    // ---------------------------------------------------------------- 瓦片与按钮

    public static GlassPanel quickTile(Context context, Palette palette, int iconRes, String label,
                                       boolean amber, Runnable onClick) {
        GlassPanel tile = new GlassPanel(context, palette, 24);
        tile.setLayoutParams(new LinearLayout.LayoutParams(0, dp(context, 76), 1f));
        LinearLayout content = column(context);
        content.setGravity(Gravity.CENTER);
        content.addView(icon(context, iconRes, 22, amber ? palette.tint : palette.ink2));
        TextView text = text(context, label, 13f, palette.ink, MEDIUM);
        LinearLayout.LayoutParams textParams =
                new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,
                        ViewGroup.LayoutParams.WRAP_CONTENT);
        textParams.topMargin = dp(context, 8);
        content.addView(text, textParams);
        tile.addView(content, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        tile.setBackground(new RippleDrawable(ColorStateList.valueOf(palette.ripple),
                tile.getBackground(), null));
        if (onClick != null) {
            tile.setClickable(true);
            tile.setOnClickListener(v -> onClick.run());
        }
        return tile;
    }

    public static GlassPanel statTile(Context context, Palette palette, String label,
                                      String value, String unit, String note) {
        GlassPanel tile = new GlassPanel(context, palette, 24);
        tile.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        tile.setPadding(dp(context, 18), dp(context, 16), dp(context, 18), dp(context, 16));
        LinearLayout content = column(context);
        content.addView(text(context, label, 15f, palette.ink2, MEDIUM));
        FigureView figure = new FigureView(context, palette);
        figure.set(value, unit, 36f);
        LinearLayout.LayoutParams figureParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        figureParams.topMargin = dp(context, 6);
        content.addView(figure, figureParams);
        TextView noteView = text(context, note, 15f, palette.ink2);
        LinearLayout.LayoutParams noteParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        noteParams.topMargin = dp(context, 1);
        content.addView(noteView, noteParams);
        tile.addView(content);
        return tile;
    }

    /** 主按钮：glow 胶囊 + 墨色文字（整个设计里唯一一枚实色按钮）。 */
    public static LinearLayout primaryButton(Context context, Palette palette, String label,
                                             int iconRes, Runnable onClick) {
        LinearLayout button = row(context);
        button.setGravity(Gravity.CENTER);
        button.setBackground(new GlassDrawable(palette.glow, palette.rimTop, palette.rimBottom,
                dp(context, 25)));
        button.setElevation(dp(context, 4));
        button.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(context, 50)));
        if (iconRes != 0) {
            ImageView glyph = icon(context, iconRes, 17, palette.ink);
            LinearLayout.LayoutParams glyphParams =
                    new LinearLayout.LayoutParams(dp(context, 17), dp(context, 17));
            glyphParams.setMarginEnd(dp(context, 8));
            button.addView(glyph, glyphParams);
        }
        button.addView(text(context, label, 17f, palette.ink, MEDIUM));
        button.setClickable(true);
        button.setOnClickListener(v -> onClick.run());
        return button;
    }

    public static FrameLayout glassCircle(Context context, Palette palette, int iconRes,
                                          Runnable onClick) {
        FrameLayout circle = new FrameLayout(context);
        circle.setLayoutParams(new LinearLayout.LayoutParams(dp(context, 44), dp(context, 44)));
        circle.setBackground(new GlassDrawable(palette.glass, palette.rimTop, palette.rimBottom,
                dp(context, 22)));
        circle.setElevation(dp(context, 6));
        circle.addView(icon(context, iconRes, 20, palette.ink),
                new FrameLayout.LayoutParams(dp(context, 20), dp(context, 20), Gravity.CENTER));
        if (onClick != null) {
            circle.setClickable(true);
            circle.setOnClickListener(v -> onClick.run());
        }
        return circle;
    }

    public static LinearLayout glassPill(Context context, Palette palette, int iconRes, String label,
                                         Runnable onClick) {
        LinearLayout pill = row(context);
        pill.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, dp(context, 44)));
        pill.setPadding(dp(context, 14), 0, dp(context, 14), 0);
        pill.setBackground(new GlassDrawable(palette.glass, palette.rimTop, palette.rimBottom,
                dp(context, 22)));
        pill.setElevation(dp(context, 6));
        if (iconRes != 0) {
            ImageView glyph = icon(context, iconRes, 18, palette.tint);
            LinearLayout.LayoutParams glyphParams =
                    new LinearLayout.LayoutParams(dp(context, 18), dp(context, 18));
            glyphParams.setMarginEnd(dp(context, 8));
            pill.addView(glyph, glyphParams);
        }
        pill.addView(text(context, label, 16f, palette.ink, MEDIUM));
        if (onClick != null) {
            pill.setClickable(true);
            pill.setOnClickListener(v -> onClick.run());
        }
        return pill;
    }

    // ---------------------------------------------------------------- 表单

    public static EditText formField(Context context, Palette palette, String hint, int inputType,
                                     String value) {
        EditText field = new EditText(context);
        field.setText(value == null ? "" : value);
        field.setHint(hint);
        field.setHintTextColor(palette.ink3);
        field.setTextColor(palette.ink);
        field.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17f);
        field.setTypeface(REGULAR);
        field.setInputType(inputType | InputType.TYPE_CLASS_TEXT);
        field.setSingleLine(true);
        field.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
        field.setBackground(null);
        field.setPadding(0, 0, 0, 0);
        field.setIncludeFontPadding(false);
        if (field.getTextCursorDrawable() != null) {
            field.getTextCursorDrawable().setTint(palette.tint);
        }
        return field;
    }

    /** 表单行：标题在左、输入在右（design prompt §4 Form fields）。 */
    public static LinearLayout formRow(Context context, Palette palette, String label, EditText field) {
        LinearLayout row = row(context);
        row.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(context, 54)));
        row.setPadding(dp(context, 18), 0, dp(context, 18), 0);
        row.addView(text(context, label, 17f, palette.ink));
        LinearLayout.LayoutParams fieldParams =
                new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        fieldParams.setMarginStart(dp(context, 16));
        row.addView(field, fieldParams);
        return row;
    }

    /** 面板 / 列表上方的分组标签：15sp 600 灰，左 18dp，下 8dp。 */
    public static TextView sectionLabel(Context context, Palette palette, String label) {
        TextView view = text(context, label, 15f, palette.ink2, MEDIUM);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        params.leftMargin = dp(context, 18);
        params.bottomMargin = dp(context, 8);
        view.setLayoutParams(params);
        return view;
    }

    /** 详情 / 弹层里的「标签 — 值」行：标签 15sp 灰，值 17sp 墨色等宽。 */
    public static LinearLayout infoRow(Context context, Palette palette, String label, String value) {
        LinearLayout row = row(context);
        row.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(context, 44)));
        row.setPadding(dp(context, 20), 0, dp(context, 20), 0);
        row.addView(text(context, label, 15f, palette.ink2));
        TextView valueView = tabular(text(context, value, 17f, palette.ink));
        valueView.setGravity(Gravity.END);
        LinearLayout.LayoutParams valueParams =
                new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        valueParams.setMarginStart(dp(context, 16));
        row.addView(valueView, valueParams);
        return row;
    }

    /** 三格印章：标签 13sp 灰在上，值 17sp 600 在下；左右两端贴边、中间居中。 */
    public static LinearLayout stamps(Context context, Palette palette,
                                      String[] labels, String[] values) {
        LinearLayout row = row(context);
        row.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        row.setBaselineAligned(false);
        for (int i = 0; i < labels.length; i++) {
            LinearLayout column = column(context);
            if (i == 0) {
                column.setGravity(Gravity.START);
            } else if (i == labels.length - 1) {
                column.setGravity(Gravity.END);
            } else {
                column.setGravity(Gravity.CENTER_HORIZONTAL);
            }
            column.addView(text(context, labels[i], 13f, palette.ink2));
            TextView valueView = tabular(text(context, values[i], 17f, palette.ink, MEDIUM));
            LinearLayout.LayoutParams valueParams = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            valueParams.topMargin = dp(context, 2);
            column.addView(valueView, valueParams);
            row.addView(column, new LinearLayout.LayoutParams(
                    0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        }
        return row;
    }

    /** 单行面板（「下一个」/「立即」这类入口）：24dp 圆角、72dp 高、琥珀图标。 */
    public static GlassPanel singleRowPanel(Context context, Palette palette, int iconRes,
                                            String title, String sub, Runnable onClick) {
        GlassPanel panel = new GlassPanel(context, palette, 24);
        panel.setPadding(Ui.dp(context, 18), 0, Ui.dp(context, 18), 0);
        panel.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(context, 72)));
        LinearLayout content = row(context);
        content.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        panel.addView(content);

        FrameLayout iconBox = new FrameLayout(context);
        iconBox.setLayoutParams(new LinearLayout.LayoutParams(dp(context, 30), dp(context, 30)));
        iconBox.addView(icon(context, iconRes, 22, palette.tint),
                new FrameLayout.LayoutParams(dp(context, 22), dp(context, 22), Gravity.CENTER));
        content.addView(iconBox);

        LinearLayout column = column(context);
        LinearLayout.LayoutParams columnParams =
                new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        columnParams.setMarginStart(dp(context, 14));
        content.addView(column, columnParams);
        column.addView(text(context, title, 17f, palette.ink, MEDIUM));
        TextView subView = text(context, sub, 15f, palette.ink2);
        LinearLayout.LayoutParams subParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        subParams.topMargin = dp(context, 2);
        column.addView(subView, subParams);

        content.addView(icon(context, R.drawable.ic_chevron, 16, palette.ink3),
                new LinearLayout.LayoutParams(dp(context, 16), dp(context, 16)));

        panel.setBackground(new RippleDrawable(ColorStateList.valueOf(palette.ripple),
                panel.getBackground(), null));
        panel.setClickable(true);
        panel.setOnClickListener(v -> onClick.run());
        return panel;
    }

    public static View wrap(View view) {
        return view;
    }

    /** 把 {@code http://host:port} 压成 {@code host:port}，用于设置页与脚注。 */
    public static String hostOf(String baseUrl) {
        if (baseUrl == null || baseUrl.isEmpty()) {
            return "未配置";
        }
        try {
            java.net.URI uri = new java.net.URI(baseUrl);
            String host = uri.getHost();
            if (host == null) {
                return baseUrl;
            }
            int port = uri.getPort();
            return port > 0 ? host + ":" + port : host;
        } catch (Exception ignored) {
            return baseUrl;
        }
    }
}
