/** 主题：服务端下发的展示配置 + 内置预设。
 *
 * 安全约束：背景值只允许「受控渐变 / 十六进制或 rgb() 颜色 / http(s) 图片地址」，
 * 前端再校验一次，绝不允许任意 CSS/HTML 注入（docs/08 §4）。
 */

import type { BackgroundKind, PublicTheme } from "../api/types";

export interface ThemePreset {
  id: string;
  label: string;
  background: BackgroundKind;
  value: string;
}

export const PRESETS: readonly ThemePreset[] = [
  {
    id: "night",
    label: "夜空",
    background: "gradient",
    value: "linear-gradient(135deg, #0b0d12 0%, #141a2e 45%, #1c1430 100%)",
  },
  {
    id: "aurora",
    label: "极光",
    background: "gradient",
    value: "linear-gradient(160deg, #04121c 0%, #0b2a3a 50%, #123d3a 100%)",
  },
  {
    id: "dusk",
    label: "黄昏",
    background: "gradient",
    value: "linear-gradient(160deg, #1a0f1f 0%, #3a1d33 55%, #5a2e3a 100%)",
  },
  {
    id: "forest",
    label: "森林",
    background: "gradient",
    value: "linear-gradient(160deg, #06120c 0%, #0f2a1c 55%, #173b29 100%)",
  },
  { id: "plain", label: "纯黑", background: "color", value: "#07080b" },
];

const HEX_COLOR = /^#[0-9a-fA-F]{3,8}$/;
const GRADIENT = /^(?:linear|radial|conic)-gradient\([0-9a-zA-Z#%.,()\s-]+\)$/;
const RGB_HSL = /^(?:rgb|hsl)a?\([0-9a-zA-Z%.,\s]+\)$/;
const SAFE_URL = /^https?:\/\/[A-Za-z0-9._~:/?#[\]@!$&'()*+,;=%-]+$/;
const BACKGROUNDS: readonly BackgroundKind[] = ["gradient", "color", "image", "none"];

const DEFAULT_ACCENT = "#7c9cff";
const DEFAULT_ACCENT_2 = "#a78bfa";
const DEFAULT_GRADIENT = "linear-gradient(135deg, #0b0d12 0%, #141a2e 45%, #1c1430 100%)";

export function isHexColor(value: string): boolean {
  return HEX_COLOR.test(value);
}

export function isSafeBackground(value: string): boolean {
  return GRADIENT.test(value) || HEX_COLOR.test(value) || RGB_HSL.test(value) || SAFE_URL.test(value);
}

export function isSafeImageUrl(value: string): boolean {
  return SAFE_URL.test(value);
}

/** 丢弃服务端主题里任何不符合白名单的值（纵深防御）。 */
export function sanitizeTheme(theme: PublicTheme | undefined): PublicTheme {
  const safe: PublicTheme = {};
  if (theme === undefined) return safe;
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

export function applyTheme(theme: PublicTheme | undefined, root?: HTMLElement): void {
  const target = root ?? document.documentElement;
  const safe = sanitizeTheme(theme);
  const style = target.style;

  style.setProperty("--accent", safe.accent ?? DEFAULT_ACCENT);
  style.setProperty("--accent-2", safe.accent2 ?? DEFAULT_ACCENT_2);
  style.setProperty("--card-opacity", (safe.card_opacity ?? 0.58).toFixed(2));
  style.setProperty("--bg-overlay", `rgba(8, 10, 16, ${(safe.overlay ?? 0.55).toFixed(2)})`);
  applyBackground(safe.background ?? "gradient", safe.background_value, target);
}

/** 只覆盖背景相关变量，供访客预设使用（不覆盖服务端强调色等）。 */
export function applyBackground(
  kind: BackgroundKind,
  value: string | undefined,
  root?: HTMLElement,
): void {
  const target = root ?? document.documentElement;
  const style = target.style;
  if (kind === "none") {
    style.setProperty("--bg-image", "none");
    style.setProperty("--bg-color", "#0b0d12");
    return;
  }
  if (kind === "color" && value !== undefined) {
    style.setProperty("--bg-image", "none");
    style.setProperty("--bg-color", value);
    return;
  }
  if (kind === "image" && value !== undefined) {
    style.setProperty("--bg-image", `url("${value}")`);
    style.setProperty("--bg-color", "#0b0d12");
    return;
  }
  style.setProperty("--bg-image", value ?? DEFAULT_GRADIENT);
  style.setProperty("--bg-color", "#0b0d12");
}

export function applyPreset(preset: ThemePreset, root?: HTMLElement): void {
  applyBackground(preset.background, preset.value, root);
}

export function presetById(id: string | null): ThemePreset | null {
  if (id === null) return null;
  return PRESETS.find((preset) => preset.id === id) ?? null;
}
