package com.ciallo.status_online.ui;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.view.View;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * 时间带（design prompt §4 Charts / Ribbon）。
 *
 * <p>把一段时间画成一条 16dp 高的圆角带：已经发生且「屏幕点亮」的区间用 glow 填充，
 * 右端是「现在」——一枚 3×22dp 的墨色刻度，外面套一圈画布色描边，让它从带子上跳出来。
 * 下面一行 12pt 的时刻标签，最后一个「现在」用 700 墨色。</p>
 */
public class TimelineRibbonView extends View {

    private final Palette palette;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint labelPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF rect = new RectF();
    private final List<long[]> spans = new ArrayList<>();
    private final String[] labels = new String[5];
    private final SimpleDateFormat clock = new SimpleDateFormat("HH:mm", Locale.getDefault());
    private long startMs;
    private long endMs = 1L;
    private int surfaceColor;

    public TimelineRibbonView(Context context, Palette palette) {
        super(context);
        this.palette = palette;
        this.surfaceColor = palette.canvas;
        paint.setDither(true);
        labelPaint.setDither(true);
        labelPaint.setTextSize(Ui.dp(context, 12));
        labelPaint.setTypeface(Ui.REGULAR);
    }

    /** 「现在」刻度外圈的颜色：应该等于图表所在面板的表面色，而不是画布色。 */
    public void setSurfaceColor(int color) {
        this.surfaceColor = color;
        invalidate();
    }

    /**
     * @param spans 每项是 {开始毫秒, 结束毫秒}，可超出窗口，绘制时会裁剪
     */
    public void setData(long startMs, long endMs, List<long[]> spans) {
        this.startMs = startMs;
        this.endMs = Math.max(startMs + 1L, endMs);
        this.spans.clear();
        if (spans != null) {
            this.spans.addAll(spans);
        }
        for (int i = 0; i < labels.length; i++) {
            labels[i] = i == labels.length - 1
                    ? "现在"
                    : clock.format(new Date(startMs + (this.endMs - startMs) * i / 4));
        }
        invalidate();
    }

    @Override
    protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
        setMeasuredDimension(MeasureSpec.getSize(widthMeasureSpec), Ui.dp(getContext(), 44));
    }

    @Override
    protected void onDraw(Canvas canvas) {
        int width = getWidth();
        float density = Ui.dp(getContext(), 1);
        float trackHeight = 16 * density;
        float radius = 8 * density;

        paint.setColor(palette.well);
        rect.set(0f, 0f, width, trackHeight);
        canvas.drawRoundRect(rect, radius, radius, paint);

        paint.setColor(palette.glow);
        double span = endMs - startMs;
        for (long[] item : spans) {
            float x1 = (float) ((item[0] - startMs) / span * width);
            float x2 = (float) ((item[1] - startMs) / span * width);
            x1 = Math.max(0f, Math.min(width, x1));
            x2 = Math.max(0f, Math.min(width, x2));
            if (x2 - x1 < 4 * density) {
                x2 = Math.min(width, x1 + 4 * density);
            }
            if (x2 <= x1) {
                continue;
            }
            rect.set(x1, 0f, x2, trackHeight);
            canvas.drawRoundRect(rect, 4 * density, 4 * density, paint);
        }

        // 「现在」刻度：先铺一圈画布色描边，再压墨色竖线。
        float tickWidth = 3 * density;
        float tickX = width - tickWidth / 2f - density;
        paint.setColor(surfaceColor);
        rect.set(tickX - 2.5f * density, -3 * density, tickX + 2.5f * density, trackHeight + 3 * density);
        canvas.drawRoundRect(rect, 3 * density, 3 * density, paint);
        paint.setColor(palette.ink);
        rect.set(tickX - tickWidth / 2f, -3 * density, tickX + tickWidth / 2f, trackHeight + 3 * density);
        canvas.drawRoundRect(rect, 1.5f * density, 1.5f * density, paint);

        float baseline = trackHeight + 20 * density;
        for (int i = 0; i < labels.length; i++) {
            boolean now = i == labels.length - 1;
            labelPaint.setColor(now ? palette.ink : palette.ink2);
            labelPaint.setTypeface(now ? Ui.MEDIUM : Ui.REGULAR);
            float x = width * i / 4f;
            if (i == 0) {
                labelPaint.setTextAlign(Paint.Align.LEFT);
            } else if (i == labels.length - 1) {
                labelPaint.setTextAlign(Paint.Align.RIGHT);
            } else {
                labelPaint.setTextAlign(Paint.Align.CENTER);
            }
            canvas.drawText(labels[i], x, baseline, labelPaint);
        }
    }
}
