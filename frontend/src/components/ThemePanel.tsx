import { useState } from "preact/hooks";

import { PRESETS } from "../lib/theme";

interface ThemePanelProps {
  value: string | null;
  onChange: (presetId: string | null) => void;
}

/** 访客只能在内置预设里切换背景，不能输入任意 CSS/URL（防注入）。 */
export function ThemePanel({ value, onChange }: ThemePanelProps) {
  const [open, setOpen] = useState(false);

  return (
    <>
      <button
        class="theme-toggle"
        type="button"
        aria-label="背景设置"
        aria-expanded={open}
        onClick={() => {
          setOpen(!open);
        }}
      >
        🎨
      </button>
      {open ? (
        <aside class="theme-panel" aria-label="背景设置">
          <h3>背景</h3>
          <div class="swatches">
            <button
              type="button"
              class={`swatch default ${value === null ? "on" : ""}`}
              title="跟随站点默认"
              onClick={() => {
                onChange(null);
              }}
            >
              默认
            </button>
            {PRESETS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                class={`swatch ${value === preset.id ? "on" : ""}`}
                title={preset.label}
                aria-label={preset.label}
                style={{ background: preset.value }}
                onClick={() => {
                  onChange(preset.id);
                }}
              />
            ))}
          </div>
          <p class="hint">仅提供内置预设；站点默认背景由所有者在服务端配置。</p>
        </aside>
      ) : null}
    </>
  );
}
