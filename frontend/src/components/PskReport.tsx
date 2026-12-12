import { formatClock } from "../lib/format";
import { isSafeImageUrl } from "../lib/theme";

/** 未来的数据项：字段全部可选，后端接入前默认没有数据。 */
export interface PskReportItem {
  callsign?: string;
  frequency?: string | number;
  mode?: string;
  snr?: number;
  at?: number | string;
}

interface PskReportProps {
  title?: string;
  note?: string;
  /** 外链地址（字段名沿用后端 `link`，不叫 url）。 */
  link?: string;
  items?: PskReportItem[];
}

const PLACEHOLDER = "PSK Reporter 数据待接入";

function atLabel(at: number | string): string {
  // 数字按 Unix 秒处理（与公开负载的时间单位一致），字符串原样展示。
  return typeof at === "number" ? formatClock(at) : at;
}

function itemMeta(value: string | number | undefined): string {
  if (value === undefined) return "—";
  return String(value);
}

/** PSK Reporter 展示位（预留给后续数据接入）。
 *
 * 没有数据时只显示占位文案，不伪造任何呼号/站点数据。
 */
export function PskReport({ title = "", note = "", link = "", items = [] }: PskReportProps) {
  const heading = title.trim() !== "" ? title.trim() : "PSK Reporter";
  const safeLink = isSafeImageUrl(link.trim()) ? link.trim() : "";

  return (
    <section class="card pskreport" aria-labelledby="pskreport-title">
      <div class="psk-head">
        <h2 class="psk-title" id="pskreport-title">
          {heading}
        </h2>
        {safeLink !== "" ? (
          <a class="psk-open" href={safeLink} target="_blank" rel="noopener noreferrer">
            打开
          </a>
        ) : null}
      </div>

      {note.trim() !== "" ? <p class="psk-note">{note.trim()}</p> : null}

      {items.length === 0 ? (
        <p class="psk-empty">{PLACEHOLDER}</p>
      ) : (
        <ul class="psk-list">
          {items.map((item, index) => (
            <li class="psk-row" key={`${item.callsign ?? "spot"}-${String(index)}`}>
              <span class="psk-callsign">{item.callsign ?? "—"}</span>
              <span class="psk-meta">{itemMeta(item.frequency)}</span>
              <span class="psk-meta">{item.mode ?? "—"}</span>
              <span class="psk-meta">{item.snr === undefined ? "—" : `${String(item.snr)} dB`}</span>
              <span class="psk-meta">{item.at === undefined ? "—" : atLabel(item.at)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
