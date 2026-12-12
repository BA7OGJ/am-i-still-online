interface PrivacyNoticeProps {
  label: string;
  onRefresh: () => void;
}

/** 隐私模式：不展示任何设备数据、不读取本地缓存。 */
export function PrivacyNotice({ label, onRefresh }: PrivacyNoticeProps) {
  return (
    <main class="standalone">
      <section class="card">
        <h1>🔒 隐私模式</h1>
        <p>{label}</p>
        <p>当前不展示任何设备细节，也不会用本地缓存渲染。</p>
        <div class="actions">
          <button class="ghost" type="button" onClick={onRefresh}>
            重新检查
          </button>
        </div>
      </section>
    </main>
  );
}
