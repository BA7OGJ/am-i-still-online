/** 公开 API 的数据类型（对齐 docs/05-api-spec.md §5）。 */

export type PresenceLevel =
  | "likely_active"
  | "recently_active"
  | "no_clear_activity"
  | "unknown"
  | "private";

export type DeviceState =
  | "active"
  | "recently_active"
  | "idle"
  | "locked"
  | "offline"
  | "unknown";

export type Freshness = "fresh" | "stale" | "unknown";

export type ContactTone = "ok" | "warn" | "busy" | "none";

export type BackgroundKind = "gradient" | "color" | "image" | "none";

/** 主题模式：决定用哪套基础色板（浅色蓝粉白 / 深色）。 */
export type ThemeMode = "light" | "dark";

export interface Foreground {
  category: string;
  display_name?: string;
  /** 已由客户端本地清洗的窗口标题；服务端 public_options.show_window_title 关时不返回。 */
  title?: string;
}

/** 公开字段值只可能是这些形态（服务端白名单保证）。 */
export type FieldValue = boolean | number | string | Foreground | null | undefined;

export interface PublicDevice {
  id: string;
  display_name: string;
  kind: string;
  platform: string;
  online: boolean;
  freshness: Freshness;
  last_seen_at: number | null;
  state: DeviceState;
  state_label: string;
  fields: Record<string, FieldValue>;
}

export interface ManualStatus {
  status: string;
  label: string;
  note: string | null;
  until: number | null;
}

export interface PresenceInfo {
  label: string;
  level: PresenceLevel;
  contact_hint: string | null;
  tone: ContactTone;
  manual: ManualStatus | null;
  computed_at: number;
}

export interface Profile {
  nickname: string | null;
  avatar_url: string | null;
  avatar_text: string | null;
  bio: string | null;
}

export interface TimelineEvent {
  at: number;
  text: string;
}

export interface PublicTheme {
  /** 基础色板；缺省按浅色处理。 */
  mode?: ThemeMode;
  accent?: string;
  accent2?: string;
  background?: BackgroundKind;
  background_value?: string;
  overlay?: number;
  card_opacity?: number;
}

/** PSK Reporter 展示位配置（所有者在管理台配置，公开页只按它渲染）。 */
export interface PskReportSettings {
  enabled: boolean;
  title: string;
  note: string;
  /** 外链地址；字段名用 `link` —— 公开负载里禁止出现 `url` 键（隐私不变量）。 */
  link: string;
}

/** 访客信息卡配置；`probe_url` 是公开探测服务地址，空表示不探测。 */
export interface VisitorCardSettings {
  enabled: boolean;
  probe_url: string;
}

/** 公开页外观/注入配置（服务端 `ui` 组；隐私模式下同样下发）。 */
export interface UiSettings {
  glass: boolean;
  /** "" 或 http(s) 图片地址；空时回退到主题背景。 */
  background_image: string;
  custom_css: string;
  custom_js: string;
  footer_text: string;
  pskreport: PskReportSettings;
  visitor_card: VisitorCardSettings;
}

export type VisitorDeviceType = "desktop" | "mobile" | "tablet" | "bot" | "unknown";
export type VisitorOs = "Windows" | "macOS" | "Linux" | "Android" | "iOS" | "unknown";
export type VisitorBrowser = "Chrome" | "Edge" | "Firefox" | "Safari" | "unknown";

export interface VisitorDevice {
  type: VisitorDeviceType;
  os: VisitorOs;
  browser: VisitorBrowser;
}

/** `GET /api/v1/public/whoami`：只描述当前访客自己的请求，前端不做缓存、不上报。 */
export interface WhoamiPayload {
  ok: boolean;
  ip: string | null;
  device: VisitorDevice;
  probe_url: string;
}

/** 公开页的刷新/去抖配置（服务端 `public_page` 设置组；隐私模式下也会下发）。 */
export interface PageSettings {
  poll_seconds?: number;
  debounce_enabled?: boolean;
  debounce_seconds?: number;
  debounce_threshold_percent?: number;
}

export interface PublicPresence {
  profile: Profile;
  presence: PresenceInfo;
  devices: PublicDevice[];
  timeline: TimelineEvent[] | null;
  theme?: PublicTheme;
  page?: PageSettings;
  /** 外观/注入配置；旧版后端可能没有这个字段。 */
  ui?: UiSettings;
  updated_at: number;
  privacy_mode?: false;
}

export interface PrivacyPayload {
  privacy_mode: true;
  presence: PresenceInfo;
  devices: PublicDevice[];
  timeline: null;
  theme?: PublicTheme;
  page?: PageSettings;
  /** 隐私模式下仍下发外观配置（提示页也要按所有者设定渲染）。 */
  ui?: UiSettings;
  updated_at: number;
}

export type PublicPayload = PublicPresence | PrivacyPayload;

export function isPrivacyPayload(payload: PublicPayload): payload is PrivacyPayload {
  return payload.privacy_mode === true;
}
