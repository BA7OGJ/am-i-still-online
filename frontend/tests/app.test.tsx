import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../src/App";
import { PRIVACY_PAYLOAD, makePresence } from "./fixtures";

const THEME_KEY = "presence:theme";

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json", ETag: 'W/"test"' },
  });
}

function root(): HTMLElement {
  return document.documentElement;
}

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("style");
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.className = "";
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("App", () => {
  it("加载后渲染状态、设备卡片与页脚", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(makePresence())));
    render(<App />);

    expect(await screen.findByText("很可能正在使用设备")).toBeTruthy();
    expect(screen.getByText("Windows 主机")).toBeTruthy();
    expect(screen.getByText("手机")).toBeTruthy();
    // 页脚默认只有一行（© 年份 昵称），隐私说明默认收起。
    expect(document.querySelector(".footer-main")?.textContent).toMatch(/^© \d{4} 森林$/);
    expect(document.querySelector(".footer-privacy-panel")).toBeNull();
    // 时间轴在阶段 3 返回 null，不应渲染区块标题。
    expect(screen.queryByText("近期活动")).toBeNull();
    expect(document.querySelectorAll(".device")).toHaveLength(3);
  });

  it("隐私模式：不渲染任何设备数据，并清理本地缓存（含 presence:theme）", async () => {
    localStorage.setItem(THEME_KEY, "night");
    localStorage.setItem("presence:last-payload", "{\"stale\":true}");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(PRIVACY_PAYLOAD)));
    render(<App />);

    expect(await screen.findByText("隐私模式：暂不展示详细状态")).toBeTruthy();
    expect(screen.queryByText("Windows 主机")).toBeNull();
    expect(document.querySelectorAll(".device")).toHaveLength(0);
    await waitFor(() => {
      expect(localStorage.getItem("presence:last-payload")).toBeNull();
    });
    // 访客预设也属于 presence: 前缀，隐私模式下必须一起清掉
    expect(localStorage.getItem(THEME_KEY)).toBeNull();
    // 清掉之后回到「跟随服务器」：隐私负载的 mode 是 light
    await waitFor(() => {
      expect(root().getAttribute("data-theme")).toBe("light");
    });
  });

  it("首次请求失败时提示无法获取，不渲染缓存数据", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    render(<App />);

    expect(await screen.findByText("暂时无法获取状态")).toBeTruthy();
    expect(document.querySelectorAll(".device")).toHaveLength(0);
    expect(localStorage.length).toBe(0);
  });

  it("默认浅色：服务端没给 mode 时 data-theme=light 且用蓝粉白底色", async () => {
    // 只有 accent/accent2，没有 mode、没有 background → 全部走浅色默认值
    const payload = makePresence({
      theme: { accent: "#4f7cf7", accent2: "#f48fb1" },
    });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(payload)));
    render(<App />);

    await screen.findByText("Windows 主机");
    await waitFor(() => {
      expect(root().getAttribute("data-theme")).toBe("light");
    });
    const style = root().style;
    expect(style.getPropertyValue("--accent")).toBe("#4f7cf7");
    expect(style.getPropertyValue("--accent-2")).toBe("#f48fb1");
    expect(style.getPropertyValue("--bg-color")).toBe("#f7f9ff");
    expect(style.getPropertyValue("--bg-overlay")).toBe("rgba(247, 249, 255, 0.55)");
  });

  it("服务端 mode=dark 时切到深色色板", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          makePresence({
            theme: {
              mode: "dark",
              accent: "#6ea8fe",
              background: "gradient",
              background_value: "linear-gradient(135deg, #0b0d12 0%, #141a2e 100%)",
            },
          }),
        ),
      ),
    );
    render(<App />);

    await screen.findByText("Windows 主机");
    await waitFor(() => {
      expect(root().getAttribute("data-theme")).toBe("dark");
    });
    expect(root().style.getPropertyValue("--bg-color")).toBe("#0b0d12");
  });

  it("访客预设优先于服务端 theme（强调色与背景都被预设覆盖）", async () => {
    localStorage.setItem(THEME_KEY, "mist");
    const payload = makePresence({
      theme: {
        mode: "light",
        accent: "#88aaff",
        accent2: "#aa88ff",
        background: "color",
        background_value: "#07080b",
        overlay: 0.4,
      },
    });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(payload)));
    render(<App />);

    await screen.findByText("Windows 主机");
    await waitFor(() => {
      expect(root().style.getPropertyValue("--accent")).toBe("#2f6feb");
    });
    // 预设是浅色，背景用预设渐变而不是服务端的纯色
    expect(root().getAttribute("data-theme")).toBe("light");
    expect(root().style.getPropertyValue("--bg-color")).toBe("#f7f9ff");
    expect(root().style.getPropertyValue("--bg-image")).toContain(
      "linear-gradient(160deg, #f2f6ff",
    );
  });

  it("未选预设时服务端 theme 正常生效", async () => {
    const payload = makePresence({
      theme: {
        mode: "light",
        accent: "#88aaff",
        accent2: "#aa88ff",
        background: "color",
        background_value: "#07080b",
      },
    });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(payload)));
    render(<App />);

    await screen.findByText("Windows 主机");
    await waitFor(() => {
      expect(root().style.getPropertyValue("--accent")).toBe("#88aaff");
    });
    expect(root().style.getPropertyValue("--accent-2")).toBe("#aa88ff");
    expect(root().style.getPropertyValue("--bg-color")).toBe("#07080b");
  });
});
