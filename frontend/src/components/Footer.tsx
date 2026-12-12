import { useState } from "preact/hooks";

interface FooterProps {
  /** 所有者自定义的一行文字；非空时替换「© 年份 昵称」。 */
  footerText?: string;
  nickname?: string | null;
}

/** 页脚：默认只有一行，隐私说明收在折叠面板里（默认收起）。
 *
 * 字号小、颜色淡，不抢 Hero 的视觉重心；移动端靠 CSS 省略中间部分、不换行。
 */
export function Footer({ footerText = "", nickname = null }: FooterProps) {
  const [privacyOpen, setPrivacyOpen] = useState(false);
  const year = new Date().getFullYear();
  const custom = footerText.trim();
  const main = custom !== "" ? custom : `© ${String(year)} ${nickname ?? "森林"}`;

  return (
    <footer class="site-footer">
      <div class="footer-line">
        <span class="footer-main" title={main}>
          {main}
        </span>
        <button
          class="footer-privacy"
          type="button"
          aria-expanded={privacyOpen}
          aria-controls="footer-privacy-panel"
          onClick={() => {
            setPrivacyOpen(!privacyOpen);
          }}
        >
          隐私
        </button>
      </div>

      {privacyOpen ? (
        <div
          class="footer-privacy-panel"
          id="footer-privacy-panel"
          role="region"
          aria-label="隐私说明"
        >
          <p>数据由设备主动上报 · 粗粒度推断，不代表一定能看到消息。</p>
          <p>不采集输入内容、位置或 Wi-Fi 名称；窗口标题须经本地清洗后才可能展示。</p>
        </div>
      ) : null}
    </footer>
  );
}
