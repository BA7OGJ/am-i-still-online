/** 界面在线编辑：加载四组设置、失焦保存整组、开关立即保存。 */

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

describe("InterfaceView", () => {
  it("渲染四组设置与实时预览", async () => {
    const { api } = makeApi();
    render(<InterfaceView api={api} onChanged={async () => undefined} />);

    expect(await screen.findByText("资料")).toBeTruthy();
    expect(screen.getByText("配色")).toBeTruthy();
    expect(screen.getByText("公开内容开关")).toBeTruthy();
    expect(screen.getByText("刷新与去抖")).toBeTruthy();
    // 预览区显示当前节拍
    expect(screen.getByText(/刷新 15s/)).toBeTruthy();
    expect(screen.getByText(/去抖 8s \/ 3%/)).toBeTruthy();
  });

  it("改签名后失焦会整组提交 profile", async () => {
    const { api, putSetting } = makeApi();
    render(<InterfaceView api={api} onChanged={async () => undefined} />);

    const bio = await screen.findByDisplayValue("在忙");
    fireEvent.blur(bio, { target: { value: "  新签名  " } });

    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledWith("profile", {
        nickname: "森林",
        avatar_text: "森",
        avatar_url: null,
        bio: "新签名",
      });
    });
  });

  it("切换去抖开关会带上整组 public_page", async () => {
    const { api, putSetting } = makeApi();
    render(<InterfaceView api={api} onChanged={async () => undefined} />);

    const toggle = await screen.findByLabelText("启用数据去抖");
    fireEvent.click(toggle);

    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledWith("public_page", {
        poll_seconds: 15,
        debounce_enabled: false,
        debounce_seconds: 8,
        debounce_threshold_percent: 3,
      });
    });
  });

  it("刷新间隔失焦提交数字，非法值不提交", async () => {
    const { api, putSetting } = makeApi();
    render(<InterfaceView api={api} onChanged={async () => undefined} />);

    const input = await screen.findByDisplayValue("15");
    fireEvent.blur(input, { target: { value: "60" } });
    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledWith(
        "public_page",
        expect.objectContaining({ poll_seconds: 60 }),
      );
    });

    putSetting.mockClear();
    fireEvent.blur(input, { target: { value: "abc" } });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(putSetting).not.toHaveBeenCalled();
  });
});
