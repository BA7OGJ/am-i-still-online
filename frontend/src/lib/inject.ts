/** 所有者自定义 CSS / JS 注入（`ui.custom_css` / `ui.custom_js`）。
 *
 * 约束：
 * - 用 `createElement` + `textContent`，绝不用 innerHTML（隐私页底线）；
 * - 同一份内容只注入一次：节点已存在且内容一致就直接返回；内容变化才替换节点；
 * - 内容为空 → 移除已注入的节点；
 * - 任何异常（例如 CSP 禁止内联脚本）都吞掉，不影响页面主体渲染。
 */

export type InjectionKind = "css" | "js";

const CUSTOM_SELECTOR = "[data-presence-custom]";

function selectorFor(kind: InjectionKind): string {
  return `[data-presence-custom="${kind}"]`;
}

/** 当前注入节点的数量（供测试与调试用）。 */
export function countCustomInjections(doc: Document = document): number {
  return doc.querySelectorAll(CUSTOM_SELECTOR).length;
}

export function applyCustomInjection(
  kind: InjectionKind,
  content: string,
  doc: Document = document,
): void {
  try {
    const selector = selectorFor(kind);
    const existing = Array.from(doc.querySelectorAll(selector));

    if (content === "") {
      for (const node of existing) node.remove();
      return;
    }

    // 同一份内容（且只有一个节点）不重复插入 DOM；脚本也只在内容变化时重新执行。
    const only = existing.length === 1 ? existing[0] : undefined;
    if (only !== undefined && only.textContent === content) return;
    for (const node of existing) node.remove();

    const node = kind === "css" ? doc.createElement("style") : doc.createElement("script");
    node.setAttribute("data-presence-custom", kind);
    node.textContent = content;
    // CSS 放 head（避免首屏闪一下），JS 放 body 末尾（DOM 已就绪）。
    const parent = kind === "css" ? doc.head : doc.body;
    if (parent === null) return;
    parent.appendChild(node);
  } catch {
    // CSP / DOM 异常：注入失败不属于页面渲染失败。
  }
}

export function applyCustomCss(css: string, doc: Document = document): void {
  applyCustomInjection("css", css, doc);
}

export function applyCustomJs(js: string, doc: Document = document): void {
  applyCustomInjection("js", js, doc);
}
