package com.ciallo.status_online.ui;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.view.View;

import com.ciallo.status_online.data.Store;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * 电量曲线（design prompt §4 Charts / Line）。
 *
 * <p>一条 24 小时的电量折线：走过的那段是实色 tint，充电区间在底部画一条 glow 色带
 * （光被填进去的地方），末端一枚白环圆点 =「现在」。没有网格线、没有图例、没有坐标轴刻度，
 * 只在图上直接标两三个数值 —— 和设计稿里其它图表同一套语言。</p>
 */
public class BatteryChartView extends View {

    private final Palette palette;
    private final Paint linePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint chargePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint dotPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint ringPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint labelPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint glowPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path linePath = new Path();
    private final Path areaPath = new Path();
    private final RectF rect = new RectF();

    private List<Store.BatterySample> samples;
    private long fromMillis;
    private long toMillis = 1L;
    private int currentPercent = -1;
    /** 预建的渐变（onDraw 里不分配对象）。尺寸或主题变化时重建。 */
    private android.graphics.Shader areaShader;
    private android.graphics.Shader glowShader;

    public BatteryChartView(Context context, Palette palette) {
        super(context);
        this.palette = palette;
        linePaint.setStyle(Paint.Style.STROKE);
        linePaint.setStrokeWidth(Ui.dp(context, 2.5f));
        linePaint.setStrokeCap(Paint.Cap.ROUND);
        linePaint.setStrokeJoin(Paint.Join.ROUND);
        linePaint.setDither(true);
        fillPaint.setStyle(Paint.Style.FILL);
        chargePaint.setStyle(Paint.Style.FILL);
        labelPaint.setTextSize(Ui.dp(context, 12));
        labelPaint.setTypeface(Ui.REGULAR);
        dotPaint.setStyle(Paint.Style.FILL);
        ringPaint.setStyle(Paint.Style.STROKE);
        ringPaint.setStrokeWidth(Ui.dp(context, 1.5f));
    }

    private void buildShaders() {
        float density = Ui.dp(getContext(), 1);
        float top = 12 * density;
        float bottom = getHeight() - 22 * density;
        areaShader = new android.graphics.LinearGradient(0f, top, 0f, bottom,
                palette.alpha(palette.tint, 0.20f), palette.alpha(palette.tint, 0.02f),
                android.graphics.Shader.TileMode.CLAMP);
        glowShader = new android.graphics.RadialGradient(0f, 0f, 14 * density,
                palette.alpha(palette.glow, 0.8f), palette.alpha(palette.glow, 0f),
                android.graphics.Shader.TileMode.CLAMP);
    }

    @Override
    protected void onSizeChanged(int w, int h, int oldw, int oldh) {
        super.onSizeChanged(w, h, oldw, oldh);
        buildShaders();
    }

    public void setData(List<Store.BatterySample> samples, long fromMillis, long toMillis,
                        int currentPercent) {
        this.samples = samples;
        this.fromMillis = fromMillis;
        this.toMillis = Math.max(fromMillis + 1L, toMillis);
        this.currentPercent = currentPercent;
        invalidate();
    }

