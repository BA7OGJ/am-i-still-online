/** 主题：双色板（light / dark）+ 服务端下发主题 + 访客内置预设。
 *
 * 安全约束：背景值只允许「受控渐变 / 十六进制或 rgb() 颜色 / http(s) 图片地址」，
 * 前端再校验一次，绝不允许任意 CSS/HTML 注入（docs/08 §4）。
 *
 * 变量优先级（低 → 高，同一组 CSS 变量）：
 *   服务端 theme  <  访客预设（localStorage: presence:theme）  <  所有者 ui.custom_css
 * - 服务端 theme 与访客预设都写在 <html> 的内联样式上（后者覆盖前者，切换零闪烁）；
 * - `ui.custom_css` 由 lib/inject.ts 追加到 <head> 末尾，普通选择器/类名天然最后生效；
 * - 若要覆盖内联的 `--accent` 这类变量，所有者需在 custom_css 里写 `!important`
 *   （内联样式优先级高于作者样式表，这是浏览器的规则，不是这里的特例）。
 */

import type { BackgroundKind, PublicTheme, ThemeMode } from "../api/types";

export const THEME_MODES: readonly ThemeMode[] = ["light", "dark"];
/** 缺省浅色：服务端默认也是蓝粉白，首屏不会因为没拿到 mode 而闪深色。 */
export const DEFAULT_THEME_MODE: ThemeMode = "light";

export interface ModePalette {
  accent: string;
  accent2: string;
  /** `background: none / color / image` 时的底色。 */
  background_color: string;
  /** `background: gradient` 且服务端没给值时的回退渐变。 */
  background_gradient: string;
  /** `--card-opacity` 的缺省值（服务端下发时以服务端为准）。 */
  card_opacity: number;
  /** 背景图蒙层的基础 RGB（浅色用白、深色用近黑）。 */
  overlay_rgb: string;
  overlay_alpha: number;
  /** `html.has-bg-image::after` 用的整屏渐变蒙层。 */
  overlay_gradient: string;
}

/** 与 styles/tokens.css 的两套色板保持一致；改这里务必同步改 tokens.css。 */
export const MODE_PALETTE: Record<ThemeMode, ModePalette> = {
  light: {
    accent: "#4f7cf7",
    accent2: "#f48fb1",
    background_color: "#f7f9ff",
    background_gradient: "linear-gradient(160deg, #f7faff 0%, #fdf3f8 55%, #eef3ff 100%)",
    card_opacity: 0.92,
    overlay_rgb: "247, 249, 255",
    overlay_alpha: 0.55,
    overlay_gradient:
      "linear-gradient(180deg, rgba(255, 255, 255, 0.55), rgba(255, 255, 255, 0.78))",
  },
  dark: {
    accent: "#6ea8fe",
    accent2: "#8b8cf0",
    background_color: "#0b0d12",
    background_gradient: "linear-gradient(135deg, #0b0d12 0%, #141a2e 45%, #1c1430 100%)",
    card_opacity: 0.58,
    overlay_rgb: "8, 10, 16",
    overlay_alpha: 0.55,
    overlay_gradient: "linear-gradient(180deg, rgba(6, 8, 12, 0.35), rgba(6, 8, 12, 0.6))",
  },
};

/** 访客可选预设：白名单，只允许这些固定组合，不接受任意 CSS/URL。 */
export interface ThemePreset {
  id: string;
  name: string;
  mode: ThemeMode;
  accent: string;
  accent2: string;
  background: BackgroundKind;
  background_value: string;
}

export const PRESETS: readonly ThemePreset[] = [
  {
    // 与服务端默认值一致，是访客能主动选择的「蓝粉白」
    id: "sakura",
    name: "樱雪",
    mode: "light",
    accent: "#4f7cf7",
    accent2: "#f48fb1",
    background: "gradient",
    background_value: "linear-gradient(160deg, #f7faff 0%, #fdf3f8 55%, #eef3ff 100%)",
  },
  {
    id: "mist",
    name: "雾蓝",
    mode: "light",
    accent: "#2f6feb",
    accent2: "#9bb8ff",
    background: "gradient",
    background_value: "linear-gradient(160deg, #f2f6ff 0%, #e8efff 55%, #f7faff 100%)",
  },
  {
    id: "night",
    name: "深夜",
    mode: "dark",
    accent: "#6ea8fe",
    accent2: "#8b8cf0",
    background: "gradient",
    background_value: "linear-gradient(135deg, #0b0d12 0%, #141a2e 45%, #1c1430 100%)",
  },
  {
    id: "ink",
    name: "墨绿",
    mode: "dark",
    accent: "#34d399",
    accent2: "#5eead4",
    background: "gradient",
    background_value: "linear-gradient(160deg, #06120c 0%, #0f2a1c 55%, #173b29 100%)",
  },
];

