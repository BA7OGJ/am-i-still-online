package com.ciallo.status_online.ui;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.Shader;
import android.util.AttributeSet;
import android.view.View;

/**
 * 氛围背景（design prompt §4 Atmosphere Backdrop）。
 *
 * <ul>
 *   <li>{@link #QUIET}：列表 / 图表 / 设置页。暖白画布 + 顶部 330pt 冷雾 + 右上角一团暖光。</li>
 *   <li>{@link #SCENIC}：首页 / 详情页。顶部 580pt 由冷雾过渡到暖白，再往下一团更浓的暖光，
 *       光心有一枚 30pt 奶油色圆片。</li>
 * </ul>
 *
 * <p>只有渐变，没有图片、没有纹理：这是这个设计语言的硬规则。</p>
 */
public class AtmosphereView extends View {

    public static final int QUIET = 0;
    public static final int SCENIC = 1;

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF rect = new RectF();
    private final int mode;
    private final Palette palette;
    private Shader topShader;
    private Shader glowShader;
    private Shader creamShader;
    /** 背景参数只在构造/首次绘制时读一次，绘制阶段不再碰磁盘与 SharedPreferences。 */
    private Backdrop.Spec backdrop;

    public AtmosphereView(Context context, Palette palette, int mode) {
        super(context);
        this.palette = palette;
        this.mode = mode;
        paint.setDither(true);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
    }

    public AtmosphereView(Context context, AttributeSet attrs) {
        this(context, Palette.of(context), QUIET);
    }

    @Override
    protected void onSizeChanged(int w, int h, int oldw, int oldh) {
        super.onSizeChanged(w, h, oldw, oldh);
        buildShaders(w, h);
    }

    private void buildShaders(int w, int h) {
        float density = getResources().getDisplayMetrics().density;
        if (mode == QUIET) {
            float mistHeight = 330f * density;
            topShader = new LinearGradient(0f, 0f, 0f, mistHeight,
                    new int[] {palette.alpha(palette.mist, palette.dark ? 0.75f : 0.90f),
                            palette.alpha(palette.mist, 0f)},
                    new float[] {0f, 1f}, Shader.TileMode.CLAMP);
            float cx = w * 0.92f;
            float cy = 85f * density;
            float radius = 250f * density;
            float strength = palette.dark ? 0.20f : 0.34f;
            glowShader = new RadialGradient(cx, cy, radius,
                    new int[] {palette.alpha(palette.glow, strength), palette.alpha(palette.glow, 0f)},
                    new float[] {0f, 1f}, Shader.TileMode.CLAMP);
        } else {
            float scenicHeight = 580f * density;
            topShader = new LinearGradient(0f, 0f, 0f, scenicHeight,
                    new int[] {palette.mist, palette.scenicMid, palette.canvas, palette.canvas},
                    new float[] {0f, 0.56f, 0.82f, 1f}, Shader.TileMode.CLAMP);
            float cx = w * 0.80f;
            float cy = 175f * density;
            float radius = w * 0.5f;
            float strength = palette.dark ? 0.30f : 0.55f;
            glowShader = new RadialGradient(cx, cy, radius,
                    new int[] {
                            palette.alpha(palette.glow, strength),
                            palette.alpha(palette.glow, strength * 0.29f),
                            palette.alpha(palette.glow, 0f)
                    },
                    new float[] {0f, 0.33f, 1f}, Shader.TileMode.CLAMP);
            // 光心那枚 30pt 奶油圆片：预先建好径向渐变，避免在 onDraw 里分配对象。
            creamShader = new RadialGradient(cx, cy, 30f * density,
                    new int[] {palette.cream, palette.cream, palette.alpha(palette.cream, 0f)},
                    new float[] {0f, 0.7f, 1f}, Shader.TileMode.CLAMP);
        }
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        float w = getWidth();
        float h = getHeight();
        // 底由 Backdrop 决定：默认氛围 / 纯色 / 自定义图片。返回 false 表示底已经画满，
        // 不再叠薄雾与暖光（否则会把用户选的图糊掉）。
        if (backdrop == null) {
            backdrop = Backdrop.spec(getContext());
        }
        boolean atmosphere = Backdrop.draw(canvas, palette, backdrop, (int) w, (int) h);
        if (!atmosphere) {
            return;
        }

        if (topShader != null) {
            paint.setShader(topShader);
            rect.set(0f, 0f, w, mode == QUIET ? 330f * getResources().getDisplayMetrics().density
                    : 580f * getResources().getDisplayMetrics().density);
            canvas.drawRect(rect, paint);
        }

        if (glowShader != null) {
            float density = getResources().getDisplayMetrics().density;
            float cx = mode == QUIET ? w * 0.92f : w * 0.80f;
            float cy = (mode == QUIET ? 85f : 175f) * density;
            paint.setShader(glowShader);
            canvas.drawCircle(cx, cy, mode == QUIET ? 250f * density : w * 0.5f, paint);
            if (mode == SCENIC && creamShader != null) {
                paint.setShader(creamShader);
                canvas.drawCircle(cx, cy, 30f * density, paint);
            }
        }
        paint.setShader(null);
    }
}






