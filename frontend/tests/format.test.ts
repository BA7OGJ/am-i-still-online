import { describe, expect, it } from "vitest";

import {
  asBoolean,
  asForeground,
  asNumber,
  asString,
  deviceDotClass,
  deviceTagClass,
  fmtAgo,
  fmtRelativeOrClock,
  fmtUptime,
  formatClock,
  keyboardLevel,
  presenceDotClass,
} from "../src/lib/format";

describe("fmtAgo", () => {
  it("按秒/分/时/天分级", () => {
    expect(fmtAgo(0)).toBe("0 秒前");
    expect(fmtAgo(59)).toBe("59 秒前");
    expect(fmtAgo(60)).toBe("1 分钟前");
    expect(fmtAgo(3600)).toBe("1 小时前");
    expect(fmtAgo(86400)).toBe("1 天前");
  });

  it("缺失与非法值返回占位符", () => {
    expect(fmtAgo(null)).toBe("—");
    expect(fmtAgo(Number.NaN)).toBe("—");
  });
});

describe("fmtRelativeOrClock", () => {
  it("10 分钟内用相对时间，超过用绝对时间", () => {
    const nowMs = 1_700_000_000_000;
    expect(fmtRelativeOrClock(nowMs / 1000 - 120, nowMs)).toBe("2 分钟前");
    expect(fmtRelativeOrClock(nowMs / 1000 - 3600, nowMs)).toMatch(/^\d{2}:\d{2}$/);
  });
});

describe("misc format", () => {
  it("运行时长", () => {
    expect(fmtUptime(null)).toBe("—");
    expect(fmtUptime(3600)).toBe("1 小时");
    expect(fmtUptime(90000)).toBe("1 天 1 小时");
  });

  it("键盘只看等级，不显示次数", () => {
    expect(keyboardLevel(null)).toBeNull();
    expect(keyboardLevel(0)).toBe("很少");
    expect(keyboardLevel(5)).toBe("一般");
    expect(keyboardLevel(30)).toBe("活跃");
  });

  it("只有键盘活跃布尔值时用它兜底（docs/11 方式 B）", () => {
    expect(keyboardLevel(null, true)).toBe("活跃");
    expect(keyboardLevel(null, false)).toBe("很少");
    expect(keyboardLevel(null, null)).toBeNull();
    // 有次数时仍以次数为准，布尔值不覆盖等级。
    expect(keyboardLevel(0, true)).toBe("很少");
  });

  it("时间格式化补零", () => {
    const timestamp = new Date(2026, 0, 1, 9, 5, 0).getTime() / 1000;
    expect(formatClock(timestamp)).toBe("09:05");
  });
});

describe("字段解析", () => {
  it("基础类型", () => {
    expect(asNumber(12.5)).toBe(12.5);
    expect(asNumber("12")).toBeNull();
    expect(asBoolean(true)).toBe(true);
    expect(asString("wifi")).toBe("wifi");
    expect(asNumber(undefined)).toBeNull();
  });

  it("前台结构只接受 category + display_name", () => {
    expect(asForeground({ category: "work", display_name: "App A" })).toEqual({
      category: "work",
      display_name: "App A",
    });
    expect(asForeground({ category: "work" })).toEqual({ category: "work" });
    expect(asForeground({ display_name: "App A" })).toBeNull();
    expect(asForeground("work")).toBeNull();
    expect(asForeground(null)).toBeNull();
  });
});

describe("状态到样式映射", () => {
  it("总体状态", () => {
    expect(presenceDotClass("likely_active")).toBe("active");
    expect(presenceDotClass("recently_active")).toBe("recent");
    expect(presenceDotClass("no_clear_activity")).toBe("idle");
    expect(presenceDotClass("unknown")).toBe("unknown");
    expect(presenceDotClass("private")).toBe("unknown");
  });

  it("设备状态", () => {
    expect(deviceDotClass("active")).toBe("active");
    expect(deviceDotClass("locked")).toBe("locked");
    expect(deviceDotClass("offline")).toBe("offline");
    expect(deviceTagClass("active")).toBe("active");
    expect(deviceTagClass("idle")).toBe("");
  });
});
