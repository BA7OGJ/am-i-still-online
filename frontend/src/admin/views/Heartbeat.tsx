/**
 * 设备心跳心电图（纯展示组件）。
 *
 * 设计要点：
 * - 自己不请求、不读全局状态，只接收外部算好的 `beats`（检测到「上次心跳前进」的时刻），
 *   因此测试可以注入完全确定的时间序列；
 * - 最近 30 秒内的心跳画成 QRS 脉冲，其余位置画带轻微起伏的基线；
 * - 横向滚动只由 CSS 完成，`prefers-reduced-motion: reduce` 下停掉动画、只留静态折线；
 * - 不用 canvas，SVG 在深色背景下更清晰，也不需要处理 DPR。
 */

import { useEffect, useState } from "preact/hooks";

export interface HeartbeatProps {
  /** 检测到心跳前进的时刻（epoch ms，升序）；越靠后越新。 */
  beats?: number[];
  /** 在线设备数（由 Dashboard 从 /admin/devices 的 online 字段统计）。 */
  onlineCount: number;
  /** 设备总数，用来区分「无设备」和「离线」。 */
  deviceCount: number;
  /** 在线设备里最新的 last_seen_at（epoch 秒）；没有在线设备时传 null。 */
  lastSeenAt: number | null;
  /** 注入当前时刻（epoch ms），测试用；不传则组件内部每秒自增。 */
  now?: number;
  /** 覆盖 reduced-motion 探测，测试用；不传则读系统设置。 */
  reducedMotion?: boolean;
}

const VIEW_WIDTH = 600;
const VIEW_HEIGHT = 80;
const BASELINE = 44;
const SLOTS = 6;
const SLOT_WIDTH = VIEW_WIDTH / SLOTS;
/** 心跳多久没来就不再画脉冲（只留平线）。 */
const BEAT_TTL_MS = 30_000;

interface Vertex {
  x: number;
  y: number;
}

/** 平线：几段轻微起伏，避免看起来像一条尺子画的直线。 */
function flatVertices(from: number, to: number, phase: number, steps: number): Vertex[] {
  const points: Vertex[] = [];
  for (let index = 0; index <= steps; index += 1) {
    const x = from + ((to - from) * index) / steps;
    points.push({ x, y: BASELINE + Math.sin((x + phase) / 41) * 1.6 });
  }
  return points;
}

/** 一次 QRS 脉冲：P 小鼓包 → Q 下探 → R 尖峰 → S 回勾 → T 小鼓包。 */
function qrsVertices(start: number): Vertex[] {
  return [
    { x: start + 4, y: BASELINE },
    { x: start + 12, y: BASELINE - 5 },
    { x: start + 20, y: BASELINE },
    { x: start + 28, y: BASELINE + 3 },
    { x: start + 32, y: BASELINE + 12 },
    { x: start + 37, y: BASELINE - 36 },
    { x: start + 42, y: BASELINE + 18 },
    { x: start + 48, y: BASELINE },
    { x: start + 58, y: BASELINE - 8 },
    { x: start + 70, y: BASELINE },
    { x: start + SLOT_WIDTH, y: BASELINE },
  ];
}

export interface Waveform {
  points: string;
  vertices: number;
  activeBeats: number;
}

/**
 * 把心跳时刻转成 SVG 折线。
 * 窗口内的心跳按时间顺序占右侧的槽位，左侧空槽画平线；超过 30 秒的心跳不再显示脉冲。
 */
