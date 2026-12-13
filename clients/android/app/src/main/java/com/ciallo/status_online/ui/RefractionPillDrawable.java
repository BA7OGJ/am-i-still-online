package com.ciallo.status_online.ui;

import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.RadialGradient;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;

import androidx.annotation.NonNull;

/**
 * 标签栏选中项的「玻璃透镜」。
 *
 * <p>Android 没有 {@code backdrop-filter}，拿不到后方模糊，所以折射是**按光学结构画出来**的。
 * 一块压在亮玻璃上的透镜，眼睛认的是这五样东西，缺一样就退化成「一块灰底」或「一块白片」：</p>
 *
 * <ol>
 *   <li><b>对角受光</b>：镜体从左上受光面向右下略暗过渡（不是纯竖向，竖向看起来像渐变条）；</li>
 *   <li><b>左上亮月牙</b>：点光源在曲面上的反射像，中心打到纯白；</li>
 *   <li><b>右下暖色焦散</b>：光穿过透镜在另一侧汇聚 —— 用设计稿的 glow 色，它本来就是「光」；</li>
 *   <li><b>上缘折射亮线</b>：光程最短的一圈，最亮；</li>
 *   <li><b>下缘弯折暗弧</b>：光在底边被折走，收暗，给透镜厚度。</li>
 * </ol>
 *
 * <p>镜体整体比栏体**暗一档**（约 246 对 254）：玻璃压在亮底上就是面上偏暗、边上极亮，
 * 这个落差才是「玻璃」的来源。切换标签时 {@link #setSweep(float)} 让亮月牙横穿一次，
 * 与胶囊滑动的 250ms 同步。</p>
 *
 * <p>配色只用墨色与白色两档，外加设计稿的 glow 光；不引入第二个色相。</p>
 */
public final class RefractionPillDrawable extends Drawable {

    private final Paint lensPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint crescentPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint causticPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint rimPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint bendPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path();
    private final Path innerPath = new Path();
    private final RectF rect = new RectF();
    private final RectF innerRect = new RectF();

    private final float radiusPx;
    private final boolean dark;
    private final int mist;
    private final int glow;
    private final float density;

    /** 0 = 亮月牙在左侧静止，1 = 已扫到右侧；-1 表示不画扫光。 */
    private float sweep = -1f;

    public RefractionPillDrawable(Palette palette, float radiusPx, float density) {
        this.radiusPx = radiusPx;
        this.dark = palette.dark;
        this.mist = palette.mist;
        this.glow = palette.glow;
        this.density = density;
        lensPaint.setDither(true);
        crescentPaint.setDither(true);
        causticPaint.setDither(true);
        bendPaint.setDither(true);
        rimPaint.setStyle(Paint.Style.STROKE);
        bendPaint.setStyle(Paint.Style.STROKE);
    }

    public void setSweep(float value) {
        this.sweep = value;
        invalidateSelf();
    }

    @Override
    public void draw(@NonNull Canvas canvas) {
        Rect bounds = getBounds();
        if (bounds.isEmpty()) {
            return;
        }
        float inset = Math.max(1f, density * 0.5f);
        rect.set(bounds.left + inset, bounds.top + inset, bounds.right - inset, bounds.bottom - inset);
        path.reset();
        path.addRoundRect(rect, radiusPx, radiusPx, Path.Direction.CW);

        drawLensBody(canvas);
        drawCaustic(canvas);
        drawCrescent(canvas);
        drawRefractedEdges(canvas);
        drawOuterRim(canvas);
    }

    /**
     * ① 镜体：竖向渐变 —— 顶端受光、底端收暗，中段透出一点冷雾。
     *
     * <p>用竖向而不是对角：透镜里只有一枚图标和两个字，对角渐变会让大部分面积落在同一档，
     * 整块反而变平、看不出是「一块玻璃」。竖向的每一行亮度都不同，才有厚度。</p>
     *
     * <p>幅度参照设计稿原来的选中药丸（well #ECECE9 ≈ 236，比栏体暗 18 级）：
     * 这里取 236~253 的同一条区间，既保留「选中」的辨识度，又靠高光与焦散把它变成玻璃。</p>
     */
    private void drawLensBody(Canvas canvas) {
        int top;
        int middle;
        int bottom;
        if (dark) {
            // 深色里玻璃是「比背景略亮的半透明面」，不是发光体：整体压到 8~14% 白。
            top = 0x24FFFFFF;
            middle = 0x14FFFFFF;
            bottom = 0x08FFFFFF;
        } else {
            top = 0x1AFFFFFF;
            middle = alpha(mist, 0.16f);
            bottom = alpha(0x111113, 0.07f);
        }
        lensPaint.setShader(new LinearGradient(rect.left, rect.top, rect.left, rect.bottom,
                new int[] {top, middle, bottom},
                new float[] {0f, 0.46f, 1f}, Shader.TileMode.CLAMP));
        canvas.drawPath(path, lensPaint);
    }

    /** ③ 右下暖色焦散：光穿过透镜后在另一侧汇聚，这一步让「玻璃」区别于「白色圆角块」。 */
    private void drawCaustic(Canvas canvas) {
        float cx = rect.left + rect.width() * 0.70f;
        float cy = rect.top + rect.height() * 0.80f;
        float radius = Math.max(rect.width() * 0.46f, density * 26f);
        // 焦散要「看得出来但不发黄」：R-B 控制在 3~10，再多整块就像沾了茶渍。
        float strength = dark ? 0.09f : 0.14f;
        causticPaint.setShader(new RadialGradient(cx, cy, radius,
                new int[] {alpha(glow, strength), alpha(glow, strength * 0.4f), alpha(glow, 0f)},
                new float[] {0f, 0.45f, 1f}, Shader.TileMode.CLAMP));
        int save = canvas.save();
        canvas.clipPath(path);
        canvas.drawCircle(cx, cy, radius, causticPaint);
        canvas.restoreToCount(save);
    }

