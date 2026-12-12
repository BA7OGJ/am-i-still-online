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
  accent?: string;
  accent2?: string;
  background?: BackgroundKind;
  background_value?: string;
  overlay?: number;
  card_opacity?: number;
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
  updated_at: number;
}

export type PublicPayload = PublicPresence | PrivacyPayload;

export function isPrivacyPayload(payload: PublicPayload): payload is PrivacyPayload {
  return payload.privacy_mode === true;
}
