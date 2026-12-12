/** 公开页外观：把服务端 `ui` 归一化，并落到 :root 的 CSS 变量 / 类名上。
 *
 * 分工：这里只写「开关与尺寸」这类变量，颜色与效果全部写在 `styles/global.css`，
 * 组件里不出现任何写死的颜色。
 */

import type { UiSettings } from "../api/types";
import { isSafeImageUrl } from "./theme";

/** 毛玻璃模糊半径：上限刻意压在 18px 以内，低端机也扛得住。 */
export const GLASS_BLUR_PX = 14;

/** 毛玻璃卡片底色不透明度（越接近 1 越不透明）。 */
export const GLASS_CARD_ALPHA = 0.58;

export const DEFAULT_UI: UiSettings = {
  glass: false,
  background_image: "",
  custom_css: "",
  custom_js: "",
  footer_text: "",
  pskreport: { enabled: false, title: "PSK Reporter", note: "", link: "" },
  visitor_card: { enabled: false, probe_url: "" },
};

function safeText(value: unknown, limit = 8000): string {
  return typeof value === "string" ? value.slice(0, limit) : "";
}

function safeHttpUrl(value: unknown, limit = 400): string {
  const text = safeText(value, limit).trim();
  return isSafeImageUrl(text) ? text : "";
}

/** 运行时兜底：旧版后端没有 `ui`，或字段缺项时给一套安全默认值。 */
export function resolveUi(ui: UiSettings | undefined | null): UiSettings {
  if (ui === undefined || ui === null) return { ...DEFAULT_UI };
  const pskreport = ui.pskreport;
  const visitor = ui.visitor_card;
  return {
    glass: ui.glass === true,
    background_image: safeHttpUrl(ui.background_image),
    custom_css: safeText(ui.custom_css),
    custom_js: safeText(ui.custom_js),
    footer_text: safeText(ui.footer_text, 120).trim(),
    pskreport: {
      enabled: pskreport?.enabled === true,
      title: typeof pskreport?.title === "string" ? pskreport.title.trim() : "",
      note: typeof pskreport?.note === "string" ? pskreport.note.trim() : "",
      link: safeHttpUrl(pskreport?.link),
    },
    visitor_card: {
      enabled: visitor?.enabled === true,
      probe_url: safeHttpUrl(visitor?.probe_url),
    },
  };
}

/** 把外观配置写进 CSS 变量 + 根类名；背景图为空时保留主题已写入的 `--bg-image`。 */
export function applyUiSurface(ui: UiSettings, root?: HTMLElement): void {
  const target = root ?? document.documentElement;
  const style = target.style;

  style.setProperty("--glass-blur", ui.glass ? `${String(GLASS_BLUR_PX)}px` : "0px");
  style.setProperty("--card-alpha", ui.glass ? GLASS_CARD_ALPHA.toFixed(2) : "1");
  target.classList.toggle("glass", ui.glass);

  if (ui.background_image !== "") {
    style.setProperty("--bg-image", `url("${ui.background_image}")`);
    target.classList.add("has-bg-image");
  } else {
    // 不清空 --bg-image：本次渲染里 applyTheme / applyPreset 已按主题写好回退值。
    target.classList.remove("has-bg-image");
  }
}
