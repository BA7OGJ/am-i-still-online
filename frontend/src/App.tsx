import { useCallback, useEffect, useMemo, useRef, useState } from "preact/hooks";

import { isPrivacyPayload } from "./api/types";
import { DeviceCard } from "./components/DeviceCard";
import { Footer } from "./components/Footer";
import { Hero } from "./components/Hero";
import { PrivacyNotice } from "./components/PrivacyNotice";
import { PskReport } from "./components/PskReport";
import { StatusBanner } from "./components/StatusBanner";
import { ThemePanel } from "./components/ThemePanel";
import { Timeline } from "./components/Timeline";
import { VisitorCard } from "./components/VisitorCard";
import { DisplayDebouncer, debounceConfig } from "./lib/debounce";
import { applyCustomCss, applyCustomJs } from "./lib/inject";
import { applyUiSurface, resolveUi } from "./lib/ui";
import { POLL_INTERVAL_MS, clampPollMs, usePresence } from "./hooks/usePresence";
import { DEFAULT_THEME_MODE, applyPreset, applyTheme, modeOf, presetById } from "./lib/theme";

/** 访客预设的本地键：`presence:` 前缀会被隐私模式的 clearLocalCaches() 一并清掉。 */
const THEME_OVERRIDE_KEY = "presence:theme";

function readThemeOverride(): string | null {
  try {
    return localStorage.getItem(THEME_OVERRIDE_KEY);
  } catch {
    return null;
  }
}

function writeThemeOverride(value: string | null): void {
  try {
    if (value === null) {
      localStorage.removeItem(THEME_OVERRIDE_KEY);
    } else {
      localStorage.setItem(THEME_OVERRIDE_KEY, value);
    }
  } catch {
    // 隐私模式下可能禁止写入，忽略。
  }
}

/** 首屏定调：模块加载时就把 data-theme 写好（早于首次渲染），
 * 避免浅色页面先按深色令牌画一帧；服务端 mode 到达后由下面的 effect 校正。 */
function bootThemeMode(): void {
  if (typeof document === "undefined") return;
  const saved = presetById(readThemeOverride());
  document.documentElement.setAttribute("data-theme", saved?.mode ?? DEFAULT_THEME_MODE);
}

bootThemeMode();

export function App() {
  // 刷新速度由服务端设置驱动：首屏用默认值，拿到 payload 后按 page.poll_seconds 调整。
  const [pollMs, setPollMs] = useState<number>(POLL_INTERVAL_MS);
  const { payload, error, lastSuccessAt, refresh } = usePresence(pollMs);
  const [override, setOverride] = useState<string | null>(() => readThemeOverride());
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const debouncerRef = useRef<DisplayDebouncer | null>(null);

  useEffect(() => {
    const next = clampPollMs(payload?.page?.poll_seconds);
    setPollMs((current) => (current === next ? current : next));
  }, [payload]);

  // 展示去抖：数值要稳定够久或变化够大才上屏（服务端下发节拍参数）。
  const shown = useMemo(() => {
    if (payload === null) return null;
    const config = debounceConfig(payload.page);
    if (debouncerRef.current === null) {
      debouncerRef.current = new DisplayDebouncer(config);
    } else {
      debouncerRef.current.setConfig(config);
    }
    return debouncerRef.current.apply(payload, nowMs);
  }, [payload, nowMs]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => {
      window.clearInterval(timer);
    };
  }, []);

  // 外观配置：缺失/旧版后端时给安全默认值；ui 对象不变就不重新解析。
  const ui = useMemo(() => resolveUi(shown?.ui), [shown?.ui]);

  // 主题：先写服务端下发的色板（mode 决定用哪套基础色），再叠访客预设。
  // 两层都写到 <html> 的内联样式上，所以预设自然覆盖服务端；切换不重排、不闪屏。
  useEffect(() => {
    const theme = shown?.theme ?? payload?.theme;
    const preset = presetById(override);
    const mode = preset?.mode ?? modeOf(theme);
    applyTheme(theme, undefined, mode);
    if (preset !== null) {
      applyPreset(preset);
    }
    // 毛玻璃 / 背景图覆盖：写在主题之后，保证 ui.background_image 优先。
    applyUiSurface(ui);
  }, [payload, shown, override, ui]);

  // 隐私模式会清掉 `presence:` 前缀的本地缓存（含访客预设），这里同步把选择切回「跟随服务器」。
  useEffect(() => {
    if (shown !== null && isPrivacyPayload(shown)) {
      setOverride(null);
    }
  }, [shown]);

  // 自定义 CSS/JS：只在公开页应用一次；内容变化才替换，空内容移除。
  useEffect(() => {
    applyCustomCss(ui.custom_css);
    applyCustomJs(ui.custom_js);
  }, [ui]);

  const chooseTheme = useCallback((presetId: string | null) => {
    setOverride(presetId);
    writeThemeOverride(presetId);
  }, []);

  if (shown === null) {
    return (
      <main class="standalone">
        <section class="card">
          {error === null ? (
            <p>正在获取状态…</p>
          ) : (
            <>
              <h1>暂时无法获取状态</h1>
              <p>请稍后重试；页面不会显示缓存或推测的数据。</p>
              <div class="actions">
                <button class="ghost" type="button" onClick={refresh}>
                  重试
                </button>
              </div>
            </>
          )}
        </section>
      </main>
    );
  }

  if (isPrivacyPayload(shown)) {
    return (
      <>
        <PrivacyNotice label={shown.presence.label} onRefresh={refresh} />
        <div class="theme-dock">
          <ThemePanel value={override} onChange={chooseTheme} />
        </div>
      </>
    );
  }

  return (
    <main class="container">
      <Hero
        profile={shown.profile}
        presence={shown.presence}
        updatedAt={shown.updated_at}
        nowMs={nowMs}
      />
      <StatusBanner error={error} lastSuccessAt={lastSuccessAt} nowMs={nowMs} />

      <div class="section-title">
        <h2>设备</h2>
      </div>
      {shown.devices.length === 0 ? (
        <section class="card">
          <p style={{ color: "var(--text-dim)", fontSize: "14px" }}>当前没有可展示的设备。</p>
        </section>
      ) : (
        <section class="grid">
          {shown.devices.map((device) => (
            <DeviceCard key={device.id} device={device} />
          ))}
        </section>
      )}

      <Timeline events={shown.timeline} />

      {/* PSK Reporter 展示位：仅所有者开启时渲染，位置在设备卡片之后、页脚之前。 */}
      {ui.pskreport.enabled ? (
        <PskReport
          title={ui.pskreport.title}
          note={ui.pskreport.note}
          link={ui.pskreport.link}
        />
      ) : null}

      {/* 访客信息卡：只展示访客自己的信息，放在页脚之上。 */}
      {ui.visitor_card.enabled ? <VisitorCard probeUrl={ui.visitor_card.probe_url} /> : null}

      <Footer footerText={ui.footer_text} nickname={shown.profile.nickname} />

      <ThemePanel value={override} onChange={chooseTheme} />
    </main>
  );
}
