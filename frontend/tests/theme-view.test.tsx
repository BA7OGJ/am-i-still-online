/**
 * 界面页主题组（`settings.theme`）：模式 radio、强调色 / 次强调色、快捷预设，
 * 以及「主题整组 PUT、不和 ui 混在一个 body 里」的契约。
 */

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AdminApi, SettingsMap } from "../src/admin/api";
import { InterfaceView } from "../src/admin/views/InterfaceView";

afterEach(cleanup);

const BACKGROUND_VALUE = "linear-gradient(160deg, #f7faff 0%, #fdf3f8 55%, #eef3ff 100%)";

function makeSettings(): SettingsMap {
  return {
    profile: { nickname: "森林", avatar_text: "森", avatar_url: null, bio: "在忙" },
    theme: {
      mode: "light",
      accent: "#4f7cf7",
      accent2: "#f48fb1",
      background: "gradient",
      background_value: BACKGROUND_VALUE,
      overlay: 0.08,
      card_opacity: 0.92,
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
  const getSettings = vi.fn(async () => settings);
  const putSetting = vi.fn(async (key: string, value: Record<string, unknown>) => {
    settings[key] = value;
  });
  const api = { getSettings, putSetting } as unknown as AdminApi;
  return { api, putSetting };
}

async function open() {
  const { api, putSetting } = makeApi();
  render(<InterfaceView api={api} onChanged={async () => undefined} />);
  await screen.findByLabelText("强调色色值");
  return { api, putSetting };
}

function themePayload(putSetting: ReturnType<typeof vi.fn>, index = 0): Record<string, unknown> {
  const call = putSetting.mock.calls[index] as unknown as [string, Record<string, unknown>];
  expect(call[0]).toBe("theme");
  return call[1];
}

describe("InterfaceView 主题模式", () => {
  it("默认渲染浅色模式与蓝粉白强调色", async () => {
    const { putSetting } = await open();

    expect((screen.getByLabelText(/浅色/) as HTMLInputElement).checked).toBe(true);
    expect((screen.getByLabelText(/深色/) as HTMLInputElement).checked).toBe(false);
    expect((screen.getByLabelText("强调色色值") as HTMLInputElement).value).toBe("#4f7cf7");
    expect((screen.getByLabelText("次强调色色值") as HTMLInputElement).value).toBe("#f48fb1");
    expect((screen.getByLabelText("强调色") as HTMLInputElement).value).toBe("#4f7cf7");
    expect(putSetting).not.toHaveBeenCalled();
  });

  it("切到深色后保存，整组 PUT theme 且带 mode=dark", async () => {
    const { putSetting } = await open();

    fireEvent.click(screen.getByLabelText(/深色/));
    expect((screen.getByLabelText(/深色/) as HTMLInputElement).checked).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "保存主题" }));
    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledTimes(1);
    });

    const payload = themePayload(putSetting);
    expect(Object.keys(payload).sort()).toEqual([
      "accent",
      "accent2",
      "background",
      "background_value",
      "card_opacity",
      "mode",
      "overlay",
    ]);
    expect(payload).toEqual({
      mode: "dark",
      accent: "#4f7cf7",
      accent2: "#f48fb1",
      background: "gradient",
      background_value: BACKGROUND_VALUE,
      overlay: 0.08,
      card_opacity: 0.92,
    });
    expect(await screen.findByText(/已保存「theme」/)).toBeTruthy();
  });

  it("「蓝粉白（浅）」预设只填表单，不写后端", async () => {
    const { putSetting } = await open();

    fireEvent.input(screen.getByLabelText("强调色色值"), { target: { value: "#123456" } });
    fireEvent.click(screen.getByRole("button", { name: "蓝粉白（浅）" }));

    expect((screen.getByLabelText("强调色色值") as HTMLInputElement).value).toBe("#4f7cf7");
    expect((screen.getByLabelText("次强调色色值") as HTMLInputElement).value).toBe("#f48fb1");
    expect((screen.getByLabelText(/浅色/) as HTMLInputElement).checked).toBe(true);
    expect(screen.getByText(/已填入「蓝粉白（浅）」/)).toBeTruthy();
    expect(putSetting).not.toHaveBeenCalled();
  });

  it("「深夜（深）」预设填入 mode=dark 与两色，不写后端", async () => {
    const { putSetting } = await open();

    fireEvent.click(screen.getByRole("button", { name: "深夜（深）" }));

    expect((screen.getByLabelText(/深色/) as HTMLInputElement).checked).toBe(true);
    expect((screen.getByLabelText("强调色色值") as HTMLInputElement).value).toBe("#7c9cff");
    expect((screen.getByLabelText("次强调色色值") as HTMLInputElement).value).toBe("#a78bfa");
    expect(putSetting).not.toHaveBeenCalled();
  });

  it("非法十六进制强调色拒绝保存", async () => {
    const { putSetting } = await open();

    fireEvent.input(screen.getByLabelText("强调色色值"), { target: { value: "#zzzzzz" } });
    fireEvent.click(screen.getByRole("button", { name: "保存主题" }));

    expect(await screen.findByText(/强调色必须是十六进制颜色/)).toBeTruthy();
    expect(putSetting).not.toHaveBeenCalled();
  });

  it("遮罩浓度超出 0–1 拒绝保存", async () => {
    const { putSetting } = await open();

    fireEvent.input(screen.getByLabelText("遮罩浓度"), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "保存主题" }));

    expect(await screen.findByText(/遮罩浓度必须在 0–1 之间/)).toBeTruthy();
    expect(putSetting).not.toHaveBeenCalled();
  });

  it("主题与 ui 分开提交：主题 body 没有 glass，ui body 没有 mode", async () => {
    const { putSetting } = await open();

    fireEvent.click(screen.getByRole("button", { name: "保存主题" }));
    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledTimes(1);
    });
    fireEvent.click(screen.getByRole("button", { name: "保存外观" }));
    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledTimes(2);
    });

    const theme = themePayload(putSetting, 0);
    const uiCall = putSetting.mock.calls[1] as unknown as [string, Record<string, unknown>];
    expect(uiCall[0]).toBe("ui");
    expect(uiCall[1]["mode"]).toBeUndefined();
    expect(uiCall[1]["accent"]).toBeUndefined();
    expect(theme["glass"]).toBeUndefined();
    expect(theme["pskreport"]).toBeUndefined();
    expect(putSetting.mock.calls.map((call) => call[0])).toEqual(["theme", "ui"]);
  });
});
