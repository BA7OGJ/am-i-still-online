package com.ciallo.status_online.ui;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.BitmapShader;
import android.net.Uri;
import android.util.Log;

import com.ciallo.status_online.data.Prefs;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;

/**
 * 背景（backdrop）的公开接口。
 *
 * <p>界面的"底"由这里决定，玻璃面板永远画在它上面 —— 所以换背景只换底，
 * 不影响设计令牌与控件结构。三种来源：</p>
 *
 * <ul>
 *   <li>{@link #KIND_ATMOSPHERE}：默认氛围（画布 + 薄雾 + 一处暖光），跟随配色主题；</li>
 *   <li>{@link #KIND_PHOTO}：用户从相册选的图（拷进 filesDir，最多缩到 1600px，加一层轻微压暗保证可读性）；</li>
 *   <li>{@link #KIND_SOLID}：纯色（提供几个与主题协调的预设）。</li>
 * </ul>
 *
 * <p>程序里换背景的用法：{@code Backdrop.setKind(context, Backdrop.KIND_SOLID)}、
 * {@code Backdrop.setPhoto(context, uri)}、{@code Backdrop.reset(context)}，
 * 然后让界面重建（{@code activity.recreate()}）。</p>
 */
public final class Backdrop {

    private static final String TAG = "Backdrop";

    public static final String KIND_ATMOSPHERE = "atmosphere";
    public static final String KIND_PHOTO = "photo";
    public static final String KIND_SOLID = "solid";

    /** 纯色预设：id → ARGB。与主题令牌同族的低饱和色，玻璃面板放上去仍然读得清。 */
    public static final String[] SOLID_IDS = {"slate", "mist", "sand", "ink"};
    public static final String[] SOLID_NAMES = {"页岩灰", "雾蓝", "暖沙", "墨黑"};
    public static final int[] SOLID_COLORS = {0xFFE7E7E4, 0xFFDDE7EE, 0xFFF1EADF, 0xFF121216};

    private static Bitmap cachedPhoto;
    private static String cachedPhotoName;

    private Backdrop() {
    }

    // ---------------------------------------------------------------- 设置

    public static void setKind(Context context, String kind) {
        new Prefs(context).setBackdropKind(kind);
    }

    public static void setSolid(Context context, String solidId) {
        Prefs prefs = new Prefs(context);
        prefs.setBackdropKind(KIND_SOLID);
        prefs.setBackdropSolid(solidId);
    }

    /** 存图并切到图片背景。图片会被缩到最长边 1600px 保存，避免每次启动解码大图。 */
    public static boolean setPhoto(Context context, Uri uri) {
        File target = photoFile(context);
        try (InputStream input = context.getContentResolver().openInputStream(uri)) {
            if (input == null) {
                return false;
            }
            BitmapFactory.Options bounds = new BitmapFactory.Options();
            bounds.inJustDecodeBounds = true;
            BitmapFactory.decodeStream(input, null, bounds);
            // 重新打开一次（流只能读一遍）。
            try (InputStream second = context.getContentResolver().openInputStream(uri)) {
                if (second == null) {
                    return false;
                }
                BitmapFactory.Options options = new BitmapFactory.Options();
                options.inSampleSize = sampleSize(bounds.outWidth, bounds.outHeight, 1600);
                Bitmap bitmap = BitmapFactory.decodeStream(second, null, options);
                if (bitmap == null) {
                    return false;
                }
                try (FileOutputStream output = new FileOutputStream(target)) {
                    bitmap.compress(Bitmap.CompressFormat.JPEG, 88, output);
                }
                // 记下这张图偏亮还是偏暗：界面用哪套令牌要靠它，否则深色图上会"深字压深底"。
                new Prefs(context).setBackdropDark(isDarkBitmap(bitmap));
                bitmap.recycle();
            }
            cachedPhoto = null;
            new Prefs(context).setBackdropKind(KIND_PHOTO);
            new Prefs(context).setBackdropPhoto(target.getAbsolutePath());
            return true;
        } catch (Exception error) {
            Log.w(TAG, "保存背景图失败：" + error.getClass().getSimpleName());
            return false;
        }
    }

    public static void reset(Context context) {
        Prefs prefs = new Prefs(context);
        prefs.setBackdropKind(KIND_ATMOSPHERE);
        File file = photoFile(context);
        if (file.exists()) {
            //noinspection ResultOfMethodCallIgnored
            file.delete();
        }
        cachedPhoto = null;
        cachedPhotoName = null;
    }

    public static String kind(Context context) {
        return new Prefs(context).backdropKind();
    }

    public static String label(Context context) {
        Prefs prefs = new Prefs(context);
        String kind = prefs.backdropKind();
        if (KIND_PHOTO.equals(kind)) {
            return prefs.backdropPhoto().isEmpty() ? "自定义图片" : "自定义图片";
        }
        if (KIND_SOLID.equals(kind)) {
            String solid = prefs.backdropSolid();
            for (int i = 0; i < SOLID_IDS.length; i++) {
                if (SOLID_IDS[i].equals(solid)) {
                    return SOLID_NAMES[i];
                }
            }
            return "纯色";
        }
        return "默认氛围";
    }

