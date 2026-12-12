import { useState } from "preact/hooks";

import { PRESETS, presetById } from "../lib/theme";

interface ThemePanelProps {
  /** 已选预设 id；null = 跟随服务端主题。 */
  value: string | null;
  onChange: (presetId: string | null) => void;
}

/** 访客只能在内置预设里切换（白名单），不能输入任意 CSS/URL（防注入）。
 *
 * 选中的预设会覆盖服务端下发的 accent/accent2/background，并切换对应 mode；
 * 选择写入 localStorage（`presence:theme`），「跟随服务器」清除这条记录。
 */
export function ThemePanel({ value, onChange }: ThemePanelProps) {
  const [open, setOpen] = useState(false);
  const active = presetById(value);
  const currentName = active?.name ?? "跟随服务器";

  return (
    <>
      <button
        class="theme-toggle"
        type="button"
        aria-expanded={open}
        aria-controls="theme-panel"
        aria-label={`主题设置，当前：${currentName}`}
        onClick={() => {
          setOpen(!open);
        }}
      >
        <span aria-hidden="true">🎨</span>
        <span class="theme-name">主题：{currentName}</span>
      </button>

      {open ? (
        <aside class="theme-panel" id="theme-panel" aria-label="主题设置">
          <h3>主题</h3>
          <div class="preset-list" role="group" aria-label="内置主题预设">
            <button
              type="button"
              class={`preset default ${value === null ? "on" : ""}`}
              aria-pressed={value === null}
              onClick={() => {
                onChange(null);
              }}
            >
              <span class="preset-name">跟随服务器</span>
              <span class="preset-mode">站点默认</span>
            </button>
            {PRESETS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                class={`preset ${value === preset.id ? "on" : ""}`}
                aria-pressed={value === preset.id}
                title={`${preset.name}（${preset.mode === "light" ? "浅色" : "深色"}）`}
                onClick={() => {
                  onChange(preset.id);
                }}
              >
                <span
                  class="preset-dot"
                  style={{ background: preset.background_value }}
                  aria-hidden="true"
                />
                <span class="preset-name">{preset.name}</span>
                <span class="preset-mode">{preset.mode === "light" ? "浅色" : "深色"}</span>
              </button>
            ))}
          </div>
          <p class="hint">只提供内置预设；站点默认由所有者在服务端配置。</p>
          <p class="hint">选择记在本机，可随时切回「跟随服务器」。</p>
        </aside>
      ) : null}
    </>
  );
}
