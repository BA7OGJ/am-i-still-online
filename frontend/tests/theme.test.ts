import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import type { PublicTheme, ThemeMode } from "../src/api/types";
import {
  DEFAULT_THEME_MODE,
  MODE_PALETTE,
  PRESETS,
  applyBackground,
  applyPreset,
  applyTheme,
  isSafeBackground,
  isSafeImageUrl,
  isThemeMode,
  modeOf,
  overlayColorFor,
  presetById,
  sanitizeTheme,
} from "../src/lib/theme";

function root(): HTMLElement {
  const element = document.createElement("div");
  return element;
}

describe("背景值校验", () => {
  it("接受渐变、颜色与 http(s) 图片地址", () => {
    expect(isSafeBackground("linear-gradient(135deg, #0b0d12 0%, #141a2e 100%)")).toBe(true);
    expect(isSafeBackground("#0b0d12")).toBe(true);
    expect(isSafeBackground("rgb(12, 14, 20)")).toBe(true);
    expect(isSafeBackground("https://example.com/bg.jpg")).toBe(true);
  });

  it("拒绝 CSS/JS 注入", () => {
    expect(isSafeBackground("red;} body { display: none }")).toBe(false);
    expect(isSafeBackground("url(javascript:alert(1))")).toBe(false);
    expect(isSafeBackground("javascript:alert(1)")).toBe(false);
    expect(isSafeBackground("https://example.com/bg.jpg\");x:y(")).toBe(false);
    expect(isSafeBackground("")).toBe(false);
    expect(isSafeImageUrl("data:text/html;base64,xxxx")).toBe(false);
  });
});

describe("mode 校验", () => {
  it("只接受 light / dark，缺省回退浅色", () => {
    expect(isThemeMode("light")).toBe(true);
    expect(isThemeMode("dark")).toBe(true);
    expect(isThemeMode("sepia")).toBe(false);
    expect(isThemeMode(undefined)).toBe(false);

    expect(DEFAULT_THEME_MODE).toBe("light");
    expect(modeOf(undefined)).toBe("light");
    expect(modeOf({})).toBe("light");
    expect(modeOf({ mode: "dark" })).toBe("dark");
    expect(modeOf({ mode: "sepia" as ThemeMode })).toBe("light");
  });

  it("sanitizeTheme 保留合法 mode、丢弃非法 mode", () => {
    expect(sanitizeTheme({ mode: "dark", accent: "#aabbcc" }).mode).toBe("dark");
    expect(sanitizeTheme({ mode: "sepia" as ThemeMode }).mode).toBeUndefined();
  });
});

describe("sanitizeTheme", () => {
  it("丢弃非法值", () => {
    const safe = sanitizeTheme({
      accent: "javascript:alert(1)",
      accent2: "#a78bfa",
      background: "image",
      background_value: "javascript:alert(1)",
      overlay: 5,
      card_opacity: 0.4,
    });
    expect(safe.accent).toBeUndefined();
    expect(safe.background_value).toBeUndefined();
    expect(safe.overlay).toBeUndefined();
    expect(safe.accent2).toBe("#a78bfa");
    expect(safe.card_opacity).toBe(0.4);
  });

  it("undefined 安全", () => {
    expect(sanitizeTheme(undefined)).toEqual({});
  });
});