const HEX_COLOR = /^#[0-9a-fA-F]{3,8}$/;
const GRADIENT = /^(?:linear|radial|conic)-gradient\([0-9a-zA-Z#%.,()\s-]+\)$/;
const RGB_HSL = /^(?:rgb|hsl)a?\([0-9a-zA-Z%.,\s]+\)$/;
const SAFE_URL = /^https?:\/\/[A-Za-z0-9._~:/?#[\]@!$&'()*+,;=%-]+$/;
const BACKGROUNDS: readonly BackgroundKind[] = ["gradient", "color", "image", "none"];

/** 浅色下白色蒙层的不透明度下限：保证背景图上文字仍然可读。 */
const LIGHT_OVERLAY_FLOOR = 0.55;
const LIGHT_OVERLAY_CEIL = 0.95;

export function isHexColor(value: string): boolean {
  return HEX_COLOR.test(value);
}

export function isSafeBackground(value: string): boolean {
  return GRADIENT.test(value) || HEX_COLOR.test(value) || RGB_HSL.test(value) || SAFE_URL.test(value);
}

export function isSafeImageUrl(value: string): boolean {
  return SAFE_URL.test(value);
}

export function isThemeMode(value: unknown): value is ThemeMode {
  return value === "light" || value === "dark";
}

/** 服务端主题的 mode 优先；缺失/非法时回退浅色。 */
export function modeOf(theme: PublicTheme | undefined): ThemeMode {
  return isThemeMode(theme?.mode) ? theme.mode : DEFAULT_THEME_MODE;
}

/** 丢弃服务端主题里任何不符合白名单的值（纵深防御）。 */
export function sanitizeTheme(theme: PublicTheme | undefined): PublicTheme {
  const safe: PublicTheme = {};
  if (theme === undefined) return safe;
  if (isThemeMode(theme.mode)) safe.mode = theme.mode;
  if (typeof theme.accent === "string" && isHexColor(theme.accent)) safe.accent = theme.accent;
  if (typeof theme.accent2 === "string" && isHexColor(theme.accent2)) safe.accent2 = theme.accent2;
  if (
    typeof theme.background === "string" &&
    (BACKGROUNDS as readonly string[]).includes(theme.background)
  ) {
    safe.background = theme.background as BackgroundKind;
  }
  if (typeof theme.background_value === "string" && isSafeBackground(theme.background_value)) {
    safe.background_value = theme.background_value;
  }
  if (
    typeof theme.overlay === "number" &&
    Number.isFinite(theme.overlay) &&
    theme.overlay >= 0 &&
    theme.overlay <= 1
  ) {
    safe.overlay = theme.overlay;
  }
  if (
    typeof theme.card_opacity === "number" &&
    Number.isFinite(theme.card_opacity) &&
    theme.card_opacity >= 0 &&
    theme.card_opacity <= 1
  ) {
    safe.card_opacity = theme.card_opacity;
  }
  return safe;
}

/** 背景图蒙层颜色：浅色用白色蒙层（有下限），深色沿用原来的暗化。 */
export function overlayColorFor(mode: ThemeMode, overlay: number | undefined): string {
  const palette = MODE_PALETTE[mode];
  if (mode === "light") {
    const alpha = Math.min(
      LIGHT_OVERLAY_CEIL,
      Math.max(LIGHT_OVERLAY_FLOOR, overlay ?? palette.overlay_alpha),
    );
    return `rgba(${palette.overlay_rgb}, ${alpha.toFixed(2)})`;
  }
  return `rgba(${palette.overlay_rgb}, ${(overlay ?? palette.overlay_alpha).toFixed(2)})`;
}

/** 写入整套主题变量，并把 `data-theme` 打到根元素上；返回最终生效的 mode。
 *
 * `modeOverride` 供访客预设使用：预设自带 mode 时，基础色板跟着预设走。
 */
export function applyTheme(
  theme: PublicTheme | undefined,
  root?: HTMLElement,
  modeOverride?: ThemeMode,
): ThemeMode {
  const target = root ?? document.documentElement;
  const safe = sanitizeTheme(theme);
  const mode = modeOverride ?? safe.mode ?? DEFAULT_THEME_MODE;
  const palette = MODE_PALETTE[mode];

  target.setAttribute("data-theme", mode);
  const style = target.style;
  style.setProperty("--accent", safe.accent ?? palette.accent);
  style.setProperty("--accent-2", safe.accent2 ?? palette.accent2);
  style.setProperty("--card-opacity", (safe.card_opacity ?? palette.card_opacity).toFixed(2));
  style.setProperty("--bg-overlay", overlayColorFor(mode, safe.overlay));
  applyBackground(safe.background ?? "gradient", safe.background_value, target, mode);
  return mode;
}

/** 只覆盖背景相关变量（颜色随 mode 走，保证浅色下不会写成近黑底）。 */
export function applyBackground(
  kind: BackgroundKind,
  value: string | undefined,
  root?: HTMLElement,
  mode: ThemeMode = DEFAULT_THEME_MODE,
): void {
  const target = root ?? document.documentElement;
  const style = target.style;
  const palette = MODE_PALETTE[mode];
  if (kind === "none") {
    style.setProperty("--bg-image", "none");
    style.setProperty("--bg-color", palette.background_color);
    return;
  }
  if (kind === "color" && value !== undefined) {
    style.setProperty("--bg-image", "none");
    style.setProperty("--bg-color", value);
    return;
  }
  if (kind === "image" && value !== undefined) {
    style.setProperty("--bg-image", `url("${value}")`);
    style.setProperty("--bg-color", palette.background_color);
    return;
  }
  style.setProperty("--bg-image", value ?? palette.background_gradient);
  style.setProperty("--bg-color", palette.background_color);
}

/** 应用访客预设：覆盖强调色与背景，并把基础色板切到预设的 mode。 */
export function applyPreset(preset: ThemePreset, root?: HTMLElement): void {
  const target = root ?? document.documentElement;
  target.setAttribute("data-theme", preset.mode);
  const style = target.style;
  style.setProperty("--accent", preset.accent);
  style.setProperty("--accent-2", preset.accent2);
  applyBackground(preset.background, preset.background_value, target, preset.mode);
}

export function presetById(id: string | null): ThemePreset | null {
  if (id === null) return null;
  return PRESETS.find((preset) => preset.id === id) ?? null;
}
