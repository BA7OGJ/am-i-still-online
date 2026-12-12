/**
 * 展示层去抖（docs/12：数值必须稳定够久才上屏）。
 *
 * 为什么放在前端而不是服务端：这些抖动来自采集器本身（电量 99↔98、CPU 个位数跳动），
 * 服务端存的是"事实"，页面要的是"稳定观感"。服务端只下发节拍参数
 * （`page.debounce_seconds` / `page.debounce_threshold_percent`），由页面决定何时上屏。
 *
 * 规则（两条同时满足才挡住一次更新）：
 * 1. 变化幅度小于阈值百分比 → 视为抖动，忽略；
 * 2. 新值还没稳定够 `debounce_seconds` → 先不上屏，继续用旧值。
 *
 * 非数值字段（字符串、布尔、前台结构）不参与阈值判断，但仍要求"连续两次相同"才切换，
 * 避免前台应用在两个窗口间快速切换导致卡片闪动。
 */

import type { FieldValue, PageSettings, PublicDevice, PublicPayload } from "../api/types";

export const DEFAULT_DEBOUNCE_SECONDS = 8;
export const DEFAULT_THRESHOLD_PERCENT = 3;

export interface DebounceConfig {
  enabled: boolean;
  seconds: number;
  thresholdPercent: number;
}

export function debounceConfig(page: PageSettings | undefined): DebounceConfig {
  const rawSeconds = page?.debounce_seconds;
  const rawThreshold = page?.debounce_threshold_percent;
  return {
    enabled: page?.debounce_enabled ?? true,
    seconds:
      typeof rawSeconds === "number" && Number.isFinite(rawSeconds)
        ? Math.max(0, rawSeconds)
        : DEFAULT_DEBOUNCE_SECONDS,
    thresholdPercent:
      typeof rawThreshold === "number" && Number.isFinite(rawThreshold)
        ? Math.max(0, rawThreshold)
        : DEFAULT_THRESHOLD_PERCENT,
  };
}

/** 百分比相对变化；基准为 0 时退化成"是否相等"，避免除零把一切都判成抖动。 */
export function relativeChange(previous: number, next: number): number {
  if (previous === next) return 0;
  if (previous === 0) return 100;
  return Math.abs(next - previous) / Math.abs(previous) * 100;
}

interface PendingValue {
  value: FieldValue;
  firstSeenAt: number;
}

/**
 * 逐字段保持"已上屏值"，直到新值稳定够久或变化幅度超过阈值。
 *
 * 用法：`const shown = debouncer.apply(payload, nowMs)`，把返回值交给渲染。
 * 每个字段独立判定；设备消失或字段消失时直接跟随（不存在"卡住旧设备"的问题）。
 */
export class DisplayDebouncer {
  private readonly shown = new Map<string, FieldValue>();
  private readonly pending = new Map<string, PendingValue>();

  constructor(private config: DebounceConfig) {}

  setConfig(config: DebounceConfig): void {
    this.config = config;
  }

  private decide(
    key: string,
    previous: FieldValue,
    next: FieldValue,
    nowMs: number,
  ): FieldValue {
    if (previous === next) {
      this.pending.delete(key);
      return previous;
    }

    const bothNumbers = typeof previous === "number" && typeof next === "number";
    if (!this.config.enabled) return next;

    // 数值抖动：变化太小直接忽略，连 pending 都不用记。
    if (
      bothNumbers &&
      relativeChange(previous as number, next as number) < this.config.thresholdPercent
    ) {
      return previous;
    }

    if (this.config.seconds <= 0) {
      this.pending.delete(key);
      return next;
    }

    const pending = this.pending.get(key);
    if (pending === undefined || pending.value !== next) {
      this.pending.set(key, { value: next, firstSeenAt: nowMs });
      // 变化够大但还没稳定：先继续显示旧值。
      return previous;
    }

    if (nowMs - pending.firstSeenAt >= this.config.seconds * 1000) {
      this.pending.delete(key);
      return next;
    }
    return previous;
  }

  apply(payload: PublicPayload, nowMs: number = Date.now()): PublicPayload {
    const devices = payload.devices.map((device) => this.applyDevice(device, nowMs));
    return { ...payload, devices };
  }

  private applyDevice(device: PublicDevice, nowMs: number): PublicDevice {
    const fields: Record<string, FieldValue> = {};
    for (const [key, next] of Object.entries(device.fields)) {
      const cacheKey = `${device.id}:${key}`;
      const previous = this.shown.get(cacheKey);
      if (previous === undefined) {
        this.shown.set(cacheKey, next);
        fields[key] = next;
        continue;
      }
      const decided = this.decide(cacheKey, previous, next, nowMs);
      this.shown.set(cacheKey, decided);
      fields[key] = decided;
    }
    // 字段消失（例如停用上报）时清理缓存，避免内存里残留旧设备/旧字段。
    for (const cacheKey of [...this.shown.keys()]) {
      if (cacheKey.startsWith(`${device.id}:`)) {
        const key = cacheKey.slice(device.id.length + 1);
        if (!(key in fields)) {
          this.shown.delete(cacheKey);
          this.pending.delete(cacheKey);
        }
      }
    }
    return { ...device, fields };
  }

  /** 供测试与调试：当前"已上屏"的值。 */
  snapshot(): Record<string, FieldValue> {
    return Object.fromEntries(this.shown);
  }
}
