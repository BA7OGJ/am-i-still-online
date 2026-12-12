import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { ContactHint } from "../src/components/ContactHint";
import { DeviceCard } from "../src/components/DeviceCard";
import { FreshnessBadge } from "../src/components/FreshnessBadge";
import { Hero } from "../src/components/Hero";
import { Timeline } from "../src/components/Timeline";
import { makeLinuxLaptop, makePresence } from "./fixtures";

const NOW_MS = 1_700_000_000_000;

afterEach(() => {
  cleanup();
});

describe("Hero", () => {
  it("展示昵称、状态文案与最后更新", () => {
    const payload = makePresence();
    render(
      <Hero
        profile={payload.profile}
        presence={payload.presence}
        updatedAt={payload.updated_at}
        nowMs={NOW_MS}
      />,
    );
    expect(screen.getByText("森林")).toBeTruthy();
    expect(screen.getByText("很可能正在使用设备")).toBeTruthy();
    expect(screen.getByText(/最后更新/)).toBeTruthy();
  });

  it("手动状态优先展示文案", () => {
    const payload = makePresence();
    render(
      <Hero
        profile={payload.profile}
        presence={{
          ...payload.presence,
          label: "暂时忙碌",
          level: "no_clear_activity",
          tone: "busy",
          contact_hint: "开会中",
          manual: { status: "busy", label: "暂时忙碌", note: "开会中", until: null },
        }}
        updatedAt={payload.updated_at}
        nowMs={NOW_MS}
      />,
    );
    expect(screen.getByText("暂时忙碌")).toBeTruthy();
    expect(screen.getByText("手动状态：暂时忙碌")).toBeTruthy();
    expect(screen.getByText("开会中")).toBeTruthy();
  });

  it("没有头像 URL 时显示文字头像", () => {
    const payload = makePresence();
    render(
      <Hero
        profile={{ ...payload.profile, avatar_url: null }}
        presence={payload.presence}
        updatedAt={payload.updated_at}
        nowMs={NOW_MS}
      />,
    );
    expect(document.querySelector(".avatar img")).toBeNull();
    expect(document.querySelector(".avatar")?.textContent).toBe("森");
  });
});

describe("ContactHint", () => {
  it("按 tone 渲染样式类", () => {
    render(<ContactHint tone="ok" hint="现在可能在用手机，可以尝试联系" manual={null} />);
    expect(document.querySelector(".contact.ok")).not.toBeNull();
    expect(screen.getByText("现在可能在用手机，可以尝试联系")).toBeTruthy();
  });

  it("hint 为空时显示占位符", () => {
    render(<ContactHint tone="none" hint={null} manual={null} />);
    expect(screen.getByText("—")).toBeTruthy();
  });
});

describe("DeviceCard", () => {
  it("电脑卡片展示前台分类、CPU 与键盘等级（不显示次数）", () => {
    const device = makePresence().devices[0];
    expect(device).toBeDefined();
    if (device === undefined) return;
    render(<DeviceCard device={device} />);
    expect(screen.getByText("Windows 主机")).toBeTruthy();
    expect(screen.getByText("App A")).toBeTruthy();
    expect(screen.getByText("键盘 活跃")).toBeTruthy();
    expect(screen.queryByText("41")).toBeNull();
  });

  it("Linux 笔记本卡片展示电量、充电、网络与电源模式", () => {
    render(<DeviceCard device={makeLinuxLaptop()} />);
    expect(screen.getByText("51%")).toBeTruthy();
    expect(screen.getByText("未充电")).toBeTruthy();
    expect(screen.getByText("Wi-Fi")).toBeTruthy();
    expect(screen.getByText("电源 省电")).toBeTruthy();
    expect(screen.getByText("运行 1 小时")).toBeTruthy();
  });

  it("电源模式缺失时不渲染该标签", () => {
    const device = { ...makeLinuxLaptop(), fields: { battery_percent: 51 } };
    render(<DeviceCard device={device} />);
    expect(screen.queryByText(/电源 /)).toBeNull();
  });

  it("手机卡片展示电量、网络与屏幕状态", () => {
    const device = makePresence().devices[1];
    expect(device).toBeDefined();
    if (device === undefined) return;
    render(<DeviceCard device={device} />);
    expect(screen.getByText("72%")).toBeTruthy();
    expect(screen.getByText("移动数据")).toBeTruthy();
    expect(screen.getByText("屏幕熄灭")).toBeTruthy();
    expect(document.querySelector(".stale-badge")?.textContent).toBe("Stale");
  });

  it("离线卡片降噪并显示离线提示", () => {
    const device = makePresence().devices[2];
    expect(device).toBeDefined();
    if (device === undefined) return;
    render(<DeviceCard device={device} />);
    expect(document.querySelector(".device.offline")).not.toBeNull();
    expect(screen.getByText("离线，暂无实时数据")).toBeTruthy();
  });

  it("有窗口标题时展示标题，没有时不渲染空节点", () => {
    const device = makePresence().devices[0];
    expect(device).toBeDefined();
    if (device === undefined) return;

    const { container, unmount } = render(<DeviceCard device={device} />);
    expect(container.querySelector(".app-title")).toBeNull();
    unmount();

    const withTitle = {
      ...device,
      fields: {
        ...device.fields,
        foreground: { category: "work", display_name: "VS Code", title: "森林status" },
      },
    };
    render(<DeviceCard device={withTitle} />);
    const titleNode = document.querySelector(".app-title");
    expect(titleNode?.textContent).toBe("森林status");
  });
});

describe("FreshnessBadge", () => {
  it("fresh 不渲染", () => {
    const { container } = render(<FreshnessBadge freshness="fresh" />);
    expect(container.textContent).toBe("");
  });

  it("stale / unknown 有标签", () => {
    const { container } = render(<FreshnessBadge freshness="stale" />);
    expect(container.textContent).toBe("Stale");
    cleanup();
    const second = render(<FreshnessBadge freshness="unknown" />);
    expect(second.container.textContent).toBe("无法判断");
  });
});

describe("Timeline", () => {
  it("null 或空数组不渲染（不暗示无活动）", () => {
    const first = render(<Timeline events={null} />);
    expect(first.container.innerHTML).toBe("");
    cleanup();
    const second = render(<Timeline events={[]} />);
    expect(second.container.innerHTML).toBe("");
  });

  it("按时间倒序渲染事件", () => {
    render(
      <Timeline
        events={[
          { at: 1_700_000_000, text: "早一点" },
          { at: 1_700_003_600, text: "晚一点" },
        ]}
      />,
    );
    const items = Array.from(document.querySelectorAll(".timeline li")).map(
      (node) => node.textContent ?? "",
    );
    expect(items[0]).toContain("晚一点");
    expect(items[1]).toContain("早一点");
  });
});
