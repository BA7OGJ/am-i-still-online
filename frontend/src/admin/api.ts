/**
 * 管理端 API 客户端（**只依赖 HTTP，不依赖任何前端框架或公共页代码**）。
 *
 * 设计要点：
 * 1. 只在这里拼 URL 与解析响应，视图层只拿到结构化数据；
 * 2. 认证统一走 `Authorization: Bearer <admin token>`，由本模块注入；
 * 3. 后端错误体形如 `{error: {code, message}}`，这里统一成 {@link ApiError}；
 * 4. 所有类型定义都在本文件内，**不 import 公共页的 types**，两端可独立发布。
 */

const BASE = "/api/v1/admin";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export interface AdminSession {
  ok: boolean;
  stage: number;
  server_time: number;
  device_count: number;
  privacy_mode: boolean;
  capabilities: string[];
}

export type DeviceKind = "phone" | "desktop" | "laptop" | "other" | "watch";
export type DevicePlatform =
  | "windows"
  | "linux"
  | "android"
  | "ios"
  | "macos"
  | "legacy"
  | "other";

export interface DeviceToken {
  id: string;
  prefix: string;
  created_at: number;
  revoked_at: number | null;
  expires_at: number | null;
  last_used_at: number | null;
}

export interface AdminDevice {
  id: string;
  slug: string;
  display_name: string;
  kind: string;
  platform: string;
  enabled: boolean;
  visible_public: boolean;
  sort_order: number;
  created_at: number;
  last_seen_at: number | null;
  /** 服务端下发的在线判定；旧后端可能没有这个字段，心跳组件会退回按 last_seen_at 估算。 */
  online?: boolean;
  /** 该设备最新字段值（结构随字段定义变化，管理台只做透传，不渲染）。 */
  fields?: Record<string, unknown>;
  tokens: DeviceToken[];
}

export interface DeviceCreatePayload {
  slug: string;
  display_name: string;
  kind?: DeviceKind;
  platform?: DevicePlatform;
  sort_order?: number;
}

export interface DevicePatchPayload {
  display_name?: string;
  enabled?: boolean;
  visible_public?: boolean;
  sort_order?: number;
}

export interface ManualStatusValue {
  status: "available" | "busy" | "resting" | "later" | "do_not_disturb";
  note?: string | null;
  until?: number | null;
}

export interface AdminPresence {
  manual: { status: string; note: string | null; until: number | null } | null;
  auto_status: string;
  auto_computed_at: number;
  privacy_mode: boolean;
}

export type SettingsMap = Record<string, Record<string, unknown>>;

/**
 * 在线状态文案规则（`settings.status_rules`）。
 *
 * 只做「文案替换」：按数组顺序匹配，**首个命中**的规则把设备卡片的 `state_label`
 * 换成 `text`；只在字段新鲜时生效。前端不实现匹配，只负责编辑与前置校验。
 */
export type StatusRuleField =
  | "keyboard_avg_kpm"
  | "keyboard_rate_kpm"
  | "keyboard_last_1m"
  | "cpu_percent"
  | "memory_percent"
  | "battery_percent"
  | "disk_percent"
  | "uptime_seconds";

export type StatusRuleOp = ">" | ">=" | "<" | "<=" | "==" | "!=";

/** 色调只影响配色；未识别的值由后端拒收，前端给下拉白名单。 */
export type StatusRuleTone = "ok" | "warn" | "busy" | "none";

export type StatusRule = {
  field: StatusRuleField;
  op: StatusRuleOp;
  value: number;
  text: string;
  tone: StatusRuleTone;
};

export type StatusRules = {
  enabled: boolean;
  rules: StatusRule[];
};

/** 主题模式：浅色（默认，蓝粉白）/ 深色。 */
export type ThemeMode = "light" | "dark";

/** `settings.theme` 的整组形状（服务端是整组替换语义）。 */
export type ThemeSettings = {
  mode: ThemeMode;
  accent: string;
  accent2: string;
  background: string;
  background_value: string;
  overlay: number;
  card_opacity: number;
};

/** `GET /api/v1/public/version`（公开，无需 Token）的响应。 */
export interface ServerVersion {
  name: string;
  version: string;
  api: string;
  commit: string | null;
  built_at: string | null;
}

/** 键值（字段定义）。privacy: public 公开 / private 存但不公开 / hidden 停用。 */
export type FieldPrivacy = "public" | "private" | "hidden";

export interface FieldDefinition {
  key: string;
  label: string;
  value_type: string;
  unit: string | null;
  icon: string | null;
  privacy: FieldPrivacy;
  enum_values: string[] | null;
  ttl_seconds: number;
  min_interval_seconds: number;
  builtin: boolean;
}

export interface FieldPatchPayload {
  label?: string;
  privacy?: FieldPrivacy;
  ttl_seconds?: number;
  min_interval_seconds?: number;
}

