/** 设置页「个人资料」：头像预览回退、URL 校验、整组保存。 */

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AdminApi, SettingsMap } from "../src/admin/api";
import { SettingsView } from "../src/admin/views/SettingsView";

afterEach(cleanup);

function makeSettings(profile: Record<string, unknown>): SettingsMap {
  return {
    profile,
    theme: {
      accent: "#6ea8fe",
      accent2: "#8b8cf0",
      background: "gradient",
      background_value: "",
      overlay: 0.55,
      card_opacity: 1,
    },
    public_options: {
      show_app_name: true,
      show_window_title: true,
      show_timeline: true,
      show_keyboard_level: true,
    },
    keyboard: { enabled: false, window_seconds: 900 },
    thresholds: {},
  };
}

function makeApi(profile: Record<string, unknown>) {
  const settings = makeSettings(profile);
  const putSetting = vi.fn(async (key: string, value: Record<string, unknown>) => {
    settings[key] = value;
  });
  const api = {
    getSettings: vi.fn(async () => settings),
    putSetting,
  } as unknown as AdminApi;
  return { api, putSetting };
}

describe("SettingsView 头像", () => {
  it("avatar_url 为空时预览回退到 avatar_text", async () => {
    const { api } = makeApi({ nickname: "森林", avatar_text: "森", avatar_url: null, bio: "在忙" });
    render(<SettingsView api={api} onChanged={async () => undefined} />);

    const avatar = await screen.findByTestId("profile-avatar");
    expect(avatar.textContent).toBe("森");
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("合法的头像 URL 渲染成图片预览，并按整组保存 profile", async () => {
    const { api, putSetting } = makeApi({
      nickname: "森林",
      avatar_text: "森",
      avatar_url: "",
      bio: "在忙",
    });
    render(<SettingsView api={api} onChanged={async () => undefined} />);

    fireEvent.input(await screen.findByLabelText("头像 URL"), {
      target: { value: "https://example.com/avatar.png" },
    });
    const image = await screen.findByAltText("头像预览");
    expect(image.getAttribute("src")).toBe("https://example.com/avatar.png");

    fireEvent.click(screen.getByRole("button", { name: "保存资料" }));
    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledWith("profile", {
        nickname: "森林",
        avatar_text: "森",
        avatar_url: "https://example.com/avatar.png",
        bio: "在忙",
      });
    });
  });

  it("非法头像 URL 拒绝保存并显示红字", async () => {
    const { api, putSetting } = makeApi({
      nickname: "森林",
      avatar_text: "森",
      avatar_url: "",
      bio: "在忙",
    });
    render(<SettingsView api={api} onChanged={async () => undefined} />);

    fireEvent.input(await screen.findByLabelText("头像 URL"), {
      target: { value: "ftp://example.com/a.png" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存资料" }));

    expect(await screen.findByText(/头像 URL 只允许 http\(s\)/)).toBeTruthy();
    expect(putSetting).not.toHaveBeenCalled();
    // 预览保持文字头像，不渲染破图。
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("头像文字为空时拒绝保存（要求 1–2 字符）", async () => {
    const { api, putSetting } = makeApi({
      nickname: "森林",
      avatar_text: "森",
      avatar_url: "",
      bio: "在忙",
    });
    render(<SettingsView api={api} onChanged={async () => undefined} />);

    fireEvent.input(await screen.findByLabelText("头像文字"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "保存资料" }));

    expect(await screen.findByText(/头像文字需要 1–2 个字符/)).toBeTruthy();
    expect(putSetting).not.toHaveBeenCalled();
  });
});
