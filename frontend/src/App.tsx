import { useCallback, useEffect, useMemo, useRef, useState } from "preact/hooks";

import { isPrivacyPayload } from "./api/types";
import { DeviceCard } from "./components/DeviceCard";
import { Hero } from "./components/Hero";
import { PrivacyNotice } from "./components/PrivacyNotice";
import { StatusBanner } from "./components/StatusBanner";
import { ThemePanel } from "./components/ThemePanel";
import { Timeline } from "./components/Timeline";
import { DisplayDebouncer, debounceConfig } from "./lib/debounce";
import { POLL_INTERVAL_MS, clampPollMs, usePresence } from "./hooks/usePresence";
import { applyPreset, applyTheme, presetById } from "./lib/theme";

const THEME_OVERRIDE_KEY = "presence:theme-preset";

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

  useEffect(() => {
    applyTheme(shown?.theme ?? payload?.theme);
    const preset = presetById(override);
    if (preset !== null) {
      applyPreset(preset);
    }
  }, [payload, shown, override]);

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
        <ThemePanel value={override} onChange={chooseTheme} />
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

      <footer>
        数据由设备主动上报 · 粗粒度推断，不代表一定能看到消息
        <br />
        不采集输入内容、位置或 Wi-Fi 名称；窗口标题须经本地清洗后才可能展示
      </footer>

      <ThemePanel value={override} onChange={chooseTheme} />
    </main>
  );
}
