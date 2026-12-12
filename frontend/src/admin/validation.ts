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
