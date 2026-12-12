/**
 * 主题设置（`settings.theme`）的共享定义与纯函数。
 *
 * 「界面」页的配色卡与「设置」页的主题卡都改同一组键，所以草稿归一、整组 payload
 * 和模式/预设常量都放在这里，避免两边算出不一样的 body（漏 `mode` 会让主题被整组覆盖掉）。
 */

import type { ThemeMode } from "./api";

/** 背景类型白名单（与后端一致）。 */
export const THEME_BACKGROUND_KINDS = ["gradient", "color", "image", "none"];

/** 主题模式：默认浅色蓝粉白，深色用于「深夜」。 */
export const THEME_MODES: { value: ThemeMode; label: string }[] = [
  { value: "light", label: "浅色" },
  { value: "dark", label: "深色" },
];

/** 快捷预设：只填表单、不保存，避免一次误点就改掉公开页配色。 */
export const THEME_PRESETS: {
  id: string;
  label: string;
  mode: ThemeMode;
  accent: string;
  accent2: string;
}[] = [
  { id: "blue-pink", label: "蓝粉白（浅）", mode: "light", accent: "#4f7cf7", accent2: "#f48fb1" },
  { id: "night", label: "深夜（深）", mode: "dark", accent: "#7c9cff", accent2: "#a78bfa" },
];

/** 主题草稿：数值型字段用字符串，允许「0.」「空」这类编辑中间态。 */
export interface ThemeDraft {
  mode: ThemeMode;
  accent: string;
  accent2: string;
  background: string;
  background_value: string;
  overlay: string;
  card_opacity: string;
}

function str(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function num(value: unknown, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

/** 把服务端的 `settings.theme` 归一成编辑草稿；缺 `mode` 的旧库默认浅色。 */
export function readTheme(source: Record<string, unknown>): ThemeDraft {
  return {
    mode: source["mode"] === "dark" ? "dark" : "light",
    accent: str(source["accent"], "#4f7cf7"),
    accent2: str(source["accent2"], "#f48fb1"),
    background: str(source["background"], "gradient"),
    background_value: str(source["background_value"]),
    overlay: String(num(source["overlay"], 0.08)),
    card_opacity: String(num(source["card_opacity"], 0.92)),
  };
}

/**
 * 草稿 → `settings.theme` 整组 payload。
 * 服务端是整组替换语义，所以七个键一个都不能少（含 `mode`）。
 */
export function toThemePayload(draft: ThemeDraft): Record<string, unknown> {
  return {
    mode: draft.mode,
    accent: draft.accent.trim(),
    accent2: draft.accent2.trim(),
    background: draft.background.trim(),
    background_value: draft.background_value.trim(),
    overlay: Number(draft.overlay.trim()),
    card_opacity: Number(draft.card_opacity.trim()),
  };
}
