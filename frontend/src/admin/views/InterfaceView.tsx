/**
 * 界面在线编辑：把「展示相关」的设置集中到一页，改完立即生效（无需重启、无需重新部署）。
 *
 * 覆盖四组：
 * - `profile`：昵称 / 头像文字 / 签名；
 * - `theme`：主色、辅色、背景类型与取值、遮罩、卡片不透明度；
 * - `public_options`：公开页展示开关（应用名、窗口标题、时间轴、键盘等级）；
 * - `public_page`：刷新速度与数据去抖（本轮新增）。
 *
 * 服务端是「整组替换」语义（`PUT /admin/settings/{key}`），所以每次保存都要带上整组字段。
 */

import { useEffect, useState } from "preact/hooks";

import type { AdminApi, SettingsMap } from "../api";

interface Props {
  api: AdminApi;
  onChanged: () => Promise<void>;
}

interface FieldSpec {
  key: string;
  label: string;
  hint?: string;
  kind: "text" | "number" | "bool" | "color" | "textarea";
  min?: number;
  max?: number;
  step?: number;
}

const PROFILE_FIELDS: FieldSpec[] = [
  { key: "nickname", label: "昵称", kind: "text" },
  { key: "avatar_text", label: "头像文字", hint: "1–2 个字符", kind: "text" },
  { key: "bio", label: "签名", kind: "textarea" },
];

const THEME_FIELDS: FieldSpec[] = [
  { key: "accent", label: "主色", kind: "color" },
  { key: "accent2", label: "辅色", kind: "color" },
  { key: "background", label: "背景类型", hint: "gradient / color / image / none", kind: "text" },
  { key: "background_value", label: "背景取值", hint: "gradient() 或颜色值", kind: "text" },
  { key: "overlay", label: "遮罩浓度", kind: "number", min: 0, max: 1, step: 0.05 },
  { key: "card_opacity", label: "卡片不透明度", kind: "number", min: 0, max: 1, step: 0.02 },
];

const PAGE_FIELDS: FieldSpec[] = [
  {
    key: "poll_seconds",
    label: "刷新间隔（秒）",
    hint: "3–300；越小越跟手，也越吃服务端限流",
    kind: "number",
    min: 3,
    max: 300,
    step: 1,
  },
  { key: "debounce_enabled", label: "启用数据去抖", kind: "bool" },
  {
    key: "debounce_seconds",
    label: "稳定时长（秒）",
    hint: "数值要稳定这么久才上屏（0–120）",
    kind: "number",
    min: 0,
    max: 120,
    step: 1,
  },
  {
    key: "debounce_threshold_percent",
    label: "抖动阈值（%）",
    hint: "变化小于该值的跳动直接忽略（0–50）",
    kind: "number",
    min: 0,
    max: 50,
    step: 1,
  },
];

const OPTION_FIELDS: FieldSpec[] = [
  { key: "show_app_name", label: "公开应用名", kind: "bool" },
  { key: "show_window_title", label: "公开窗口标题（已本地清洗）", kind: "bool" },
  { key: "show_timeline", label: "公开时间轴", kind: "bool" },
  { key: "show_keyboard_level", label: "公开键盘等级", kind: "bool" },
];

