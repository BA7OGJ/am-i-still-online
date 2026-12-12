/**
 * 心跳心电图组件：波形点数、状态文案、reduced-motion 分支。
 *
 * 组件是纯展示的，测试直接注入 `beats` 与 `now`，不依赖真实时间。
 */

import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Heartbeat, type HeartbeatProps } from "../src/admin/views/Heartbeat";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const NOW = 1_700_000_000_000;
const NOW_SECONDS = Math.floor(NOW / 1000);

function renderHeartbeat(overrides: Partial<HeartbeatProps> = {}) {
  const props: HeartbeatProps = {
    beats: [],
    onlineCount: 1,
    deviceCount: 2,
    lastSeenAt: NOW_SECONDS - 12,
    now: NOW,
    reducedMotion: true,
    ...overrides,
  };
  render(<Heartbeat {...props} />);
  return screen.getByTestId("heartbeat-svg");
}

function pointsOf(svg: HTMLElement): number {
  return Number(svg.getAttribute("data-points"));
}

describe("Heartbeat", () => {
  it("有新心跳时画出 QRS 脉冲，并显示最后心跳秒数", () => {
    const svg = renderHeartbeat({
      beats: [NOW - 1_000],
      lastSeenAt: NOW_SECONDS - 1,
    });

    expect(svg.getAttribute("data-state")).toBe("beating");
    expect(svg.getAttribute("data-beats")).toBe("1");
    // 平线 6 槽 × 4 点 = 24；带 1 个脉冲会明显更多。
    expect(pointsOf(svg)).toBeGreaterThan(24);
    expect(screen.getByTestId("heartbeat-status").textContent).toBe("最后心跳 1 秒前");
    expect(screen.getByTestId("heartbeat-online").textContent).toContain("在线 1 / 2 台");
  });

  it("静止时只画平线，避免一直蹦", () => {
    const svg = renderHeartbeat({ beats: [], lastSeenAt: NOW_SECONDS - 12 });

    expect(svg.getAttribute("data-state")).toBe("idle");
    expect(svg.getAttribute("data-beats")).toBe("0");
    expect(pointsOf(svg)).toBe(24);
    expect(screen.getByTestId("heartbeat-status").textContent).toBe("最后心跳 12 秒前");
  });

  it("超过 30 秒的旧心跳不再画脉冲", () => {
    const svg = renderHeartbeat({ beats: [NOW - 60_000], lastSeenAt: NOW_SECONDS - 60 });

    expect(svg.getAttribute("data-state")).toBe("idle");
    expect(svg.getAttribute("data-beats")).toBe("0");
    expect(pointsOf(svg)).toBe(24);
  });

  it("没有在线设备时显示「离线」并画平线", () => {
    const svg = renderHeartbeat({ beats: [NOW - 1_000], onlineCount: 0, lastSeenAt: null });

    expect(svg.getAttribute("data-state")).toBe("offline");
    expect(svg.getAttribute("data-beats")).toBe("0");
    expect(pointsOf(svg)).toBe(24);
    expect(screen.getByTestId("heartbeat-status").textContent).toBe("离线");
  });

  it("没有任何设备时显示「无设备」", () => {
    renderHeartbeat({ onlineCount: 0, deviceCount: 0, lastSeenAt: null });
    expect(screen.getByTestId("heartbeat-status").textContent).toBe("无设备");
  });

  it("reduced-motion 下不播放滚动动画，只渲染一条静态折线", () => {
    const svg = renderHeartbeat({ beats: [NOW - 1_000], reducedMotion: true });

    expect(svg.getAttribute("data-motion")).toBe("static");
    expect(svg.querySelectorAll("polyline")).toHaveLength(1);
    const track = svg.querySelector(".adm-heartbeat-track");
    expect(track?.classList.contains("adm-heartbeat-track-static")).toBe(true);
  });

  it("默认（允许动效）下渲染两份波形用于无缝滚动", () => {
    const svg = renderHeartbeat({ beats: [NOW - 1_000], reducedMotion: false });

    expect(svg.getAttribute("data-motion")).toBe("scroll");
    expect(svg.querySelectorAll("polyline")).toHaveLength(2);
    expect(svg.querySelector(".adm-heartbeat-track")?.classList.contains("adm-heartbeat-track-static")).toBe(
      false,
    );
  });

  it("未注入 reducedMotion 时读取系统 prefers-reduced-motion", () => {
    vi.stubGlobal(
      "matchMedia",
      vi.fn((query: string) => ({
        matches: query.includes("prefers-reduced-motion"),
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    );

    render(
      <Heartbeat
        beats={[NOW - 1_000]}
        onlineCount={1}
        deviceCount={1}
        lastSeenAt={NOW_SECONDS - 1}
        now={NOW}
      />,
    );

    expect(screen.getByTestId("heartbeat-svg").getAttribute("data-motion")).toBe("static");
  });
});
