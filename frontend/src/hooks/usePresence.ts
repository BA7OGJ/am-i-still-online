/** 公开状态轮询（阶段 3）。SSE 在阶段 4 接入，届时保持同样的数据结构。 */

import { useCallback, useEffect, useRef, useState } from "preact/hooks";

import { fetchPresence } from "../api/client";
import type { PublicPayload } from "../api/types";
import { isPrivacyPayload } from "../api/types";

export const POLL_INTERVAL_MS = 15_000;
/** 服务端可下发 3–300 秒；前端再夹一次，避免配置写坏把浏览器打爆。 */
export const MIN_POLL_MS = 3_000;
export const MAX_POLL_MS = 300_000;

/** 只存主题偏好，不存任何设备数据；隐私模式触发时清空。 */
const CACHE_PREFIX = "presence:";

export function clearLocalCaches(): void {
  try {
    const keys: string[] = [];
    for (let index = 0; index < localStorage.length; index += 1) {
      const key = localStorage.key(index);
      if (key !== null && key.startsWith(CACHE_PREFIX)) {
        keys.push(key);
      }
    }
    for (const key of keys) {
      localStorage.removeItem(key);
    }
  } catch {
    // localStorage 可能被禁用（隐私模式），忽略即可。
  }
}

export interface PresenceState {
  payload: PublicPayload | null;
  error: string | null;
  lastSuccessAt: number | null;
  refresh: () => void;
}

export function clampPollMs(seconds: number | undefined): number {
  if (typeof seconds !== "number" || !Number.isFinite(seconds)) return POLL_INTERVAL_MS;
  return Math.min(MAX_POLL_MS, Math.max(MIN_POLL_MS, Math.round(seconds * 1000)));
}

export function usePresence(pollIntervalMs: number = POLL_INTERVAL_MS): PresenceState {
  const [payload, setPayload] = useState<PublicPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lastSuccessAt, setLastSuccessAt] = useState<number | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);
  const etagRef = useRef<string | null>(null);

  const load = useCallback(async () => {
    const outcome = await fetchPresence(etagRef.current);
    if (outcome.status === "not-modified") {
      setError(null);
      setLastSuccessAt(Date.now());
      return;
    }
    if (outcome.status === "updated") {
      if (isPrivacyPayload(outcome.payload)) {
        clearLocalCaches();
      }
      etagRef.current = outcome.etag;
      setPayload(outcome.payload);
      setError(null);
      setLastSuccessAt(Date.now());
      return;
    }
    setError(outcome.error);
  }, []);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    const schedule = (): void => {
      timer = window.setTimeout(() => {
        void tick();
      }, pollIntervalMs);
    };

    const tick = async (): Promise<void> => {
      if (document.visibilityState === "hidden") {
        // 页面隐藏时暂停请求，恢复可见时立即补一次。
        schedule();
        return;
      }
      await load();
      if (!cancelled) {
        schedule();
      }
    };

    const onVisibilityChange = (): void => {
      if (document.visibilityState !== "visible") return;
      if (timer !== undefined) {
        window.clearTimeout(timer);
        timer = undefined;
      }
      void tick();
    };

    void tick();
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      cancelled = true;
      if (timer !== undefined) {
        window.clearTimeout(timer);
      }
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [load, pollIntervalMs, refreshToken]);

  const refresh = useCallback(() => {
    setRefreshToken((value) => value + 1);
  }, []);

  return { payload, error, lastSuccessAt, refresh };
}
