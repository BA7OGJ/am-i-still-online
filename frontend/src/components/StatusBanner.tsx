import { fmtRelativeOrClock } from "../lib/format";

interface StatusBannerProps {
  error: string | null;
  lastSuccessAt: number | null;
  nowMs: number;
}

/** 网络/服务异常提示：明确说明数据可能已过期，不假装是最新状态。 */
export function StatusBanner({ error, lastSuccessAt, nowMs }: StatusBannerProps) {
  if (error === null) {
    return null;
  }
  const detail =
    lastSuccessAt === null
      ? "尚未成功获取过数据"
      : `上次成功更新：${fmtRelativeOrClock(Math.floor(lastSuccessAt / 1000), nowMs)}`;
  return (
    <div class="banner" role="alert">
      <span aria-hidden="true">⚠️</span>
      <span>状态暂时无法更新（{detail}），下方内容可能已过期。</span>
    </div>
  );
}