    /** 一次读好的背景参数：绘制阶段只用它，不再碰 SharedPreferences / 文件。 */
    public static final class Spec {
        public final String kind;
        public final String solid;
        public final Bitmap photo;

        Spec(String kind, String solid, Bitmap photo) {
            this.kind = kind;
            this.solid = solid;
            this.photo = photo;
        }
    }

    public static Spec spec(Context context) {
        Prefs prefs = new Prefs(context);
        String kind = prefs.backdropKind();
        Bitmap photo = KIND_PHOTO.equals(kind) ? photo(context) : null;
        return new Spec(kind, prefs.backdropSolid(), photo);
    }

    // ---------------------------------------------------------------- 绘制

    /**
     * 画底。返回值表示"要不要继续叠默认氛围"：
     * 只有默认氛围这一档需要 AtmosphereView 接着画薄雾与暖光。
     */
    public static boolean draw(Canvas canvas, Palette palette, Spec spec, int width, int height) {
        String kind = spec == null ? KIND_ATMOSPHERE : spec.kind;
        Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
        if (KIND_PHOTO.equals(kind)) {
            Bitmap photo = spec.photo;
            if (photo != null) {
                // 居中裁切铺满（cover），不做拉伸变形。
                float scale = Math.max(width / (float) photo.getWidth(),
                        height / (float) photo.getHeight());
                float drawW = photo.getWidth() * scale;
                float drawH = photo.getHeight() * scale;
                Rect src = new Rect(0, 0, photo.getWidth(), photo.getHeight());
                RectF dst = new RectF((width - drawW) / 2f, (height - drawH) / 2f,
                        (width + drawW) / 2f, (height + drawH) / 2f);
                canvas.drawBitmap(photo, src, dst, paint);
                // 压暗一层：保证白玻璃面板上的字仍然可读（深色主题多压一点）。
                paint.setShader(null);
                paint.setColor(palette.dark ? 0x66000000 : 0x33000000);
                canvas.drawRect(0, 0, width, height, paint);
                return false;
            }
        } else if (KIND_SOLID.equals(kind)) {
            String solid = spec.solid;
            int color = palette.canvas;
            for (int i = 0; i < SOLID_IDS.length; i++) {
                if (SOLID_IDS[i].equals(solid)) {
                    color = SOLID_COLORS[i];
                    break;
                }
            }
            paint.setShader(null);
            paint.setColor(color);
            canvas.drawRect(0, 0, width, height, paint);
            return false;
        }
        canvas.drawColor(palette.canvas);
        return true;
    }

    /**
     * 当前背景是不是"深色底"。界面据此改用深色令牌 —— 否则用户选了墨黑或深色照片，
     * 文字会变成深色压深底，整屏读不出来。
     */
    public static boolean isDark(Context context) {
        Prefs prefs = new Prefs(context);
        String kind = prefs.backdropKind();
        if (KIND_SOLID.equals(kind)) {
            return "ink".equals(prefs.backdropSolid());
        }
        if (KIND_PHOTO.equals(kind)) {
            return prefs.backdropDark();
        }
        return false;
    }

    /** 缩到 16×16 求平均亮度；阈值 0.42 偏保守，宁可多用亮色令牌。 */
    private static boolean isDarkBitmap(Bitmap bitmap) {
        try {
            Bitmap small = Bitmap.createScaledBitmap(bitmap, 16, 16, true);
            long sum = 0;
            int count = 0;
            for (int y = 0; y < small.getHeight(); y++) {
                for (int x = 0; x < small.getWidth(); x++) {
                    int pixel = small.getPixel(x, y);
                    int r = (pixel >> 16) & 0xFF;
                    int g = (pixel >> 8) & 0xFF;
                    int b = pixel & 0xFF;
                    sum += (long) (0.2126 * r + 0.7152 * g + 0.0722 * b);
                    count++;
                }
            }
            boolean dark = count > 0 && (sum / (double) count) < 0.42 * 255;
            if (small != bitmap) {
                small.recycle();
            }
            return dark;
        } catch (RuntimeException error) {
            return false;
        }
    }

    // ---------------------------------------------------------------- 内部

    private static File photoFile(Context context) {
        return new File(context.getFilesDir(), "backdrop.jpg");
    }

    private static Bitmap photo(Context context) {
        File file = photoFile(context);
        if (!file.exists()) {
            return null;
        }
        String name = file.getName() + ":" + file.length();
        if (cachedPhoto != null && name.equals(cachedPhotoName)) {
            return cachedPhoto;
        }
        try {
            Bitmap bitmap = BitmapFactory.decodeFile(file.getAbsolutePath());
            cachedPhoto = bitmap;
            cachedPhotoName = name;
            return bitmap;
        } catch (Exception error) {
            Log.w(TAG, "解码背景图失败：" + error.getClass().getSimpleName());
            return null;
        }
    }

    private static int sampleSize(int width, int height, int target) {
        int size = 1;
        int longest = Math.max(width, height);
        while (longest / size > target) {
            size *= 2;
        }
        return size;
    }

    /** 供预览用：把位图变成着色器（暂未使用，保留给未来的模糊/叠加）。 */
    static Shader tile(Bitmap bitmap) {
        return new BitmapShader(bitmap, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
    }
}




