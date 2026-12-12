import type { TimelineEvent } from "../api/types";
import { formatClock } from "../lib/format";

/** 时间轴：关闭（null）或没有事件时整块不渲染，避免暗示「没有活动」。 */
export function Timeline({ events }: { events: TimelineEvent[] | null }) {
  if (events === null || events.length === 0) {
    return null;
  }
  const sorted = [...events].sort((a, b) => b.at - a.at);
  return (
    <>
      <div class="section-title">
        <h2>近期活动</h2>
      </div>
      <section class="card">
        <ul class="timeline">
          {sorted.map((event) => (
            <li key={`${String(event.at)}-${event.text}`}>
              <time>{formatClock(event.at)}</time>
              <span>{event.text}</span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
