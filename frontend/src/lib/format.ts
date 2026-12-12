/** 展示格式化工具。所有时间参数为 Unix 秒。 */

import type { FieldValue, Foreground, PublicTheme } from "../api/types";

export const DEVICE_ICONS: Record<string, string> = {
  desktop: "🖥️",
  laptop: "💻",
  phone: "📱",
  watch: "⌚",
  other: "🔲",
};

export const CATEGORY_LABELS: Record<string, string> = {
  work: "工作",
  chat: "通信",
  entertainment: "娱乐",
  browse: "浏览",
  other: "其他",
};

export const CATEGORY_CLASS: Record<string, string> = {
  work: "",
  chat: "chat",
  entertainment: "entertainment",
  browse: "browse",
  other: "",
};

export const PLATFORM_LABELS: Record<string, string> = {
  windows: "Windows",
  linux: "Linux",
  macos: "macOS",
  android: "Android",
  ios: "iOS",
  other: "未知系统",
};

/** 电源模式（power-profiles-daemon 取值），服务端 enum 与 Linux 客户端一致。 */
export const POWER_MODE_LABELS: Record<string, string> = {
  performance: "性能",
  balanced: "均衡",
  "power-saver": "省电",
};

export const NETWORK_LABELS: Record<string, string> = {
  wifi: "Wi-Fi",
  wired: "有线",
  mobile: "移动数据",
  none: "无网络",
  unknown: "网络未知",
};

/** 键盘只展示等级，不展示具体次数（docs/12 §3）。
 *
 * 优先用键盘子通道的 1 分钟次数；没有次数但有客户端本地判定的布尔值
 * （`keyboard_active`，docs/11 §2 方式 B）时退回到它，避免整块显示「—」。
 */
export function keyboardLevel(
  count: number | null,
  active: boolean | null = null,
): string | null {
  if (count !== null) {
    if (count >= 30) return "活跃";
    if (count >= 5) return "一般";
    return "很少";
  }
  if (active === null) return null;
  return active ? "活跃" : "很少";
}

export function asNumber(value: FieldValue): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function asBoolean(value: FieldValue): boolean | null {
  return typeof value === "boolean" ? value : null;
}

export function asString(value: FieldValue): string | null {
  return typeof value === "string" ? value : null;
}

/** 前台结构来自服务端，这里按 unknown 解析，避免信任任何形状。 */
export function asForeground(value: unknown): Foreground | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  const record = value as Record<string, unknown>;
  const category = record["category"];
  if (typeof category !== "string") return null;
  const displayName = record["display_name"];
  const result: Foreground = { category };
  if (typeof displayName === "string") {
    result.display_name = displayName;
  }
  const title = record["title"];
  if (typeof title === "string" && title.length > 0) {
    result.title = title;
  }
  return result;
}

export function fmtAgo(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds)) return "—";
  const value = Math.max(0, Math.floor(seconds));
  if (value < 60) return `${String(value)} 秒前`;
  if (value < 3600) return `${String(Math.floor(value / 60))} 分钟前`;
  if (value < 86400) return `${String(Math.floor(value / 3600))} 小时前`;
  return `${String(Math.floor(value / 86400))} 天前`;
}

/** 超过 10 分钟改用绝对时间，避免「50 分钟前」这种读起来费劲的相对时间。 */
export function fmtRelativeOrClock(updatedAt: number, nowMs: number): string {
  const nowSeconds = Math.floor(nowMs / 1000);
  const diff = Math.max(0, nowSeconds - updatedAt);
  if (diff > 600) {
    return formatClock(updatedAt);
  }
  return fmtAgo(diff);
}

export function formatClock(unixSeconds: number): string {
  const date = new Date(unixSeconds * 1000);
  const hours = String(date.getHours()).padStart(2, "0");
  const minutes = String(date.getMinutes()).padStart(2, "0");
  return `${hours}:${minutes}`;
}

export function fmtUptime(seconds: number | null): string {
  if (seconds === null) return "—";
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  return days > 0 ? `${String(days)} 天 ${String(hours)} 小时` : `${String(hours)} 小时`;
}

export const VISIBILITY_HINT: Record<string, string> = {
  likely_active: "较可能",
  recently_active: "不确定",
  no_clear_activity: "较少",
  unknown: "无法判断",
  private: "—",
};

export function presenceDotClass(level: string): string {
  switch (level) {
    case "likely_active":
      return "active";
    case "recently_active":
      return "recent";
    case "no_clear_activity":
      return "idle";
    default:
      return "unknown";
  }
}

export function deviceDotClass(state: string): string {
  switch (state) {
    case "active":
      return "active";
    case "recently_active":
      return "recent";
    case "idle":
      return "idle";
    case "locked":
      return "locked";
    case "offline":
      return "offline";
    default:
      return "unknown";
  }
}

export function deviceTagClass(state: string): string {
  switch (state) {
    case "active":
      return "active";
    case "recently_active":
      return "recent";
    case "locked":
      return "locked";
    case "offline":
      return "offline";
    case "unknown":
      return "unknown";
    default:
      return "";
  }
}

/** 主题来自服务端，这里只做展示侧的兜底。 */
export function themeOrDefault(theme: PublicTheme | undefined): PublicTheme {
  return theme ?? {};
}
