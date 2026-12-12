import { describe, expect, it } from "vitest";

import {
  applyPreset,
  applyTheme,
  isSafeBackground,
  isSafeImageUrl,
  PRESETS,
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

describe("applyTheme", () => {
  it("写入 CSS 变量", () => {
    const target = root();
    applyTheme(
      {
        accent: "#88aaff",
        accent2: "#ff88aa",
        background: "gradient",
        background_value: "linear-gradient(160deg, #04121c 0%, #0b2a3a 100%)",
        overlay: 0.4,
        card_opacity: 0.5,
      },
      target,
    );
    expect(target.style.getPropertyValue("--accent")).toBe("#88aaff");
    expect(target.style.getPropertyValue("--accent-2")).toBe("#ff88aa");
    expect(target.style.getPropertyValue("--card-opacity")).toBe("0.50");
    expect(target.style.getPropertyValue("--bg-overlay")).toBe("rgba(8, 10, 16, 0.40)");
    expect(target.style.getPropertyValue("--bg-image")).toContain("linear-gradient");
  });

  it("图片背景使用 url() 包裹，且拒绝注入值", () => {
    const target = root();
    applyTheme({ background: "image", background_value: "https://example.com/bg.jpg" }, target);
    expect(target.style.getPropertyValue("--bg-image")).toBe('url("https://example.com/bg.jpg")');

    const unsafe = root();
    applyTheme({ background: "image", background_value: "javascript:alert(1)" }, unsafe);
    expect(unsafe.style.getPropertyValue("--bg-image")).not.toContain("javascript");
  });

  it("none 与 color 背景", () => {
    const target = root();
    applyTheme({ background: "none" }, target);
    expect(target.style.getPropertyValue("--bg-image")).toBe("none");

    applyTheme({ background: "color", background_value: "#07080b" }, target);
    expect(target.style.getPropertyValue("--bg-color")).toBe("#07080b");
    expect(target.style.getPropertyValue("--bg-image")).toBe("none");
  });

  it("预设可应用", () => {
    const target = root();
    const preset = PRESETS[0];
    expect(preset).toBeDefined();
    if (preset !== undefined) {
      applyPreset(preset, target);
      expect(target.style.getPropertyValue("--bg-image")).toBe(preset.value);
    }
  });
});

describe("presetById", () => {
  it("命中与未命中", () => {
    expect(presetById(null)).toBeNull();
    expect(presetById("night")?.label).toBe("夜空");
    expect(presetById("missing")).toBeNull();
  });
});
