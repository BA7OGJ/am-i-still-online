import type { Freshness } from "../api/types";

/** fresh 时不渲染；stale 显示小标签，unknown 提示「无法判断」。 */
export function FreshnessBadge({ freshness }: { freshness: Freshness }) {
  if (freshness === "fresh") {
    return null;
  }
  const label = freshness === "stale" ? "Stale" : "无法判断";
  return <span class="stale-badge">{label}</span>;
}
