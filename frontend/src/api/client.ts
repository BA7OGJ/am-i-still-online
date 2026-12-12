/** 公开 API 客户端：轮询（阶段 3），带 ETag 与超时。
 *
 * SSE 在阶段 4 实现；届时这里会新增 subscribe()，但**数据仍走同一份公开负载**。
 */

import type { PublicPayload } from "./types";
import { isPrivacyPayload } from "./types";

export const PRESENCE_ENDPOINT = "/api/v1/public/presence";
export const REQUEST_TIMEOUT_MS = 8000;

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
