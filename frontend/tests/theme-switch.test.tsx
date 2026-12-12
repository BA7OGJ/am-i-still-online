import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../src/App";
import { DeviceCard } from "../src/components/DeviceCard";
import { PRESETS } from "../src/lib/theme";
import { makeDevice, makePresence } from "./fixtures";

const THEME_KEY = "presence:theme";

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json", ETag: 'W/"theme-test"' },
  });
}

function stubPresence(payload: unknown): void {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(payload)));
}

function root(): HTMLElement {
  return document.documentElement;
}

function openPanel(): void {
  fireEvent.click(screen.getByRole("button", { name: /主题设置/ }));
}

beforeEach(() => {
  localStorage.clear();
  root().removeAttribute("style");
  root().removeAttribute("data-theme");
  root().className = "";
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("访客预设选择器", () => {
  it("默认显示「跟随服务器」，展开后 4 个预设 + 跟随服务器都在", async () => {
    stubPresence(makePresence());
    render(<App />);
    await screen.findByText("Windows 主机");

    const toggle = screen.getByRole("button", { name: /主题设置，当前：跟随服务器/ });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    // 未展开时不渲染选择器
    expect(screen.queryByRole("group", { name: "内置主题预设" })).toBeNull();

    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("group", { name: "内置主题预设" })).toBeTruthy();
    // 用 ^ 锚定：折叠按钮的 aria-label 里也含「跟随服务器」，避免多重匹配
    expect(screen.getByRole("button", { name: /^跟随服务器/ })).toBeTruthy();
    for (const name of ["樱雪", "雾蓝", "深夜", "墨绿"]) {
      expect(screen.getByRole("button", { name: new RegExp(`^${name}`) })).toBeTruthy();
    }
    expect(PRESETS).toHaveLength(4);
  });

  it("选「雾蓝」写入 localStorage(presence:theme) 并即时生效", async () => {
    stubPresence(makePresence());
    render(<App />);
    await screen.findByText("Windows 主机");
    openPanel();

    fireEvent.click(screen.getByRole("button", { name: /^雾蓝/ }));

    expect(localStorage.getItem(THEME_KEY)).toBe("mist");
    await waitFor(() => {
      expect(root().style.getPropertyValue("--accent")).toBe("#2f6feb");
    });
    expect(root().getAttribute("data-theme")).toBe("light");
    expect(screen.getByRole("button", { name: /^雾蓝/ }).getAttribute("aria-pressed")).toBe("true");
    // 折叠按钮上的当前预设名同步更新
    expect(screen.getByRole("button", { name: /主题设置，当前：雾蓝/ })).toBeTruthy();
    // 面板不因选择而关闭（可以连续试色）
    expect(screen.getByRole("group", { name: "内置主题预设" })).toBeTruthy();
  });

  it("选「深夜」切到深色色板，选「墨绿」保留深色但换强调色", async () => {
    stubPresence(makePresence());
    render(<App />);
    await screen.findByText("Windows 主机");
    openPanel();

    fireEvent.click(screen.getByRole("button", { name: /^深夜/ }));
    expect(localStorage.getItem(THEME_KEY)).toBe("night");
    await waitFor(() => {
      expect(root().getAttribute("data-theme")).toBe("dark");
    });
    expect(root().style.getPropertyValue("--accent")).toBe("#6ea8fe");
    expect(root().style.getPropertyValue("--bg-color")).toBe("#0b0d12");

    fireEvent.click(screen.getByRole("button", { name: /^墨绿/ }));
    expect(localStorage.getItem(THEME_KEY)).toBe("ink");
    await waitFor(() => {
      expect(root().style.getPropertyValue("--accent")).toBe("#34d399");
    });
    expect(root().getAttribute("data-theme")).toBe("dark");
  });

  it("已保存的预设首屏生效（localStorage → data-theme 与强调色）", async () => {
    localStorage.setItem(THEME_KEY, "night");
    stubPresence(makePresence());
    render(<App />);
    await screen.findByText("Windows 主机");

    await waitFor(() => {
      expect(root().getAttribute("data-theme")).toBe("dark");
    });
    expect(root().style.getPropertyValue("--accent")).toBe("#6ea8fe");
    expect(screen.getByRole("button", { name: /主题设置，当前：深夜/ })).toBeTruthy();
  });

  it("「跟随服务器」清除本地选择并回到服务端主题", async () => {
    localStorage.setItem(THEME_KEY, "night");
    stubPresence(
      makePresence({
        theme: {
          mode: "light",
          accent: "#88aaff",
          accent2: "#aa88ff",
          background: "color",
          background_value: "#07080b",
        },
      }),
    );
    render(<App />);
    await screen.findByText("Windows 主机");
    await waitFor(() => {
      expect(root().style.getPropertyValue("--accent")).toBe("#6ea8fe");
    });

    openPanel();
    fireEvent.click(screen.getByRole("button", { name: /^跟随服务器/ }));

    expect(localStorage.getItem(THEME_KEY)).toBeNull();
    await waitFor(() => {
      expect(root().style.getPropertyValue("--accent")).toBe("#88aaff");
    });
    expect(root().getAttribute("data-theme")).toBe("light");
    expect(root().style.getPropertyValue("--bg-color")).toBe("#07080b");
    expect(screen.getByRole("button", { name: /主题设置，当前：跟随服务器/ })).toBeTruthy();
  });
});

describe("state_label 不做枚举假设（所有者可自定义文案）", () => {
  it("任意自定义文案原样渲染", () => {
    render(<DeviceCard device={makeDevice({ state: "active", state_label: "奋笔疾书" })} />);
    expect(document.querySelector(".state-tag")?.textContent).toBe("奋笔疾书");
    expect(screen.getByText("奋笔疾书")).toBeTruthy();
  });

  it("语义状态仍决定样式类，文案不参与判断", () => {
    render(<DeviceCard device={makeDevice({ state: "idle", state_label: "干不动一点" })} />);
    const tag = document.querySelector(".state-tag");
    expect(tag?.textContent).toBe("干不动一点");
    // idle 没有专门的 tag 颜色类（deviceTagClass 返回空），文案不影响映射
    expect(tag?.className.trim()).toBe("state-tag");
  });
});

describe("样式层纪律", () => {
  it("公开页组件不写死颜色（只引用 CSS 变量或预设数据）", () => {
    const dir = resolve(process.cwd(), "src/components");
    const files = readdirSync(dir).filter((name) => name.endsWith(".tsx"));
    expect(files.length).toBeGreaterThan(5);
    for (const file of files) {
      const content = readFileSync(join(dir, file), "utf8");
      expect(content, `${file} 里出现了写死的十六进制颜色`).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    }
  });

  it("global.css 不含写死颜色（全部走变量）", () => {
    const css = readFileSync(resolve(process.cwd(), "src/styles/global.css"), "utf8");
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    // 背景图蒙层与毛玻璃基底都必须来自变量
    expect(css).toContain("var(--bg-overlay-gradient)");
    expect(css).toContain("rgba(var(--glass-rgb)");
    expect(css).toContain(":focus-visible");
    expect(css).toContain("::selection");
  });
});
