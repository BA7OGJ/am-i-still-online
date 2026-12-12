import type { PresenceInfo, Profile } from "../api/types";
import { fmtRelativeOrClock, presenceDotClass, VISIBILITY_HINT } from "../lib/format";
import { ContactHint } from "./ContactHint";

interface HeroProps {
  profile: Profile;
  presence: PresenceInfo;
  updatedAt: number;
  nowMs: number;
}

/** 页面第一屏：谁 + 现在什么状态 + 最后更新 + 联系提示。 */
export function Hero({ profile, presence, updatedAt, nowMs }: HeroProps) {
  const nickname = profile.nickname ?? "未命名";
  const initial = profile.avatar_text ?? nickname.slice(0, 1);
  const hint = VISIBILITY_HINT[presence.level] ?? "不确定";

  return (
    <section class="card hero">
      <div class="avatar" aria-hidden="true">
        {profile.avatar_url !== null ? <img src={profile.avatar_url} alt="" /> : initial}
      </div>
      <div>
        <div class="hero-name">{nickname}</div>
        {profile.bio !== null ? <div class="hero-bio">{profile.bio}</div> : null}

        <div class="presence-line">
          <span class={`dot ${presenceDotClass(presence.level)}`} aria-hidden="true" />
          <span role="status" aria-live="polite">
            {presence.label}
          </span>
        </div>
        <div class="presence-meta">
          <span class="pill">最后更新 {fmtRelativeOrClock(updatedAt, nowMs)}</span>
          <span class="pill" title="粗粒度推断，不代表一定看到消息">
            可能看到消息：{hint}
          </span>
        </div>
      </div>
      <ContactHint tone={presence.tone} hint={presence.contact_hint} manual={presence.manual} />
    </section>
  );
}
