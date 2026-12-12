import { afterEach, beforeEach, describe, expect, it } from "vitest";

import {
  applyCustomCss,
  applyCustomInjection,
  applyCustomJs,
  countCustomInjections,
} from "../src/lib/inject";

function removeInjected(): void {
  document.querySelectorAll("[data-presence-custom]").forEach((node) => {
    node.remove();
  });
}

beforeEach(() => {
  removeInjected();
});

afterEach(() => {
  removeInjected();
});

describe("自定义 CSS 注入", () => {
  it("同一份内容只插入一次，且复用同一个节点", () => {
    applyCustomCss("body { color: red }");
    const first = document.querySelector('[data-presence-custom="css"]');
    applyCustomCss("body { color: red }");
    const second = document.querySelector('[data-presence-custom="css"]');

    expect(document.querySelectorAll('[data-presence-custom="css"]')).toHaveLength(1);
    expect(second).toBe(first);
    expect(countCustomInjections()).toBe(1);
    expect(first?.tagName.toLowerCase()).toBe("style");
    expect(first?.parentElement).toBe(document.head);
  });

  it("内容变化时替换节点（仍然只有一个）", () => {
    applyCustomCss("body { color: red }");
    const first = document.querySelector('[data-presence-custom="css"]');
    applyCustomCss("body { color: blue }");
    const second = document.querySelector('[data-presence-custom="css"]');

    expect(document.querySelectorAll('[data-presence-custom="css"]')).toHaveLength(1);
    expect(second?.textContent).toBe("body { color: blue }");
    expect(second).not.toBe(first);
  });

  it("内容为空时移除已注入节点", () => {
    applyCustomCss("body { color: red }");
    expect(countCustomInjections()).toBe(1);
    applyCustomCss("");
    expect(countCustomInjections()).toBe(0);
  });
});

describe("自定义 JS 注入", () => {
  it("插入 script 节点（放在 body 末尾），内容变化才替换", () => {
    applyCustomJs("window.__presenceTest = 1;");
    const first = document.querySelector('[data-presence-custom="js"]');
    expect(first?.tagName.toLowerCase()).toBe("script");
    expect(first?.parentElement).toBe(document.body);
    expect(first?.textContent).toBe("window.__presenceTest = 1;");

    applyCustomJs("window.__presenceTest = 1;");
    expect(document.querySelector('[data-presence-custom="js"]')).toBe(first);

    applyCustomJs("window.__presenceTest = 2;");
    const second = document.querySelector('[data-presence-custom="js"]');
    expect(second).not.toBe(first);
    expect(document.querySelectorAll('[data-presence-custom="js"]')).toHaveLength(1);
    expect(second?.textContent).toBe("window.__presenceTest = 2;");
  });
});

describe("注入失败兜底", () => {
  it("createElement/appendChild 抛错时不抛出（CSP 等）", () => {
    const blockedNode = {
      setAttribute() {
        // noop
      },
      remove() {
        // noop
      },
      textContent: "",
    } as unknown as Element;

    const throwingDoc = {
      querySelector: () => null,
      createElement: () => blockedNode,
      head: {
        appendChild: () => {
          throw new Error("blocked by CSP");
        },
      },
      body: null,
    } as unknown as Document;

    expect(() => {
      applyCustomInjection("css", ".x{color:red}", throwingDoc);
    }).not.toThrow();

    const brokenDoc = {
      querySelector: () => null,
      createElement: () => {
        throw new Error("blocked");
      },
      head: null,
      body: null,
    } as unknown as Document;

    expect(() => {
      applyCustomInjection("js", "void 0;", brokenDoc);
    }).not.toThrow();
  });
});