describe("applyTheme（双色板）", () => {
  it("没有 mode 时默认浅色：data-theme=light + 蓝粉白底色", () => {
    const target = root();
    const mode = applyTheme({ accent: "#88aaff" }, target);

    expect(mode).toBe("light");
    expect(target.getAttribute("data-theme")).toBe("light");
    expect(target.style.getPropertyValue("--accent")).toBe("#88aaff");
    // accent2 缺省用浅色色板（粉），不用深色的紫
    expect(target.style.getPropertyValue("--accent-2")).toBe("#f48fb1");
    expect(target.style.getPropertyValue("--bg-color")).toBe("#f7f9ff");
    expect(target.style.getPropertyValue("--card-opacity")).toBe("0.92");
    expect(target.style.getPropertyValue("--bg-image")).toContain("linear-gradient(160deg");
  });

  it("mode=dark 切到深色色板", () => {
    const target = root();
    const mode = applyTheme({ mode: "dark" }, target);

    expect(mode).toBe("dark");
    expect(target.getAttribute("data-theme")).toBe("dark");
    expect(target.style.getPropertyValue("--accent")).toBe("#6ea8fe");
    expect(target.style.getPropertyValue("--accent-2")).toBe("#8b8cf0");
    expect(target.style.getPropertyValue("--bg-color")).toBe("#0b0d12");
    expect(target.style.getPropertyValue("--card-opacity")).toBe("0.58");
  });

  it("mode 变化时 data-theme 跟着切换（同一元素反复写）", () => {
    const target = root();
    applyTheme({ mode: "dark" }, target);
    expect(target.getAttribute("data-theme")).toBe("dark");

    applyTheme({ mode: "light" }, target);
    expect(target.getAttribute("data-theme")).toBe("light");
    expect(target.style.getPropertyValue("--bg-color")).toBe("#f7f9ff");
  });

  it("modeOverride（访客预设的 mode）优先于服务端 mode", () => {
    const target = root();
    const mode = applyTheme({ mode: "dark" }, target, "light");
    expect(mode).toBe("light");
    expect(target.getAttribute("data-theme")).toBe("light");
  });

  it("背景图蒙层按 mode 区分：浅色白蒙层、深色黑蒙层", () => {
    expect(overlayColorFor("light", 0.08)).toBe("rgba(247, 249, 255, 0.55)");
    expect(overlayColorFor("light", 0.9)).toBe("rgba(247, 249, 255, 0.90)");
    expect(overlayColorFor("dark", 0.4)).toBe("rgba(8, 10, 16, 0.40)");

    const light = root();
    applyTheme({ overlay: 0.08 }, light);
    expect(light.style.getPropertyValue("--bg-overlay")).toBe("rgba(247, 249, 255, 0.55)");

    const dark = root();
    applyTheme({ mode: "dark", overlay: 0.4 }, dark);
    expect(dark.style.getPropertyValue("--bg-overlay")).toBe("rgba(8, 10, 16, 0.40)");
  });

  it("图片背景使用 url() 包裹，且拒绝注入值", () => {
    const target = root();
    applyTheme({ background: "image", background_value: "https://example.com/bg.jpg" }, target);
    expect(target.style.getPropertyValue("--bg-image")).toBe('url("https://example.com/bg.jpg")');

    const unsafe = root();
    applyTheme({ background: "image", background_value: "javascript:alert(1)" }, unsafe);
    expect(unsafe.style.getPropertyValue("--bg-image")).not.toContain("javascript");
  });

  it("none 与 color 背景（底色随 mode，不残留上一次的纯色）", () => {
    const target = root();
    applyTheme({ background: "none" }, target);
    expect(target.style.getPropertyValue("--bg-image")).toBe("none");
    expect(target.style.getPropertyValue("--bg-color")).toBe("#f7f9ff");

    applyTheme({ background: "color", background_value: "#07080b" }, target);
    expect(target.style.getPropertyValue("--bg-color")).toBe("#07080b");
    expect(target.style.getPropertyValue("--bg-image")).toBe("none");

    // 再切回 none：应回到浅色底色，而不是停在 #07080b
    applyTheme({ background: "none" }, target);
    expect(target.style.getPropertyValue("--bg-color")).toBe("#f7f9ff");
  });

  it("深色下 none 背景回到深色底（管理台/深夜预设共用）", () => {
    const target = root();
    applyBackground("none", undefined, target, "dark");
    expect(target.style.getPropertyValue("--bg-color")).toBe("#0b0d12");
  });
});

