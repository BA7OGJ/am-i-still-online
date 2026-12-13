package com.ciallo.status_online.ui;

import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;

import androidx.annotation.NonNull;

/**
 * 玻璃面板的绘制：半透明填充 + 0.5pt 上亮下暗的描边（design prompt §4 Glass Panel）。
 *
 * <p>不画阴影：阴影交给 {@code View#setElevation} 的系统实时阴影，
 * 这样滚动时不会反复重绘软阴影，也不会在列表里叠出脏边。</p>
 */
public final class GlassDrawable extends Drawable {

    private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint rimPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path();
    private final RectF rect = new RectF();
    private final float[] radii;
    private final int rimTop;
    private final int rimBottom;
    private LinearGradient rimShader;

    public GlassDrawable(int fillColor, int rimTop, int rimBottom, float radiusPx) {
        this(fillColor, rimTop, rimBottom, new float[] {
                radiusPx, radiusPx, radiusPx, radiusPx,
                radiusPx, radiusPx, radiusPx, radiusPx
        });
    }

    /**
     * @param radii 8 个圆角半径，顺序同 {@link Path#addRoundRect(RectF, float[], Path.Direction)}
     */
    public GlassDrawable(int fillColor, int rimTop, int rimBottom, float[] radii) {
        this.rimTop = rimTop;
        this.rimBottom = rimBottom;
        this.radii = radii;
        fillPaint.setStyle(Paint.Style.FILL);
        fillPaint.setColor(fillColor);
        fillPaint.setDither(true);
        rimPaint.setStyle(Paint.Style.STROKE);
        rimPaint.setStrokeWidth(1f);
        rimPaint.setDither(true);
    }

    @Override
    public void draw(@NonNull Canvas canvas) {
        Rect bounds = getBounds();
        if (bounds.isEmpty()) {
            return;
        }
        float inset = 0.5f;
        rect.set(bounds.left + inset, bounds.top + inset, bounds.right - inset, bounds.bottom - inset);
        path.reset();
        path.addRoundRect(rect, radii, Path.Direction.CW);
        canvas.drawPath(path, fillPaint);
        if (rimShader != null) {
            rimPaint.setShader(rimShader);
            canvas.drawPath(path, rimPaint);
        }
    }

    @Override
    protected void onBoundsChange(@NonNull Rect bounds) {
        super.onBoundsChange(bounds);
        rimShader = new LinearGradient(
                0f, bounds.top, 0f, bounds.bottom,
                rimTop, rimBottom, Shader.TileMode.CLAMP);
    }

    @Override
    public void setAlpha(int alpha) {
        fillPaint.setAlpha(alpha);
        rimPaint.setAlpha(alpha);
        invalidateSelf();
    }

    @Override
    public void setColorFilter(ColorFilter colorFilter) {
        fillPaint.setColorFilter(colorFilter);
        invalidateSelf();
    }

    @Override
    public int getOpacity() {
        return PixelFormat.TRANSLUCENT;
    }
}