    @Override
    protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
        setMeasuredDimension(MeasureSpec.getSize(widthMeasureSpec), Ui.dp(getContext(), 132));
    }

    @Override
    protected void onDraw(Canvas canvas) {
        float density = Ui.dp(getContext(), 1);
        float left = 0f;
        float right = getWidth();
        float top = 12 * density;
        float bottom = getHeight() - 22 * density;
        float height = bottom - top;
        rect.set(left, top, right, bottom);

        // 充电区间：底部一条很淡的 glow 色带，读成「这段时间在充电」。
        if (samples != null) {
            chargePaint.setColor(palette.alpha(palette.glow, 0.34f));
            Long segmentStart = null;
            long previous = fromMillis;
            for (Store.BatterySample sample : samples) {
                if (sample.charging && segmentStart == null) {
                    segmentStart = previous;
                } else if (!sample.charging && segmentStart != null) {
                    drawChargeBand(canvas, segmentStart, sample.at, bottom, density);
                    segmentStart = null;
                }
                previous = sample.at;
            }
            if (segmentStart != null) {
                drawChargeBand(canvas, segmentStart, toMillis, bottom, density);
            }
        }

        if (samples == null || samples.size() < 2) {
            labelPaint.setColor(palette.ink2);
            labelPaint.setTextAlign(Paint.Align.CENTER);
            canvas.drawText("正在积累电量数据", (left + right) / 2f, (top + bottom) / 2f, labelPaint);
            return;
        }

        // 基线与面积填充。
        linePath.reset();
        areaPath.reset();
        boolean first = true;
        float lastX = left;
        float lastY = bottom;
        for (Store.BatterySample sample : samples) {
            float x = left + (right - left) * (sample.at - fromMillis) / (float) (toMillis - fromMillis);
            float y = bottom - height * (sample.percent / 100f);
            if (first) {
                linePath.moveTo(x, y);
                areaPath.moveTo(x, bottom);
                areaPath.lineTo(x, y);
                first = false;
            } else {
                linePath.lineTo(x, y);
                areaPath.lineTo(x, y);
            }
            lastX = x;
            lastY = y;
        }
        areaPath.lineTo(lastX, bottom);
        areaPath.close();

        if (areaShader != null) {
            fillPaint.setShader(areaShader);
            canvas.drawPath(areaPath, fillPaint);
        }

        linePaint.setColor(palette.tint);
        canvas.drawPath(linePath, linePaint);

        // 末端「现在」：白环 + glow 光晕，和设计稿的 now marker 同一写法。
        float radius = 4.5f * density;
        if (glowShader != null) {
            int save = canvas.save();
            canvas.translate(lastX, lastY);
            glowPaint.setShader(glowShader);
            canvas.drawCircle(0f, 0f, 14 * density, glowPaint);
            canvas.restoreToCount(save);
        }
        ringPaint.setColor(palette.rimTop);
        ringPaint.setStrokeWidth(1.5f * density);
        canvas.drawCircle(lastX, lastY, radius + 1.5f * density, ringPaint);
        dotPaint.setColor(palette.tint);
        canvas.drawCircle(lastX, lastY, radius, dotPaint);

        // 直接在图上标「现在」的数值，不做坐标轴。
        int percent = currentPercent >= 0
                ? currentPercent : samples.get(samples.size() - 1).percent;
        labelPaint.setColor(palette.ink);
        labelPaint.setTypeface(Ui.MEDIUM);
        labelPaint.setTextAlign(Paint.Align.RIGHT);
        String value = percent + "%";
        float valueX = Math.min(right, lastX + 10 * density);
        float valueY = Math.max(top + 10 * density, lastY - 10 * density);
        canvas.drawText(value, valueX, valueY, labelPaint);
    }

    private void drawChargeBand(Canvas canvas, long start, long end, float bottom, float density) {
        float x1 = getWidth() * (start - fromMillis) / (float) (toMillis - fromMillis);
        float x2 = getWidth() * (end - fromMillis) / (float) (toMillis - fromMillis);
        if (x2 - x1 < 2 * density) {
            x2 = x1 + 2 * density;
        }
        rect.set(Math.max(0f, x1), bottom - 3 * density, Math.min(getWidth(), x2), bottom);
        canvas.drawRoundRect(rect, 2 * density, 2 * density, chargePaint);
    }

    /** 供面板标题引用：把时间窗写成「最近 24 小时」。 */
    public static String windowLabel(long millis) {
        long hours = Math.max(1L, millis / 3_600_000L);
        return "最近 " + hours + " 小时";
    }

    /** 时间轴标签用（标题旁的右对齐小结）。 */
    public static String rangeLabel(long fromMillis) {
        SimpleDateFormat format = new SimpleDateFormat("HH:mm", Locale.getDefault());
        return format.format(new Date(fromMillis)) + " 起";
    }
}
