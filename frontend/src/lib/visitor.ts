/** 访客信息卡：设备文案映射 + 外部 IP 探测解析。
 *
 * 隐私约定：这里只处理「访客自己这一次请求」的信息，不写 localStorage、
 * 不发给后端、也不在模块里保留任何状态。
 */

import type { VisitorBrowser, VisitorDeviceType, VisitorOs } from "../api/types";
import { isSafeImageUrl } from "./theme";

export const PROBE_TIMEOUT_MS = 5000;

export const DEVICE_TYPE_LABELS: Record<VisitorDeviceType, string> = {
  desktop: "桌面",
  mobile: "手机",
  tablet: "平板",
  bot: "爬虫",
  unknown: "未知",
};

/** 系统与浏览器直接展示服务端识别到的名字；"unknown" 显示为「未知」。 */
export function osLabel(os: VisitorOs): string {
  return os === "unknown" ? "未知" : os;
}

export function browserLabel(browser: VisitorBrowser): string {
  return browser === "unknown" ? "未知" : browser;
}

/** IP 类文本（IPv4/IPv6）——只做形态收敛，不做归属判断。 */
const IP_LIKE = /^[0-9A-Fa-f:.]{3,45}$/;

function normalizeIp(value: string): string | null {
  const text = value.trim().replace(/^["']|["']$/g, "").trim();
  if (text === "") return null;
  // 探测服务常带换行/多余文字，取第一个看起来像 IP 的片段。
  const first = text.split(/\s+/)[0] ?? "";
  return IP_LIKE.test(first) ? first : null;
}

/** 同时兼容纯文本（`203.0.113.7` / icanhazip）与 JSON（`{"ip":"..."}` / ip.sb）。 */
export function parseProbeIp(raw: string): string | null {
  const text = raw.trim();
  if (text === "") return null;
  if (text.startsWith("{")) {
    try {
      const parsed: unknown = JSON.parse(text);
      if (typeof parsed === "object" && parsed !== null && !Array.isArray(parsed)) {
        const ip = (parsed as Record<string, unknown>)["ip"];
        if (typeof ip === "string") {
          const normalized = normalizeIp(ip);
          if (normalized !== null) return normalized;
        }
      }
    } catch {
      // 不是合法 JSON：退回到纯文本解析。
    }
  }
  return normalizeIp(text);
}

/** 探测「出口 IP」。失败（CORS/超时/非 2xx/内容不认识）一律返回 null。 */
export async function fetchProbeIp(
  url: string,
  timeoutMs: number = PROBE_TIMEOUT_MS,
): Promise<string | null> {
  const target = url.trim();
  if (!isSafeImageUrl(target)) return null;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(target, {
      headers: { Accept: "text/plain, application/json" },
      signal: controller.signal,
      credentials: "omit",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (!response.ok) return null;
    return parseProbeIp(await response.text());
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/** 两个 IP 是否可判定为不一致（任一为空时不提示）。 */
export function ipsDiffer(left: string | null, right: string | null): boolean {
  if (left === null || right === null) return false;
  return left.trim().toLowerCase() !== right.trim().toLowerCase();
}