    /** ② 左上亮月牙：点光源的反射像；扫光时它横向移动。 */
    private void drawCrescent(Canvas canvas) {
        float travel = sweep < 0f ? 0f : (sweep - 0.5f) * rect.width() * 0.40f;
        float cx = rect.left + rect.width() * 0.32f + travel;
        float cy = rect.top + rect.height() * 0.22f;
        float radius = Math.max(rect.width() * 0.40f, density * 24f);
        // 深色里反射像要很克制：0.10 的晕 + 0.12 的核，再亮就变成一团白斑。
        float strength = dark ? 0.10f : 0.92f;
        crescentPaint.setShader(new RadialGradient(cx, cy, radius,
                new int[] {alpha(0xFFFFFFFF, strength), alpha(0xFFFFFFFF, strength * 0.28f),
                        alpha(0xFFFFFFFF, 0f)},
                new float[] {0f, 0.36f, 1f}, Shader.TileMode.CLAMP));
        int save = canvas.save();
        canvas.clipPath(path);
        canvas.drawCircle(cx, cy, radius, crescentPaint);
        // 中心最亮的一小枚核：反射像是「点」，不是均匀的雾。
        crescentPaint.setShader(new RadialGradient(cx, cy, radius * 0.40f,
                new int[] {alpha(0xFFFFFFFF, dark ? 0.12f : 1f), alpha(0xFFFFFFFF, 0f)},
                new float[] {0f, 1f}, Shader.TileMode.CLAMP));
        canvas.drawCircle(cx, cy, radius * 0.40f, crescentPaint);
        canvas.restoreToCount(save);
    }

    /**
     * ④⑤ 上缘亮线 + 下缘暗弧。
     *
     * <p>只作用在边缘：透镜里放了图标和文字，任何覆盖 1/4 高度的阴影都会糊到字上，
     * 所以这里是 1.5dp 描边 + 长距离淡出，而不是一块渐变矩形。</p>
     */
    private void drawRefractedEdges(Canvas canvas) {
        float shine = Math.max(1f, density * 1.1f);
        innerRect.set(rect.left + shine * 0.5f, rect.top + shine * 0.5f,
                rect.right - shine * 0.5f, rect.bottom - shine * 0.5f);
        innerPath.reset();
        innerPath.addRoundRect(innerRect, radiusPx - shine * 0.5f, radiusPx - shine * 0.5f,
                Path.Direction.CW);

        int save = canvas.save();
        canvas.clipPath(path);

        rimPaint.setStrokeWidth(shine);
        int edgeLight = dark ? 0x3DFFFFFF : 0xFFFFFFFF;
        rimPaint.setShader(new LinearGradient(innerRect.left, innerRect.top,
                innerRect.left, innerRect.bottom,
                new int[] {edgeLight, edgeLight, alpha(0xFFFFFFFF, 0f)},
                new float[] {0f, 0.26f, 0.60f}, Shader.TileMode.CLAMP));
        canvas.drawPath(innerPath, rimPaint);

        bendPaint.setStrokeWidth(Math.max(1.5f, density * 1.3f));
        // 浅色靠"压暗"表示光被折走；深色背景已经够暗，压暗看不出来，改用极淡的画布色收边 = 厚度。
        int bend = dark ? alpha(0x0B0B0D, 0.30f) : 0x16111113;
        bendPaint.setShader(new LinearGradient(innerRect.left, innerRect.bottom,
                innerRect.left, innerRect.top,
                new int[] {bend, alpha(bend, 0.45f), alpha(bend, 0f)},
                new float[] {0f, 0.22f, 0.60f}, Shader.TileMode.CLAMP));
        canvas.drawPath(innerPath, bendPaint);

        canvas.restoreToCount(save);
    }

    /** ⑤ 外圈：上缘弱、下缘强 —— 底部是光被聚回来的地方（焦散），比顶边更亮才像透镜。 */
    private void drawOuterRim(Canvas canvas) {
        int top = dark ? 0x2EFFFFFF : 0x99FFFFFF;
        int bottom = dark ? 0x40FFFFFF : 0xE6FFFFFF;
        rimPaint.setStrokeWidth(Math.max(1f, density * 0.6f));
        rimPaint.setShader(new LinearGradient(rect.left, rect.top, rect.left, rect.bottom,
                top, bottom, Shader.TileMode.CLAMP));
        canvas.drawPath(path, rimPaint);
    }

    private static int alpha(int color, float value) {
        float clamped = Math.max(0f, Math.min(1f, value));
        return (color & 0x00FFFFFF) | (Math.round(clamped * 255f) << 24);
    }

    @Override
    protected void onBoundsChange(@NonNull Rect bounds) {
        super.onBoundsChange(bounds);
        invalidateSelf();
    }

    @Override
    public void setAlpha(int alpha) {
        lensPaint.setAlpha(alpha);
        crescentPaint.setAlpha(alpha);
        causticPaint.setAlpha(alpha);
        invalidateSelf();
    }

    @Override
    public void setColorFilter(ColorFilter colorFilter) {
        lensPaint.setColorFilter(colorFilter);
        invalidateSelf();
    }

    @Override
    public int getOpacity() {
        return PixelFormat.TRANSLUCENT;
    }
}
