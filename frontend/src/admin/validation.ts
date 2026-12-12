/**
 * 管理台前端共用的输入校验（纯函数，不依赖框架，便于单测）。
 *
 * 服务端也会做同样的校验；这里提前拦一次，是为了让「改了没反应」变成
 * 输入框旁边的红字，而不是一个 422。
 */

/** 自定义 CSS / JS 的字符上限（与服务端契约一致）。 */
export const CODE_LIMIT = 8000;
/** 页脚一行文字的上限。 */
export const FOOTER_LIMIT = 120;

/** 按 Unicode 码点计长度，与后端 Python 的 len() 对齐（一个 emoji 算 1 个字符）。 */
export function charLength(value: string): number {
  return Array.from(value).length;
}

/** 十六进制颜色：与后端一致，允许 #rgb / #rgba / #rrggbb / #rrggbbaa。 */
export function isHexColor(value: string): boolean {
  return /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/.test(
    value.trim(),
  );
}

/**
 * 把任意合法色值归一成 `<input type="color">` 能接受的形式（只认 #rrggbb）：
 * `#rgb` / `#rgba` 按位展开，`#rrggbbaa` 丢掉 alpha；不合法时回退到 fallback。
 */
export function toColorInputValue(value: string, fallback = "#000000"): string {
  const raw = value.trim();
  if (!isHexColor(raw)) return fallback;
  const digits = raw.slice(1);
  if (digits.length === 3 || digits.length === 4) {
    const r = digits.charAt(0);
    const g = digits.charAt(1);
    const b = digits.charAt(2);
    return `#${r}${r}${g}${g}${b}${b}`;
  }
  return `#${digits.slice(0, 6)}`;
}

/**
 * 只允许 `http(s)://` 的绝对 URL。
 * 空字符串是否合法由调用方决定（背景图/头像都允许留空）。
 */
export function isHttpUrl(value: string): boolean {
  const raw = value.trim();
  if (!/^https?:\/\//i.test(raw)) return false;
  try {
    const parsed = new URL(raw);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}
