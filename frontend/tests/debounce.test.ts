/** 展示去抖：数值抖动挡掉、稳定后上屏、非数值要求连续一致。 */

import { describe, expect, it } from "vitest";

import type { PublicPayload } from "../src/api/types";
import {
  DEFAULT_DEBOUNCE_SECONDS,
  DEFAULT_THRESHOLD_PERCENT,
  DisplayDebouncer,
  debounceConfig,
  relativeChange,
} from "../src/lib/debounce";

function payload(fields: Record<string, unknown>, updatedAt = 1): PublicPayload {
  return {
    profile: { nickname: "n", avatar_url: null, avatar_text: null, bio: null },
    presence: {
      label: "l",
      level: "likely_active",
      contact_hint: null,
      tone: "none",
      manual: null,
      computed_at: 1,
    },
    devices: [
      {
        id: "dev_1",
        display_name: "设备",
        kind: "laptop",
        platform: "linux",
        online: true,
        freshness: "fresh",
        last_seen_at: 1,
        state: "active",
        state_label: "正在使用",
        fields: fields as never,
      },
    ],
    timeline: null,
    updated_at: updatedAt,
  } as unknown as PublicPayload;
}

function shownFields(debouncer: DisplayDebouncer, next: PublicPayload, nowMs: number) {
  const applied = debouncer.apply(next, nowMs);
  return applied.devices[0]?.fields ?? {};
}

const config = { enabled: true, seconds: 8, thresholdPercent: 3 };

describe("debounceConfig", () => {
  it("缺省时回落到安全默认值", () => {
    expect(debounceConfig(undefined)).toEqual({
      enabled: true,
      seconds: DEFAULT_DEBOUNCE_SECONDS,
      thresholdPercent: DEFAULT_THRESHOLD_PERCENT,
    });
  });

  it("读取服务端下发值，并夹掉负数", () => {
    const parsed = debounceConfig({
      debounce_enabled: false,
      debounce_seconds: -5,
      debounce_threshold_percent: -1,
    });
    expect(parsed.enabled).toBe(false);
    expect(parsed.seconds).toBe(0);
    expect(parsed.thresholdPercent).toBe(0);
  });
});

describe("relativeChange", () => {
  it("相等为 0，基准 0 时为 100，其余按相对比例", () => {
    expect(relativeChange(10, 10)).toBe(0);
    expect(relativeChange(0, 5)).toBe(100);
    expect(relativeChange(100, 98)).toBeCloseTo(2);
  });
});

describe("DisplayDebouncer", () => {
  it("首次见到字段直接上屏", () => {
    const debouncer = new DisplayDebouncer(config);
    expect(shownFields(debouncer, payload({ battery_percent: 99 }), 0).battery_percent).toBe(99);
  });

  it("阈值内的小抖动被忽略（99 → 98 → 99）", () => {
    const debouncer = new DisplayDebouncer(config);
    shownFields(debouncer, payload({ battery_percent: 99 }), 0);
    expect(shownFields(debouncer, payload({ battery_percent: 98 }), 15_000).battery_percent).toBe(99);
    expect(shownFields(debouncer, payload({ battery_percent: 99 }), 30_000).battery_percent).toBe(99);
  });

  it("变化超过阈值仍需稳定够久才上屏", () => {
    const debouncer = new DisplayDebouncer(config);
    shownFields(debouncer, payload({ battery_percent: 90 }), 0);
    // 一次掉到 50%：变化够大，但还没稳定 → 先显示旧值。
    expect(shownFields(debouncer, payload({ battery_percent: 50 }), 1_000).battery_percent).toBe(90);
    // 3 秒后仍是 50%：仍然不够 8 秒。
    expect(shownFields(debouncer, payload({ battery_percent: 50 }), 4_000).battery_percent).toBe(90);
    // 超过 8 秒：上屏。
    expect(shownFields(debouncer, payload({ battery_percent: 50 }), 9_000).battery_percent).toBe(50);
  });

  it("稳定期间又变回旧值，则重新计时", () => {
    const debouncer = new DisplayDebouncer(config);
    shownFields(debouncer, payload({ battery_percent: 90 }), 0);
    shownFields(debouncer, payload({ battery_percent: 50 }), 1_000);
    shownFields(debouncer, payload({ battery_percent: 90 }), 2_000);
    expect(shownFields(debouncer, payload({ battery_percent: 50 }), 10_000).battery_percent).toBe(90);
  });

  it("关掉去抖后立刻跟随", () => {
    const debouncer = new DisplayDebouncer({ ...config, enabled: false });
    shownFields(debouncer, payload({ battery_percent: 90 }), 0);
    expect(shownFields(debouncer, payload({ battery_percent: 50 }), 1_000).battery_percent).toBe(50);
  });

  it("非数值字段也要求连续一致才切换", () => {
    const debouncer = new DisplayDebouncer(config);
    shownFields(debouncer, payload({ charging: true }), 0);
    expect(shownFields(debouncer, payload({ charging: false }), 1_000).charging).toBe(true);
    expect(shownFields(debouncer, payload({ charging: false }), 9_000).charging).toBe(false);
  });

  it("字段消失时直接跟随，不残留旧值", () => {
    const debouncer = new DisplayDebouncer(config);
    shownFields(debouncer, payload({ battery_percent: 90, charging: true }), 0);
    const after = shownFields(debouncer, payload({ battery_percent: 90 }), 1_000);
    expect("charging" in after).toBe(false);
    expect(Object.keys(debouncer.snapshot())).toEqual(["dev_1:battery_percent"]);
  });
});
