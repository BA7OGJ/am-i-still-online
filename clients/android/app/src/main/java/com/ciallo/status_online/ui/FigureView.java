package com.ciallo.status_online.ui;

import android.content.Context;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * 数字 + 单位（design prompt §4 Figure）。
 *
 * <p>用同一个 LinearLayout 的两个 TextView 实现：LinearLayout 默认按基线对齐，
 * 所以「96pt 的数字 + 38pt 的灰色单位」天然落在同一条基线上，不需要手工算偏移。
 * 数字永远是 500 字重、墨色，单位是墨-2 灰、约为数字的 40%。</p>
 */
public class FigureView extends LinearLayout {

    private final TextView value;
    private final TextView unit;

    public FigureView(Context context, Palette palette) {
        super(context);
        setOrientation(HORIZONTAL);
        setBaselineAligned(true);
        setGravity(android.view.Gravity.TOP);
        setClipToPadding(false);

        value = Ui.text(context, "", 64f, palette.ink, Ui.MEDIUM);
        value.setLetterSpacing(-0.02f);
        addView(value, new LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT));

        unit = Ui.text(context, "", 26f, palette.ink2, Ui.MEDIUM);
        LayoutParams unitParams = new LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT);
        unitParams.setMarginStart(Ui.dp(context, 3));
        addView(unit, unitParams);
    }

    /**
     * @param value 数字（可以带千分位）
     * @param unit  单位；传空串表示无单位
     * @param sizeSp 数字字号，单位自动取 40%
     */
    public void set(String value, String unit, float sizeSp) {
        this.value.setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, sizeSp);
        this.value.setText(value);
        boolean hasCjk = containsCjk(unit);
        // 负字距只用于数字与拉丁字母；中文单位保持 0（设计稿 §3 原则）。
        this.value.setLetterSpacing(hasCjk ? 0f : -0.02f);
        this.unit.setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, sizeSp * 0.4f);
        this.unit.setText(unit);
        this.unit.setVisibility(unit.isEmpty() ? GONE : VISIBLE);
    }

    public void setColor(int ink, int ink2) {
        value.setTextColor(ink);
        unit.setTextColor(ink2);
    }

    private static boolean containsCjk(String text) {
        for (int i = 0; i < text.length(); i++) {
            if (Character.UnicodeScript.of(text.charAt(i)) == Character.UnicodeScript.HAN) {
                return true;
            }
        }
        return false;
    }
}
