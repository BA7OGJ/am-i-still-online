/**
 * 界面页的 `settings.ui` 扩展：整组 PUT、URL 校验、字符上限、PSK 开关落到 payload。
 */

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AdminApi, SettingsMap } from "../src/admin/api";
import { InterfaceView } from "../src/admin/views/InterfaceView";

afterEach(cleanup);

function makeSettings(): SettingsMap {
  return {
    profile: { nickname: "森林", avatar_text: "森", avatar_url: null, bio: "在忙" },
    theme: {
      accent: "#7c9cff",
      accent2: "#a78bfa",
      background: "gradient",
      background_value: "linear-gradient(135deg,#000,#111)",
      overlay: 0.55,
      card_opacity: 0.58,
    },
    public_options: {
      show_app_name: true,
      show_window_title: true,
      show_timeline: true,
      show_keyboard_level: true,
    },
    public_page: {
      poll_seconds: 15,
      debounce_enabled: true,
      debounce_seconds: 8,
      debounce_threshold_percent: 3,
    },
    ui: {
      glass: false,
      background_image: "",
      custom_css: "",
      custom_js: "",
      footer_text: "",
      pskreport: { enabled: false, title: "PSK Reporter", note: "", link: "" },
      visitor_card: { enabled: true, probe_url: "" },
    },
  };
}

function makeApi() {
  const settings = makeSettings();
  const putSetting = vi.fn(async (key: string, value: Record<string, unknown>) => {
    settings[key] = value;
  });
  const api = {
    getSettings: vi.fn(async () => settings),
    putSetting,
  } as unknown as AdminApi;
  return { api, putSetting };
}

async function openInterface() {
  const { api, putSetting } = makeApi();
  render(<InterfaceView api={api} onChanged={async () => undefined} />);
  await screen.findByLabelText("背景图 URL");
  return { api, putSetting };
}

function uiPayload(putSetting: ReturnType<typeof vi.fn>, index = 0): Record<string, unknown> {
  const call = putSetting.mock.calls[index] as unknown as [string, Record<string, unknown>];
  expect(call[0]).toBe("ui");
  return call[1];
}

describe("InterfaceView 界面扩展", () => {
  it("保存外观时整组 PUT settings.ui，且背景图出现在 payload", async () => {
    const { putSetting } = await openInterface();
    const background = screen.getByLabelText("背景图 URL");
    fireEvent.input(background, { target: { value: "https://example.com/bg.jpg" } });

    expect(await screen.findByAltText("背景图预览")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "保存外观" }));

    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledTimes(1);
    });
    expect(uiPayload(putSetting)).toEqual({
      glass: false,
      background_image: "https://example.com/bg.jpg",
      custom_css: "",
      custom_js: "",
      footer_text: "",
      pskreport: { enabled: false, title: "PSK Reporter", note: "", link: "" },
      visitor_card: { enabled: true, probe_url: "" },
    });
  });

  it("非法背景图 URL 前端直接拦下，不写后端", async () => {
    const { putSetting } = await openInterface();
    const background = screen.getByLabelText("背景图 URL");
    fireEvent.input(background, { target: { value: "javascript:alert(1)" } });

    expect(await screen.findByText(/背景图只允许 http\(s\)/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "保存外观" }));

    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(putSetting).not.toHaveBeenCalled();
  });

  it("页脚超过 120 字拒绝保存", async () => {
    const { putSetting } = await openInterface();
    const footer = screen.getByLabelText("页脚文字");
    fireEvent.input(footer, { target: { value: "字".repeat(121) } });
    fireEvent.click(screen.getByRole("button", { name: "保存外观" }));

    expect(await screen.findByText(/页脚文字最多 120 字/)).toBeTruthy();
    expect(putSetting).not.toHaveBeenCalled();
  });

  it("自定义 CSS 超过 8000 字符拒绝保存并显示计数", async () => {
    const { putSetting } = await openInterface();
    const css = screen.getByLabelText("自定义 CSS");
    fireEvent.input(css, { target: { value: "a".repeat(8001) } });
    fireEvent.click(screen.getByRole("button", { name: "保存自定义代码" }));

    expect(await screen.findByText(/自定义 CSS 最多 8000 字符/)).toBeTruthy();
    expect(screen.getByText("8001 / 8000")).toBeTruthy();
    expect(putSetting).not.toHaveBeenCalled();
  });

  it("PSKReport 开关与链接（link）落到 payload", async () => {
    const { putSetting } = await openInterface();
    fireEvent.click(screen.getByLabelText("展示 PSK Reporter"));
    fireEvent.input(screen.getByLabelText("PSK 链接 URL"), {
      target: { value: "https://pskreporter.info/pskmap.html" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存 PSK 展示位" }));

    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledTimes(1);
    });
    const payload = uiPayload(putSetting);
    expect(payload["pskreport"]).toEqual({
      enabled: true,
      title: "PSK Reporter",
      note: "",
      link: "https://pskreporter.info/pskmap.html",
    });
    expect(JSON.stringify(payload)).not.toContain('"url"');
  });

  it("访客探测地址非法时拒绝保存", async () => {
    const { putSetting } = await openInterface();
    fireEvent.input(screen.getByLabelText("探测地址"), {
      target: { value: "file:///etc/passwd" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存访客卡" }));

    expect(await screen.findByText(/探测地址只允许 http\(s\)/)).toBeTruthy();
    expect(putSetting).not.toHaveBeenCalled();
  });

  it("访客卡开关落到 payload，datalist 提供三个常用探测地址", async () => {
    const { putSetting } = await openInterface();
    const datalist = document.querySelector("#adm-visitor-probe-presets");
    expect(datalist?.querySelectorAll("option")).toHaveLength(3);

    fireEvent.click(screen.getByLabelText("展示访客 IP 卡"));
    fireEvent.click(screen.getByRole("button", { name: "保存访客卡" }));

    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledTimes(1);
    });
    expect(uiPayload(putSetting)["visitor_card"]).toEqual({
      enabled: false,
      probe_url: "",
    });
  });
});
