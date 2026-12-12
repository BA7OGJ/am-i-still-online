/** 合成测试数据（不使用任何真实设备数据）。 */

import type { StatusRules } from "../src/admin/api";
import type { PublicPayload, PublicPresence, UiSettings, WhoamiPayload } from "../src/api/types";

const NOW = 1_700_000_000;

/** 外观配置：默认全关，避免给旧用例引入额外请求/节点。 */
export function makeUi(overrides: Partial<UiSettings> = {}): UiSettings {
  const base: UiSettings = {
    glass: false,
    background_image: "",
    custom_css: "",
    custom_js: "",
    footer_text: "",
    pskreport: { enabled: false, title: "PSK Reporter", note: "", link: "" },
    visitor_card: { enabled: false, probe_url: "" },
  };
  return { ...base, ...overrides };
}

/** `/public/whoami` 的合成响应。 */
export function makeWhoami(overrides: Partial<WhoamiPayload> = {}): WhoamiPayload {
  const base: WhoamiPayload = {
    ok: true,
    ip: "203.0.113.7",
    device: { type: "desktop", os: "Windows", browser: "Chrome" },
    probe_url: "",
  };
  return { ...base, ...overrides };
}

export function makePresence(overrides: Partial<PublicPresence> = {}): PublicPresence {
  const base: PublicPresence = {
    profile: {
      nickname: "森林",
      avatar_url: null,
      avatar_text: "森",
      bio: "现在可能在忙，发消息我会尽快看",
    },
    presence: {
      label: "很可能正在使用设备",
      level: "likely_active",
      contact_hint: "电脑正在使用，可能会看到消息",
      tone: "warn",
      manual: null,
      computed_at: NOW,
    },
    devices: [
      {
        id: "dev_win01",
        display_name: "Windows 主机",
        kind: "desktop",
        platform: "windows",
        online: true,
        freshness: "fresh",
        last_seen_at: NOW,
        state: "active",
        state_label: "正在使用",
        fields: {
          cpu_percent: 12.5,
          memory_percent: 61.2,
          keyboard_last_1m: 41,
          uptime_seconds: 86412,
          foreground: { category: "work", display_name: "App A" },
        },
      },
      {
        id: "dev_phone",
        display_name: "手机",
        kind: "phone",
        platform: "android",
        online: true,
        freshness: "stale",
        last_seen_at: NOW - 640,
        state: "recently_active",
        state_label: "最近使用过",
        fields: {
          battery_percent: 72,
          charging: false,
          network_type: "mobile",
          screen_on: false,
        },
      },
      {
        id: "dev_laptop",
        display_name: "笔记本",
        kind: "laptop",
        platform: "linux",
        online: false,
        freshness: "unknown",
        last_seen_at: NOW - 9800,
        state: "offline",
        state_label: "离线",
        fields: {},
      },
    ],
    timeline: null,
    // 与服务端新的默认值一致：浅色蓝粉白（mode 决定基础色板）
    theme: {
      mode: "light",
      accent: "#4f7cf7",
      accent2: "#f48fb1",
      background: "gradient",
      background_value: "linear-gradient(160deg, #f7faff 0%, #fdf3f8 55%, #eef3ff 100%)",
      overlay: 0.08,
      card_opacity: 0.92,
    },
    updated_at: NOW,
  };
  return { ...base, ...overrides };
}

/** 收缩后的 Linux 笔记本：四项状态齐全（在线、电量、电源模式、运行时长）。 */
export function makeLinuxLaptop(): PublicPresence["devices"][number] {
  return {
    id: "dev_linux01",
    display_name: "Linux 笔记本",
    kind: "laptop",
    platform: "linux",
    online: true,
    freshness: "fresh",
    last_seen_at: NOW,
    state: "active",
    state_label: "正在使用",
    fields: {
      online: true,
      uptime_seconds: 4269,
      battery_percent: 51,
      charging: false,
      power_mode: "power-saver",
      network_type: "wifi",
    },
  };
}

/** 单台设备：用于覆盖 state_label 等由所有者自定义的文案。 */
export function makeDevice(
  overrides: Partial<PublicPresence["devices"][number]> = {},
): PublicPresence["devices"][number] {
  return { ...makeLinuxLaptop(), ...overrides };
}

export const PRIVACY_PAYLOAD: PublicPayload = {
  privacy_mode: true,
  presence: {
    label: "隐私模式：暂不展示详细状态",
    level: "private",
    contact_hint: null,
    tone: "none",
    manual: null,
    computed_at: NOW,
  },
  devices: [],
  timeline: null,
  theme: { mode: "light", accent: "#4f7cf7" },
  updated_at: NOW,
};

/** 管理端 `status_rules` 的合成设置：与后端 seed 一致的两条默认规则。 */
export function makeStatusRules(overrides: Partial<StatusRules> = {}): StatusRules {
  const base: StatusRules = {
    enabled: true,
    rules: [
      { field: "keyboard_avg_kpm", op: ">=", value: 120, text: "奋笔疾书", tone: "ok" },
      { field: "keyboard_avg_kpm", op: "<", value: 10, text: "干不动一点", tone: "warn" },
    ],
  };
  const rules = (overrides.rules ?? base.rules).map((rule) => ({ ...rule }));
  return { ...base, ...overrides, rules };
}