describe("内置预设", () => {
  it("共 4 个：两个浅色、两个深色，字段齐全", () => {
    expect(PRESETS).toHaveLength(4);
    expect(PRESETS.map((preset) => preset.id)).toEqual(["sakura", "mist", "night", "ink"]);
    expect(PRESETS.map((preset) => preset.name)).toEqual(["樱雪", "雾蓝", "深夜", "墨绿"]);
    expect(PRESETS.filter((preset) => preset.mode === "light")).toHaveLength(2);
    expect(PRESETS.filter((preset) => preset.mode === "dark")).toHaveLength(2);

    for (const preset of PRESETS) {
      expect(preset.accent).toMatch(/^#[0-9a-f]{6}$/);
      expect(preset.accent2).toMatch(/^#[0-9a-f]{6}$/);
      expect(preset.background).toBe("gradient");
      expect(isSafeBackground(preset.background_value)).toBe(true);
    }
    // 雾蓝 accent 按需求固定
    expect(presetById("mist")?.accent).toBe("#2f6feb");
    expect(presetById("ink")?.accent).toBe("#34d399");
  });

  it("应用预设：覆盖强调色、背景并切 mode", () => {
    const target = root();
    const preset = presetById("night");
    expect(preset).not.toBeNull();
    if (preset === null) return;

    applyPreset(preset, target);
    expect(target.getAttribute("data-theme")).toBe("dark");
    expect(target.style.getPropertyValue("--accent")).toBe(preset.accent);
    expect(target.style.getPropertyValue("--accent-2")).toBe(preset.accent2);
    expect(target.style.getPropertyValue("--bg-image")).toBe(preset.background_value);
    expect(target.style.getPropertyValue("--bg-color")).toBe("#0b0d12");
  });

  it("presetById 命中与未命中", () => {
    expect(presetById(null)).toBeNull();
    expect(presetById("night")?.name).toBe("深夜");
    expect(presetById("missing")).toBeNull();
  });
});

// ---------- tokens.css 的浅色色板与对比度（CSS 不在 vitest 里加载，直接读文件） ----------

const TOKENS_CSS = readFileSync(resolve(process.cwd(), "src/styles/tokens.css"), "utf8")
  // 注释里也会出现选择器名，先去掉注释再按选择器定位
  .replace(/\/\*[\s\S]*?\*\//g, "");

function declarationsFor(selector: string): Record<string, string> {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = new RegExp(`${escaped}\\s*\\{`).exec(TOKENS_CSS);
  if (match === null) throw new Error(`tokens.css 缺少选择器 ${selector}`);
  const open = TOKENS_CSS.indexOf("{", match.index);
  const close = TOKENS_CSS.indexOf("}", open);
  const body = TOKENS_CSS.slice(open + 1, close);
  const result: Record<string, string> = {};
  for (const part of body.split(";")) {
    const colon = part.indexOf(":");
    if (colon < 0) continue;
    const name = part.slice(0, colon).trim();
    if (!name.startsWith("--") && name !== "color-scheme") continue;
    result[name] = part.slice(colon + 1).trim().replace(/\s+/g, " ");
  }
  return result;
}

function luminance(hex: string): number {
  const raw = hex.replace("#", "");
  const full =
    raw.length === 3
      ? raw
          .split("")
          .map((char) => char + char)
          .join("")
      : raw;
  const channels = [0, 2, 4].map((index) => parseInt(full.slice(index, index + 2), 16) / 255);
  const linear = channels.map((value) =>
    value <= 0.03928 ? value / 12.92 : Math.pow((value + 0.055) / 1.055, 2.4),
  );
  return 0.2126 * linear[0]! + 0.7152 * linear[1]! + 0.0722 * linear[2]!;
}

function contrast(foreground: string, background: string): number {
  const a = luminance(foreground);
  const b = luminance(background);
  const hi = Math.max(a, b);
  const lo = Math.min(a, b);
  return (hi + 0.05) / (lo + 0.05);
}

describe("tokens.css 色板", () => {
  it("浅色（默认）关键变量取值", () => {
    const light = declarationsFor(':root[data-theme="light"]');
    expect(light["--bg-color"]).toBe("#f7f9ff");
    expect(light["--surface"]).toBe("#ffffff");
    expect(light["--surface-2"]).toBe("#f3f6fd");
    expect(light["--border"]).toBe("#e6ebf5");
    expect(light["--text"]).toBe("#1e2430");
    expect(light["--text-dim"]).toBe("#5b6478");
    expect(light["--accent"]).toBe("#4f7cf7");
    expect(light["--accent-2"]).toBe("#f48fb1");
    expect(light["--state-active"]).toBe("#157a4f");
    expect(light["--state-recent"]).toBe("#1d5fbf");
    expect(light["--state-idle"]).toBe("#6b7280");
    expect(light["--state-locked"]).toBe("#6d4bc4");
    expect(light["--state-offline"]).toBe("#b42318");
    expect(light["--state-unknown"]).toBe("#64748b");
    expect(light["--glass-rgb"]).toBe("255, 255, 255");
    expect(light["--bg-overlay-gradient"]).toContain("rgba(255, 255, 255");
    expect(light["color-scheme"]).toBe("light");
  });

  it("深色保持原值（管理台不受公开页改版影响）", () => {
    const dark = declarationsFor(':root[data-theme="dark"]');
    expect(dark["--bg-color"]).toBe("#0a0b0d");
    expect(dark["--surface"]).toBe("#101216");
    expect(dark["--text"]).toBe("#e7e9ee");
    expect(dark["--text-dim"]).toBe("#949aa5");
    expect(dark["--accent"]).toBe("#6ea8fe");
    expect(dark["--state-active"]).toBe("#3ecf8e");
    expect(dark["--glass-rgb"]).toBe("17, 20, 27");
    expect(dark["color-scheme"]).toBe("dark");
  });

  it("浅色正文/次要/弱文字对底色达到 WCAG AA（≥ 4.5:1）", () => {
    const light = declarationsFor(':root[data-theme="light"]');
    const bg = light["--bg-color"]!;
    const card = light["--surface"]!;
    for (const name of ["--text", "--text-dim", "--text-faint"]) {
      expect(contrast(light[name]!, bg)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(light[name]!, card)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("MODE_PALETTE 与 tokens.css 的浅色强调色保持一致", () => {
    const light = declarationsFor(':root[data-theme="light"]');
    expect(MODE_PALETTE.light.accent).toBe(light["--accent"]);
    expect(MODE_PALETTE.light.accent2).toBe(light["--accent-2"]);
    expect(MODE_PALETTE.light.background_color).toBe(light["--bg-color"]);
    expect(MODE_PALETTE.dark.background_color).toBe("#0b0d12");
  });
});

describe("PublicTheme 类型约定", () => {
  it("mode 是可选字段，缺省即浅色", () => {
    const withoutMode: PublicTheme = { accent: "#4f7cf7" };
    const withMode: PublicTheme = { mode: "dark" };
    expect(withoutMode.mode).toBeUndefined();
    expect(withMode.mode).toBe("dark");
  });
});
