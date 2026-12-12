/** 公开 API 客户端：轮询（阶段 3），带 ETag 与超时。
 *
 * SSE 在阶段 4 实现；届时这里会新增 subscribe()，但**数据仍走同一份公开负载**。
 */

import type {
  PublicPayload,
  VisitorBrowser,
  VisitorDevice,
  VisitorDeviceType,
  VisitorOs,
  WhoamiPayload,
} from "./types";
import { isPrivacyPayload } from "./types";

export const PRESENCE_ENDPOINT = "/api/v1/public/presence";
export const REQUEST_TIMEOUT_MS = 8000;

/** 访客信息：公开、无鉴权，超时更短（失败就静默不显示）。 */
export const WHOAMI_ENDPOINT = "/api/v1/public/whoami";
export const WHOAMI_TIMEOUT_MS = 5000;

export type FetchOutcome =
  | { status: "updated"; payload: PublicPayload; etag: string | null }
  | { status: "not-modified" }
  | { status: "error"; error: string };

export async function fetchPresence(
  etag: string | null,
  endpoint: string = PRESENCE_ENDPOINT,
): Promise<FetchOutcome> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  const headers: Record<string, string> = { Accept: "application/json" };
  if (etag !== null) {
    headers["If-None-Match"] = etag;
  }
  try {
    const response = await fetch(endpoint, {
      headers,
      signal: controller.signal,
      credentials: "omit",
      cache: "no-store",
    });
    if (response.status === 304) {
      return { status: "not-modified" };
    }
    if (!response.ok) {
      return { status: "error", error: `HTTP ${String(response.status)}` };
    }
    const raw: unknown = await response.json();
    return {
      status: "updated",
      payload: parsePayload(raw),
      etag: response.headers.get("ETag"),
    };
  } catch (error) {
    const message = error instanceof Error ? error.message : "网络错误";
    return { status: "error", error: message };
  } finally {
    clearTimeout(timer);
  }
}

function asRecord(value: unknown, label: string): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new TypeError(`响应结构非法：${label}`);
  }
  return value as Record<string, unknown>;
}

/** 防御性解析：结构不符时直接报错，避免用半截数据渲染。
 *  真正的隐私过滤在服务端完成，这里只做类型校验。 */
export function parsePayload(raw: unknown): PublicPayload {
  const root = asRecord(raw, "root");
  const presence = asRecord(root["presence"], "presence");
  if (typeof presence["label"] !== "string" || typeof presence["level"] !== "string") {
    throw new TypeError("响应结构非法：presence");
  }
  if (!Array.isArray(root["devices"])) {
    throw new TypeError("响应结构非法：devices");
  }
  if (isPrivacyPayload(raw as PublicPayload)) {
    return raw as PublicPayload;
  }
  const profile = asRecord(root["profile"], "profile");
  if (typeof profile["nickname"] !== "string" && profile["nickname"] !== null) {
    throw new TypeError("响应结构非法：profile");
  }
  return raw as PublicPayload;
}

const DEVICE_TYPES: readonly VisitorDeviceType[] = ["desktop", "mobile", "tablet", "bot", "unknown"];
const VISITOR_OS: readonly VisitorOs[] = ["Windows", "macOS", "Linux", "Android", "iOS", "unknown"];
const VISITOR_BROWSERS: readonly VisitorBrowser[] = [
  "Chrome",
  "Edge",
  "Firefox",
  "Safari",
  "unknown",
];

function pickEnum<T extends string>(value: unknown, allowed: readonly T[]): T {
  return typeof value === "string" && (allowed as readonly string[]).includes(value)
    ? (value as T)
    : allowed[allowed.length - 1] ?? ("unknown" as T);
}

/** 防御性解析 whoami 响应；形状不对返回 null（调用方静默降级）。 */
export function parseWhoami(raw: unknown): WhoamiPayload | null {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return null;
  const root = raw as Record<string, unknown>;
  if (root["ok"] !== true) return null;

  const rawIp = root["ip"];
  const ip = typeof rawIp === "string" && rawIp.trim() !== "" ? rawIp.trim() : null;

  const rawDevice = root["device"];
  const device: Record<string, unknown> =
    typeof rawDevice === "object" && rawDevice !== null && !Array.isArray(rawDevice)
      ? (rawDevice as Record<string, unknown>)
      : {};
  const parsedDevice: VisitorDevice = {
    type: pickEnum(device["type"], DEVICE_TYPES),
    os: pickEnum(device["os"], VISITOR_OS),
    browser: pickEnum(device["browser"], VISITOR_BROWSERS),
  };

  const rawProbe = root["probe_url"];
  return {
    ok: true,
    ip,
    device: parsedDevice,
    probe_url: typeof rawProbe === "string" ? rawProbe.trim() : "",
  };
}

/** 读取访客自身信息（一次请求、5 秒超时）；任何失败都返回 null，由调用方静默隐藏。 */
export async function fetchWhoami(endpoint: string = WHOAMI_ENDPOINT): Promise<WhoamiPayload | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), WHOAMI_TIMEOUT_MS);
  try {
    const response = await fetch(endpoint, {
      headers: { Accept: "application/json" },
      signal: controller.signal,
      credentials: "omit",
      cache: "no-store",
    });
    if (!response.ok) return null;
    return parseWhoami(await response.json());
  } catch {
    // 超时/断网/结构异常：静默降级，不打扰访客，也不影响主体渲染。
    return null;
  } finally {
    clearTimeout(timer);
  }
}
