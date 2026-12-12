import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../src/App";
import { PRIVACY_PAYLOAD, makePresence } from "./fixtures";

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json", ETag: 'W/"test"' },
  });
}

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("style");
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

  it("隐私模式：不渲染任何设备数据，并清理本地缓存", async () => {
    localStorage.setItem("presence:theme-preset", "night");
    localStorage.setItem("presence:last-payload", "{\"stale\":true}");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(PRIVACY_PAYLOAD)));
    render(<App />);

    expect(await screen.findByText("隐私模式：暂不展示详细状态")).toBeTruthy();
    expect(screen.queryByText("Windows 主机")).toBeNull();
    expect(document.querySelectorAll(".device")).toHaveLength(0);
    await waitFor(() => {
      expect(localStorage.getItem("presence:last-payload")).toBeNull();
    });
  });

  it("首次请求失败时提示无法获取，不渲染缓存数据", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    render(<App />);

    expect(await screen.findByText("暂时无法获取状态")).toBeTruthy();
    expect(document.querySelectorAll(".device")).toHaveLength(0);
    expect(localStorage.length).toBe(0);
  });

  it("应用服务端主题与访客预设", async () => {
    const payload = makePresence({
      theme: {
        accent: "#88aaff",
        background: "color",
        background_value: "#07080b",
        overlay: 0.4,
      },
    });
    localStorage.setItem("presence:theme-preset", "aurora");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(payload)));
    render(<App />);

    await screen.findByText("Windows 主机");
    await waitFor(() => {
      const value = document.documentElement.style.getPropertyValue("--accent");
      expect(value).toBe("#88aaff");
    });
    // 访客选择预设后，背景来自预设而不是服务端。
    expect(document.documentElement.style.getPropertyValue("--bg-image")).toContain(
      "linear-gradient(160deg, #04121c",
    );
  });
});
