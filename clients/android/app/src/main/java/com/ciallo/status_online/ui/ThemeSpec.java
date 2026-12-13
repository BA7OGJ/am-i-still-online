package com.ciallo.status_online.ui;

/**
 * 三套配色方案的设计令牌。
 *
 * <p>设计稿里「一个色调」是硬规则 —— 这里不是给界面加色相，而是换一套**整套**令牌：
 * 画布、玻璃、墨色、唯一色调、氛围色一起换，换完仍然是「一份色调 + 两个灰阶」的结构。</p>
 *
 * <ul>
 *   <li>{@link #AMBER}：暖白画布 + 琥珀（设计稿原版，跟随系统深浅）；</li>
 *   <li>{@link #MIDNIGHT}：近黑画布 + 琥珀（永远深色，适合夜间/OLED）；</li>
 *   <li>{@link #BLUE_PINK}：冷白画布 + 蓝（tint）+ 粉（glow），来自公开页的「蓝粉白」主题。</li>
 * </ul>
 *
 * <p>每个主题都提供浅色与深色两套；{@code forceDark} 的主题两套相同。</p>
 */
public final class ThemeSpec {

    public static final String AMBER = "amber";
    public static final String MIDNIGHT = "midnight";
    public static final String BLUE_PINK = "bluepink";

    /** 设置页展示顺序与名称。 */
    public static final String[] IDS = {AMBER, MIDNIGHT, BLUE_PINK};
    public static final String[] NAMES = {"琥珀", "暗黑", "蓝粉白"};

    public final String id;
    public final String name;
    /** true 表示不看系统深浅，固定用 dark 那套。 */
    public final boolean forceDark;

    public final int canvasLight;
    public final int canvasDark;
    public final int wellLight;
    public final int wellDark;
    public final int hairlineLight;
    public final int hairlineDark;
    public final int inkLight;
    public final int inkDark;
    public final int ink2Light;
    public final int ink2Dark;
    public final int ink3Light;
    public final int ink3Dark;
    public final int tintLight;
    public final int tintDark;
    public final int glowLight;
    public final int glowDark;
    public final int mistLight;
    public final int mistDark;
    public final int scenicMidLight;
    public final int scenicMidDark;
    public final int creamLight;
    public final int creamDark;

    /** 需要读资源里的默认值（琥珀主题要用 values/values-night 里的那份）。 */
    public final boolean fromResources;

    private ThemeSpec(String id, String name, boolean forceDark, boolean fromResources,
                      int canvasLight, int canvasDark, int wellLight, int wellDark,
                      int hairlineLight, int hairlineDark, int inkLight, int inkDark,
                      int ink2Light, int ink2Dark, int ink3Light, int ink3Dark,
                      int tintLight, int tintDark, int glowLight, int glowDark,
                      int mistLight, int mistDark, int scenicMidLight, int scenicMidDark,
                      int creamLight, int creamDark) {
        this.id = id;
        this.name = name;
        this.forceDark = forceDark;
        this.fromResources = fromResources;
        this.canvasLight = canvasLight;
        this.canvasDark = canvasDark;
        this.wellLight = wellLight;
        this.wellDark = wellDark;
        this.hairlineLight = hairlineLight;
        this.hairlineDark = hairlineDark;
        this.inkLight = inkLight;
        this.inkDark = inkDark;
        this.ink2Light = ink2Light;
        this.ink2Dark = ink2Dark;
        this.ink3Light = ink3Light;
        this.ink3Dark = ink3Dark;
        this.tintLight = tintLight;
        this.tintDark = tintDark;
        this.glowLight = glowLight;
        this.glowDark = glowDark;
        this.mistLight = mistLight;
        this.mistDark = mistDark;
        this.scenicMidLight = scenicMidLight;
        this.scenicMidDark = scenicMidDark;
        this.creamLight = creamLight;
        this.creamDark = creamDark;
    }

    /** 设计稿原版：从 res/values 与 res/values-night 读。 */
    private static final ThemeSpec AMBER_SPEC = new ThemeSpec(
            AMBER, NAMES[0], false, true,
            0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0);

    /** 近黑 + 琥珀：canvas 比设计稿的深色再暗一点，让 OLED 上整块更「沉」。 */
    private static final ThemeSpec MIDNIGHT_SPEC = new ThemeSpec(
            MIDNIGHT, NAMES[1], true, false,
            0xFF0B0B0D, 0xFF0B0B0D,
            0xFF2A2A2E, 0xFF2A2A2E,
            0xFF303034, 0xFF303034,
            0xFFF5F5F7, 0xFFF5F5F7,
            0xFF98989F, 0xFF98989F,
            0xFF4A4A50, 0xFF4A4A50,
            0xFFE9B45C, 0xFFE9B45C,
            0xFFF3CB84, 0xFFF3CB84,
            0xFF141A20, 0xFF141A20,
            0xFF1A1C20, 0xFF1A1C20,
            0xFF2A2620, 0xFF2A2620);

    /** 蓝粉白：冷白画布，蓝做 tint、粉做 glow（公开页默认主题那套色）。 */
    private static final ThemeSpec BLUE_PINK_SPEC = new ThemeSpec(
            BLUE_PINK, NAMES[2], false, false,
            0xFFF7FAFF, 0xFF0B0B12,
            0xFFE8EFFA, 0xFF24242E,
            0xFFD8E2F0, 0xFF303040,
            0xFF111318, 0xFFF5F6FA,
            0xFF5D6779, 0xFF9AA1B2,
            0xFFB4BCCC, 0xFF4A5060,
            0xFF3D6BD6, 0xFF7EA2FF,
            0xFFF48FB1, 0xFFF49BC0,
            0xFFE4EEFB, 0xFF121826,
            0xFFF0F6FF, 0xFF171C28,
            0xFFFFF5F9, 0xFF241D24);

    public static ThemeSpec byId(String id) {
        if (MIDNIGHT.equals(id)) {
            return MIDNIGHT_SPEC;
        }
        if (BLUE_PINK.equals(id)) {
            return BLUE_PINK_SPEC;
        }
        return AMBER_SPEC;
    }

    /** 该主题在这种系统外观下实际用哪一套。 */
    public boolean useDark(boolean systemNight) {
        return forceDark || systemNight;
    }
}