export function buildWaveform(beats: number[], nowMs: number): Waveform {
  const active = beats
    .filter((at) => Number.isFinite(at) && nowMs - at >= -1_000 && nowMs - at <= BEAT_TTL_MS)
    .sort((left, right) => left - right)
    .slice(-SLOTS);
  const vertices: Vertex[] = [];
  const firstBeatSlot = SLOTS - active.length;
  for (let slot = 0; slot < SLOTS; slot += 1) {
    const start = slot * SLOT_WIDTH;
    if (slot < firstBeatSlot) {
      vertices.push(...flatVertices(start, start + SLOT_WIDTH, slot * 17, 3));
    } else {
      // 脉冲前留一小段平线，视觉上更像心电图而不是连续锯齿。
      vertices.push({ x: start, y: BASELINE });
      vertices.push(...qrsVertices(start));
    }
  }
  return {
    points: vertices.map((point) => `${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(" "),
    vertices: vertices.length,
    activeBeats: active.length,
  };
}

export type HeartbeatState = "empty" | "offline" | "beating" | "idle";

export function heartbeatLabel(
  deviceCount: number,
  onlineCount: number,
  lastSeenAt: number | null,
  nowMs: number,
): string {
  if (deviceCount === 0) return "无设备";
  if (onlineCount === 0 || lastSeenAt === null) return "离线";
  const seconds = Math.max(0, Math.floor(nowMs / 1000 - lastSeenAt));
  if (seconds < 60) return `最后心跳 ${seconds} 秒前`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `最后心跳 ${minutes} 分钟前`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `最后心跳 ${hours} 小时前`;
  return `最后心跳 ${Math.floor(hours / 24)} 天前`;
}

function deriveState(
  deviceCount: number,
  onlineCount: number,
  lastSeenAt: number | null,
  activeBeats: number,
): HeartbeatState {
  if (deviceCount === 0) return "empty";
  if (onlineCount === 0 || lastSeenAt === null) return "offline";
  return activeBeats > 0 ? "beating" : "idle";
}

function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  });
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return undefined;
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = () => {
      setReduced(query.matches);
    };
    query.addEventListener("change", onChange);
    return () => {
      query.removeEventListener("change", onChange);
    };
  }, []);
  return reduced;
}

export function Heartbeat({
  beats = [],
  onlineCount,
  deviceCount,
  lastSeenAt,
  now,
  reducedMotion,
}: HeartbeatProps) {
  const systemReduced = useReducedMotion();
  const motion = !(reducedMotion ?? systemReduced);

  const [clock, setClock] = useState(() => Date.now());
  useEffect(() => {
    if (now !== undefined) return undefined;
    const timer = window.setInterval(() => {
      setClock(Date.now());
    }, 1_000);
    return () => {
      window.clearInterval(timer);
    };
  }, [now]);

  const nowMs = now ?? clock;
  // 离线时即使历史里还有跳动记录也不再画脉冲：离线就是平线。
  const hasOnlineDevice = deviceCount > 0 && onlineCount > 0 && lastSeenAt !== null;
  const { points, vertices, activeBeats } = buildWaveform(hasOnlineDevice ? beats : [], nowMs);
  const state = deriveState(deviceCount, onlineCount, lastSeenAt, activeBeats);
  const label = heartbeatLabel(deviceCount, onlineCount, lastSeenAt, nowMs);

  return (
    <section class="adm-heartbeat" aria-label="设备心跳">
      <div class="adm-heartbeat-head">
        <span class="adm-heartbeat-status" data-testid="heartbeat-status">
          {label}
        </span>
        <span class="adm-hint" data-testid="heartbeat-online">
          在线 {onlineCount} / {deviceCount} 台
        </span>
      </div>
      <svg
        class="adm-heartbeat-svg"
        viewBox={`0 0 ${VIEW_WIDTH} ${VIEW_HEIGHT}`}
        preserveAspectRatio="none"
        role="img"
        aria-label="设备心跳波形"
        data-testid="heartbeat-svg"
        data-points={vertices}
        data-beats={activeBeats}
        data-state={state}
        data-motion={motion ? "scroll" : "static"}
      >
        <g class={`adm-heartbeat-track ${motion ? "" : "adm-heartbeat-track-static"}`}>
          <polyline
            points={points}
            fill="none"
            stroke="var(--accent)"
            stroke-width="2"
            stroke-linejoin="round"
            stroke-linecap="round"
          />
          {motion ? (
            // 第二份波形紧贴在第一份右侧，滚动一个视宽后无缝接回开头。
            <polyline
              points={points}
              transform={`translate(${VIEW_WIDTH} 0)`}
              fill="none"
              stroke="var(--accent)"
              stroke-width="2"
              stroke-linejoin="round"
              stroke-linecap="round"
            />
          ) : null}
        </g>
      </svg>
    </section>
  );
}
