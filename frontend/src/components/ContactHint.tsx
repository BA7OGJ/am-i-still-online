import type { ContactTone, ManualStatus } from "../api/types";

const ICONS: Record<ContactTone, string> = {
  ok: "✅",
  warn: "💬",
  busy: "⛔",
  none: "⏳",
};

interface ContactHintProps {
  tone: ContactTone;
  hint: string | null;
  manual: ManualStatus | null;
}

/** 联系提示紧贴 Hero（docs/12 §2 E）。 */
export function ContactHint({ tone, hint, manual }: ContactHintProps) {
  const title = manual !== null ? `手动状态：${manual.label}` : "联系提示";
  return (
    <div class={`contact ${tone}`}>
      <div class="icon" aria-hidden="true">
        {ICONS[tone]}
      </div>
      <div>
        <div class="title">{title}</div>
        <div class="desc">{hint ?? "—"}</div>
      </div>
    </div>
  );
}