function str(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function num(value: unknown, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function bool(value: unknown, fallback = false): boolean {
  return typeof value === "boolean" ? value : fallback;
}

export function InterfaceView({ api, onChanged }: Props) {
  const [settings, setSettings] = useState<SettingsMap | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const reload = async () => {
    try {
      setSettings(await api.getSettings());
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "加载失败");
    }
  };

  useEffect(() => {
    void reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (settings === null) {
    return <div class="adm-card">{error ?? "加载中…"}</div>;
  }

  const profile = settings["profile"] ?? {};
  const theme = settings["theme"] ?? {};
  const options = settings["public_options"] ?? {};
  const page = settings["public_page"] ?? {};

  const group = (key: string): Record<string, unknown> => settings[key] ?? {};

  const saveGroup = async (key: string, value: Record<string, unknown>) => {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      await api.putSetting(key, value);
      setSettings(await api.getSettings());
      setNotice(`已保存「${key}」，公开页下一次轮询就会生效`);
      await onChanged();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "保存失败");
    } finally {
      setBusy(null);
    }
  };

  /** 只改一个键时，用当前整组 + 覆盖，满足服务端「整组替换」语义。 */
  const patchGroup = async (key: string, field: string, value: unknown) => {
    await saveGroup(key, { ...group(key), [field]: value });
  };

  const renderField = (spec: FieldSpec, source: Record<string, unknown>, groupKey: string) => {
    const disabled = busy === groupKey;
    if (spec.kind === "bool") {
      return (
        <label class="adm-check" key={spec.key}>
          <input
            type="checkbox"
            checked={bool(source[spec.key])}
            disabled={disabled}
            onChange={(event) => {
              const checked = (event.currentTarget as HTMLInputElement).checked;
              void patchGroup(groupKey, spec.key, checked);
            }}
          />
          <span>{spec.label}</span>
        </label>
      );
    }
    if (spec.kind === "textarea") {
      return (
        <label class="adm-form" key={spec.key}>
          <span>{spec.label}</span>
          <textarea
            class="adm-input"
            rows={2}
            maxLength={120}
            disabled={disabled}
            value={str(source[spec.key])}
            onBlur={(event) => {
              const value = (event.currentTarget as HTMLTextAreaElement).value.trim();
              void patchGroup(groupKey, spec.key, value);
            }}
          />
        </label>
      );
    }
    const inputType =
      spec.kind === "number" ? "number" : spec.kind === "color" ? "color" : "text";
    return (
      <label class="adm-form" key={spec.key}>
        <span>
          {spec.label}
          {spec.hint !== undefined ? <em class="adm-hint"> · {spec.hint}</em> : null}
        </span>
        <input
          class="adm-input"
          type={inputType}
          min={spec.min}
          max={spec.max}
          step={spec.step}
          maxLength={spec.kind === "text" ? 80 : undefined}
          disabled={disabled}
          value={spec.kind === "number" ? String(num(source[spec.key])) : str(source[spec.key])}
          onBlur={(event) => {
            const raw = (event.currentTarget as HTMLInputElement).value.trim();
            if (spec.kind !== "number") {
              void patchGroup(groupKey, spec.key, raw);
              return;
            }
            // 空值/非数字不提交；越界按上下限夹住，避免服务端 422 造成"改了没反应"。
            if (raw === "") return;
            const parsed = Number(raw);
            if (!Number.isFinite(parsed)) return;
            const clamped = Math.min(
              spec.max ?? Number.POSITIVE_INFINITY,
              Math.max(spec.min ?? Number.NEGATIVE_INFINITY, parsed),
            );
            void patchGroup(groupKey, spec.key, clamped);
          }}
        />
      </label>
    );
  };

  const accent = str(theme["accent"], "#7c9cff");
  const accent2 = str(theme["accent2"], "#a78bfa");

  return (
    <section class="adm-card">
      <h2>界面在线编辑</h2>
      <p class="adm-hint">
        改完自动保存并立即生效（公开页按「刷新间隔」轮询后更新）。文本框在失焦时提交。
      </p>

      {error !== null ? <div class="adm-alert">{error}</div> : null}
      {notice !== null ? <div class="adm-notice">{notice}</div> : null}

      <div class="adm-interface">
        <section class="adm-stack">
          <h3>资料</h3>
          {PROFILE_FIELDS.map((spec) => renderField(spec, profile, "profile"))}

          <h3>配色</h3>
          {THEME_FIELDS.map((spec) => renderField(spec, theme, "theme"))}

          <h3>公开内容开关</h3>
          {OPTION_FIELDS.map((spec) => renderField(spec, options, "public_options"))}

          <h3>刷新与去抖</h3>
          {PAGE_FIELDS.map((spec) => renderField(spec, page, "public_page"))}
        </section>

        <aside class="adm-preview" aria-label="实时预览">
          <div
            class="adm-preview-card"
            style={{
              background: `radial-gradient(120% 120% at 10% 0%, ${accent}33, transparent 60%), ${accent2}22`,
            }}
          >
            <div class="adm-preview-avatar" style={{ background: accent }}>
              {str(profile["avatar_text"], "森")}
            </div>
            <strong>{str(profile["nickname"], "昵称")}</strong>
            <p class="adm-hint">{str(profile["bio"], "签名")}</p>
            <div class="adm-preview-pill" style={{ borderColor: accent }}>
              刷新 {num(page["poll_seconds"], 15)}s
              {bool(page["debounce_enabled"], true)
                ? ` · 去抖 ${num(page["debounce_seconds"], 8)}s / ${num(
                    page["debounce_threshold_percent"],
                    3,
                  )}%`
                : " · 去抖关闭"}
            </div>
          </div>
          <p class="adm-hint">
            预览只反映配色与文案；真实卡片还受「公开内容开关」与字段新鲜度影响。
          </p>
        </aside>
      </div>
    </section>
  );
}