export interface AdminApi {
  session(): Promise<AdminSession>;
  listDevices(): Promise<AdminDevice[]>;
  createDevice(payload: DeviceCreatePayload): Promise<{ device: AdminDevice; token: string }>;
  patchDevice(id: string, payload: DevicePatchPayload): Promise<AdminDevice>;
  createToken(deviceId: string): Promise<{ token: string; token_id: string; prefix: string }>;
  revokeToken(tokenId: string): Promise<void>;
  getSettings(): Promise<SettingsMap>;
  putSetting(key: string, value: Record<string, unknown>): Promise<void>;
  getVersion(): Promise<ServerVersion>;
  listFields(): Promise<FieldDefinition[]>;
  patchField(key: string, payload: FieldPatchPayload): Promise<FieldDefinition>;
  deleteField(key: string): Promise<{ removed_values: number }>;
  getPresence(): Promise<AdminPresence>;
  setManual(value: ManualStatusValue): Promise<void>;
  clearManual(): Promise<void>;
  setPrivacyMode(enabled: boolean): Promise<void>;
  setPauseReporting(paused: boolean): Promise<void>;
}

/** 把响应统一解成数据或 {@link ApiError}（管理端与公开端共用）。 */
async function parseResponse<T>(response: Response): Promise<T> {
  if (response.status === 204) {
    return undefined as T;
  }
  let data: unknown = null;
  const text = await response.text();
  if (text.length > 0) {
    try {
      data = JSON.parse(text) as unknown;
    } catch {
      data = null;
    }
  }
  if (!response.ok) {
    const error = (data as { error?: { code?: string; message?: string } } | null)?.error;
    throw new ApiError(
      response.status,
      error?.code ?? "http_error",
      error?.message ?? `请求失败（HTTP ${String(response.status)}）`,
    );
  }
  return data as T;
}

async function request<T>(
  token: string,
  path: string,
  init: { method?: string; body?: unknown } = {},
): Promise<T> {
  const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
  let payload: string | undefined;
  if (init.body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(init.body);
  }
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, {
      method: init.method ?? "GET",
      headers,
      body: payload,
    });
  } catch {
    throw new ApiError(0, "network_error", "无法连接服务端");
  }
  return parseResponse<T>(response);
}

/** 公开接口：不带 Token（版本号这类信息本来就在公开页可见）。 */
async function requestPublic<T>(path: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { method: "GET" });
  } catch {
    throw new ApiError(0, "network_error", "无法连接服务端");
  }
  return parseResponse<T>(response);
}

export function createApi(token: string): AdminApi {
  const call = <T>(path: string, init?: { method?: string; body?: unknown }) =>
    request<T>(token, path, init);

  return {
    session: () => call<AdminSession>("/session"),
    listDevices: async () => (await call<{ devices: AdminDevice[] }>("/devices")).devices,
    createDevice: (payload) =>
      call<{ device: AdminDevice; token: string }>("/devices", {
        method: "POST",
        body: payload,
      }),
    patchDevice: async (id, payload) =>
      (
        await call<{ device: AdminDevice }>(`/devices/${id}`, {
          method: "PATCH",
          body: payload,
        })
      ).device,
    createToken: (deviceId) =>
      call<{ token: string; token_id: string; prefix: string }>(
        `/devices/${deviceId}/tokens`,
        { method: "POST", body: {} },
      ),
    revokeToken: async (tokenId) => {
      await call<{ ok: boolean }>(`/tokens/${tokenId}/revoke`, { method: "POST", body: {} });
    },
    getSettings: async () => (await call<{ settings: SettingsMap }>("/settings")).settings,
    putSetting: async (key, value) => {
      await call<{ ok: boolean }>(`/settings/${key}`, { method: "PUT", body: { value } });
    },
    getVersion: () => requestPublic<ServerVersion>("/api/v1/public/version"),
    listFields: async () => (await call<{ fields: FieldDefinition[] }>("/fields")).fields,
    patchField: async (key, payload) =>
      (
        await call<{ ok: boolean; field: FieldDefinition }>(`/fields/${key}`, {
          method: "PATCH",
          body: payload,
        })
      ).field,
    deleteField: async (key) =>
      (
        await call<{ ok: boolean; key: string; removed_values: number }>(`/fields/${key}`, {
          method: "DELETE",
        })
      ),
    getPresence: () => call<AdminPresence>("/presence"),
    setManual: async (value) => {
      await call<{ ok: boolean }>("/presence/manual", { method: "PUT", body: value });
    },
    clearManual: async () => {
      await call<{ ok: boolean }>("/presence/manual", { method: "DELETE" });
    },
    setPrivacyMode: async (enabled) => {
      await call<{ ok: boolean }>("/controls/privacy-mode", {
        method: "POST",
        body: { enabled },
      });
    },
    setPauseReporting: async (paused) => {
      await call<{ ok: boolean }>("/controls/pause-reporting", {
        method: "POST",
        body: { enabled: paused },
      });
    },
  };
}
