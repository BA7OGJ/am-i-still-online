/**
 * 界面在线编辑：把「展示相关」的设置集中到一页，改完立即生效（无需重启、无需重新部署）。
 *
 * 覆盖五组：
 * - `profile`：昵称 / 头像文字 / 签名；
 * - `theme`：主色、辅色、背景类型与取值、遮罩、卡片不透明度；
 * - `public_options`：公开页展示开关（应用名、窗口标题、时间轴、键盘等级）；
 * - `public_page`：刷新速度与数据去抖；
 * - `ui`：毛玻璃、背景图、页脚、自定义 CSS/JS、PSK 展示位、访客 IP 卡。
 *
 * 服务端是「整组替换」语义（`PUT /admin/settings/{key}`），所以每次保存都要带上整组字段。
 */

import { useEffect, useState } from "preact/hooks";

import type { AdminApi, SettingsMap } from "../api";
import { CODE_LIMIT, FOOTER_LIMIT, charLength, isHttpUrl } from "../validation";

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

/** 访客 IP 探测地址的常用值；允许留空（公开页就只显示占位）。 */
const PROBE_PRESETS = [
  "https://api.ip.sb/ip",
  "https://ifconfig.me/ip",
  "https://ipv4.icanhazip.com",
];

interface PskReportDraft {
  enabled: boolean;
  title: string;
  note: string;
  link: string;
}

interface VisitorCardDraft {
  enabled: boolean;
  probe_url: string;
}

interface UiDraft {
  glass: boolean;
  background_image: string;
  custom_css: string;
  custom_js: string;
  footer_text: string;
  pskreport: PskReportDraft;
  visitor_card: VisitorCardDraft;
}

function str(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function num(value: unknown, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function bool(value: unknown, fallback = false): boolean {
  return typeof value === "boolean" ? value : fallback;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** 把服务端的 `settings.ui` 归一成编辑用的草稿；缺字段时给安全默认值。 */
export function readUi(source: Record<string, unknown>): UiDraft {
  const psk = isRecord(source["pskreport"]) ? source["pskreport"] : {};
  const visitor = isRecord(source["visitor_card"]) ? source["visitor_card"] : {};
  return {
    glass: bool(source["glass"]),
    background_image: str(source["background_image"]),
    custom_css: str(source["custom_css"]),
    custom_js: str(source["custom_js"]),
    footer_text: str(source["footer_text"]),
    pskreport: {
      enabled: bool(psk["enabled"]),
      title: str(psk["title"], "PSK Reporter"),
      note: str(psk["note"]),
      link: str(psk["link"]),
    },
    visitor_card: {
      // 契约默认开启：访客卡片本身不暴露个人信息，探测地址留空也不会发请求。
      enabled: bool(visitor["enabled"], true),
      probe_url: str(visitor["probe_url"]),
    },
  };
}

/** 草稿 → 整组 PUT 的 payload（键名与后端契约一致，PSK 链接叫 `link`）。 */
export function toUiPayload(draft: UiDraft): Record<string, unknown> {
  const title = draft.pskreport.title.trim();
  return {
    glass: draft.glass,
    background_image: draft.background_image.trim(),
    custom_css: draft.custom_css,
    custom_js: draft.custom_js,
    footer_text: draft.footer_text.trim(),
    pskreport: {
      enabled: draft.pskreport.enabled,
      title: title === "" ? "PSK Reporter" : title,
      note: draft.pskreport.note.trim(),
      link: draft.pskreport.link.trim(),
    },
    visitor_card: {
      enabled: draft.visitor_card.enabled,
      probe_url: draft.visitor_card.probe_url.trim(),
    },
  };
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
  const ui = settings["ui"] ?? {};

  const group = (key: string): Record<string, unknown> => settings[key] ?? {};

  const saveGroup = async (key: string, value: Record<string, unknown>): Promise<boolean> => {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      await api.putSetting(key, value);
      setSettings(await api.getSettings());
      setNotice(`已保存「${key}」，公开页下一次轮询就会生效`);
      await onChanged();
      return true;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "保存失败");
      return false;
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
    <div class="adm-stack">
      {error !== null ? <div class="adm-alert">{error}</div> : null}
      {notice !== null ? <div class="adm-notice">{notice}</div> : null}

      <section class="adm-card">
        <h2>界面在线编辑</h2>
        <p class="adm-hint">
          改完自动保存并立即生效（公开页按「刷新间隔」轮询后更新）。文本框在失焦时提交。
        </p>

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

      <UiCard
        value={ui}
        busy={busy === "ui"}
        onSave={(next) => saveGroup("ui", next)}
      />
    </div>
  );
}

function UiCard({
  value,
  busy,
  onSave,
}: {
  value: Record<string, unknown>;
  busy: boolean;
  onSave: (next: Record<string, unknown>) => Promise<boolean>;
}) {
  const [draft, setDraft] = useState<UiDraft>(() => readUi(value));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState(false);

  const persist = async () => {
    const ok = await onSave(toUiPayload(draft));
    setSaved(ok);
  };

  const setFieldError = (key: string, message: string | null) => {
    setErrors((previous) => {
      if (message === null) {
        if (!(key in previous)) return previous;
        const next = { ...previous };
        delete next[key];
        return next;
      }
      return { ...previous, [key]: message };
    });
  };

  const patch = (part: Partial<UiDraft>) => {
    setSaved(false);
    setErrors({});
    setDraft((previous) => ({ ...previous, ...part }));
  };

  const patchPsk = (part: Partial<PskReportDraft>) => {
    setSaved(false);
    setErrors({});
    setDraft((previous) => ({ ...previous, pskreport: { ...previous.pskreport, ...part } }));
  };

  const patchVisitor = (part: Partial<VisitorCardDraft>) => {
    setSaved(false);
    setErrors({});
    setDraft((previous) => ({
      ...previous,
      visitor_card: { ...previous.visitor_card, ...part },
    }));
  };

  const background = draft.background_image.trim();
  const backgroundError =
    background !== "" && !isHttpUrl(background) ? "背景图只允许 http(s):// 开头的图片地址" : null;
  const footerLength = charLength(draft.footer_text.trim());
  const shownBackgroundError = errors["background_image"] ?? backgroundError;

  const saveAppearance = async () => {
    const invalidBackground = background !== "" && !isHttpUrl(background);
    setFieldError(
      "background_image",
      invalidBackground ? "背景图只允许 http(s):// 开头的图片地址" : null,
    );
    const footerTooLong = footerLength > FOOTER_LIMIT;
    setFieldError(
      "footer_text",
      footerTooLong ? `页脚文字最多 ${FOOTER_LIMIT} 字（当前 ${footerLength} 字）` : null,
    );
    if (invalidBackground || footerTooLong) return;
    await persist();
  };

  const saveCode = async () => {
    const cssLength = charLength(draft.custom_css);
    const jsLength = charLength(draft.custom_js);
    setFieldError(
      "custom_css",
      cssLength > CODE_LIMIT
        ? `自定义 CSS 最多 ${CODE_LIMIT} 字符（当前 ${cssLength} 字符）`
        : null,
    );
    setFieldError(
      "custom_js",
      jsLength > CODE_LIMIT
        ? `自定义 JS 最多 ${CODE_LIMIT} 字符（当前 ${jsLength} 字符）`
        : null,
    );
    if (cssLength > CODE_LIMIT || jsLength > CODE_LIMIT) return;
    await persist();
  };

  const savePsk = async () => {
    const link = draft.pskreport.link.trim();
    const invalidLink = link !== "" && !isHttpUrl(link);
    setFieldError("pskreport_link", invalidLink ? "PSK 链接只允许 http(s):// 或留空" : null);
    if (invalidLink) return;
    await persist();
  };

  const saveVisitor = async () => {
    const probe = draft.visitor_card.probe_url.trim();
    const invalidProbe = probe !== "" && !isHttpUrl(probe);
    setFieldError("visitor_probe_url", invalidProbe ? "探测地址只允许 http(s):// 或留空" : null);
    if (invalidProbe) return;
    await persist();
  };

  return (
    <section class="adm-card">
      <h2>界面扩展</h2>
      <p class="adm-hint">
        这些选项会直接下发给公开页；每组保存时整组提交 <code>settings.ui</code>。
      </p>
      {saved ? <div class="adm-notice">已保存</div> : null}

      <h3>毛玻璃 / 背景图 / 页脚</h3>
      <label class="adm-check adm-check-block">
        <input
          type="checkbox"
          checked={draft.glass}
          disabled={busy}
          onChange={(event) => {
            patch({ glass: (event.currentTarget as HTMLInputElement).checked });
          }}
        />
        <span>
          毛玻璃
          <span class="adm-hint"> 卡片半透明 + 背景模糊，背景图越花越明显</span>
        </span>
      </label>
      <div class="adm-form">
        <label>
          背景图 URL（http(s)，可空）
          <input
            class="adm-input"
            aria-label="背景图 URL"
            placeholder="https://…/bg.jpg"
            value={draft.background_image}
            disabled={busy}
            onInput={(event) => {
              patch({ background_image: (event.currentTarget as HTMLInputElement).value });
            }}
          />
        </label>
        <label>
          页脚文字（空 = 默认）
          <input
            class="adm-input"
            aria-label="页脚文字"
            maxLength={FOOTER_LIMIT}
            placeholder="留空使用默认页脚"
            value={draft.footer_text}
            disabled={busy}
            onInput={(event) => {
              patch({ footer_text: (event.currentTarget as HTMLInputElement).value });
            }}
          />
        </label>
      </div>
      <div class="adm-row">
        {isHttpUrl(background) ? (
          <img class="adm-thumb" src={background} alt="背景图预览" />
        ) : (
          <span class="adm-hint">填好 http(s) 地址后在这里显示缩略图</span>
        )}
        <button
          class="adm-btn adm-btn-ghost adm-btn-sm"
          disabled={busy || draft.background_image === ""}
          onClick={() => {
            patch({ background_image: "" });
          }}
        >
          清空
        </button>
        <span class="adm-hint">
          {footerLength} / {FOOTER_LIMIT}
        </span>
      </div>
      {shownBackgroundError !== null ? (
        <span class="adm-error">{shownBackgroundError}</span>
      ) : null}
      {errors["footer_text"] !== undefined ? (
        <span class="adm-error">{errors["footer_text"]}</span>
      ) : null}
      <div class="adm-row adm-row-end">
        <button
          class="adm-btn"
          disabled={busy}
          onClick={() => {
            void saveAppearance();
          }}
        >
          保存外观
        </button>
      </div>

      <h3>自定义 CSS / JS</h3>
      <p class="adm-warn">注入内容会公开发布到公开页，别放密钥。</p>
      <div class="adm-code-grid">
        <label>
          自定义 CSS
          <textarea
            class="adm-input adm-code"
            aria-label="自定义 CSS"
            rows={6}
            spellcheck={false}
            value={draft.custom_css}
            disabled={busy}
            onInput={(event) => {
              patch({ custom_css: (event.currentTarget as HTMLTextAreaElement).value });
            }}
          />
          <span class={charLength(draft.custom_css) > CODE_LIMIT ? "adm-error" : "adm-hint"}>
            {charLength(draft.custom_css)} / {CODE_LIMIT}
          </span>
          {errors["custom_css"] !== undefined ? (
            <span class="adm-error">{errors["custom_css"]}</span>
          ) : null}
        </label>
        <label>
          自定义 JS
          <textarea
            class="adm-input adm-code"
            aria-label="自定义 JS"
            rows={6}
            spellcheck={false}
            value={draft.custom_js}
            disabled={busy}
            onInput={(event) => {
              patch({ custom_js: (event.currentTarget as HTMLTextAreaElement).value });
            }}
          />
          <span class={charLength(draft.custom_js) > CODE_LIMIT ? "adm-error" : "adm-hint"}>
            {charLength(draft.custom_js)} / {CODE_LIMIT}
          </span>
          {errors["custom_js"] !== undefined ? (
            <span class="adm-error">{errors["custom_js"]}</span>
          ) : null}
        </label>
      </div>
      <div class="adm-row adm-row-end">
        <button
          class="adm-btn"
          disabled={busy}
          onClick={() => {
            void saveCode();
          }}
        >
          保存自定义代码
        </button>
      </div>

      <h3>PSKReport 展示位</h3>
      <label class="adm-check">
        <input
          type="checkbox"
          aria-label="展示 PSK Reporter"
          checked={draft.pskreport.enabled}
          disabled={busy}
          onChange={(event) => {
            patchPsk({ enabled: (event.currentTarget as HTMLInputElement).checked });
          }}
        />
        <span>在公开页展示 PSK Reporter 卡片</span>
      </label>
      <div class="adm-form">
        <label>
          标题
          <input
            class="adm-input"
            aria-label="PSK 标题"
            maxLength={60}
            value={draft.pskreport.title}
            disabled={busy}
            onInput={(event) => {
              patchPsk({ title: (event.currentTarget as HTMLInputElement).value });
            }}
          />
        </label>
        <label>
          链接 URL（http(s)，可空）
          <input
            class="adm-input"
            aria-label="PSK 链接 URL"
            placeholder="https://pskreporter.info/…"
            value={draft.pskreport.link}
            disabled={busy}
            onInput={(event) => {
              patchPsk({ link: (event.currentTarget as HTMLInputElement).value });
            }}
          />
        </label>
      </div>
      <label class="adm-code-field">
        说明
        <textarea
          class="adm-input"
          aria-label="PSK 说明"
          rows={2}
          maxLength={200}
          value={draft.pskreport.note}
          disabled={busy}
          onInput={(event) => {
            patchPsk({ note: (event.currentTarget as HTMLTextAreaElement).value });
          }}
        />
      </label>
      {errors["pskreport_link"] !== undefined ? (
        <span class="adm-error">{errors["pskreport_link"]}</span>
      ) : null}
      <div class="adm-row adm-row-end">
        <button
          class="adm-btn"
          disabled={busy}
          onClick={() => {
            void savePsk();
          }}
        >
          保存 PSK 展示位
        </button>
      </div>

      <h3>访客 IP 卡</h3>
      <label class="adm-check">
        <input
          type="checkbox"
          aria-label="展示访客 IP 卡"
          checked={draft.visitor_card.enabled}
          disabled={busy}
          onChange={(event) => {
            patchVisitor({ enabled: (event.currentTarget as HTMLInputElement).checked });
          }}
        />
        <span>在公开页显示访客 IP 卡</span>
      </label>
      <label class="adm-code-field">
        探测地址（可空；留空就不发起请求）
        <input
          class="adm-input"
          aria-label="探测地址"
          list="adm-visitor-probe-presets"
          placeholder="https://api.ip.sb/ip"
          value={draft.visitor_card.probe_url}
          disabled={busy}
          onInput={(event) => {
            patchVisitor({ probe_url: (event.currentTarget as HTMLInputElement).value });
          }}
        />
        <datalist id="adm-visitor-probe-presets">
          {PROBE_PRESETS.map((preset) => (
            <option key={preset} value={preset} />
          ))}
        </datalist>
        <span class="adm-hint">常用值：{PROBE_PRESETS.join("、")}</span>
      </label>
      {errors["visitor_probe_url"] !== undefined ? (
        <span class="adm-error">{errors["visitor_probe_url"]}</span>
      ) : null}
      <div class="adm-row adm-row-end">
        <button
          class="adm-btn"
          disabled={busy}
          onClick={() => {
            void saveVisitor();
          }}
        >
          保存访客卡
        </button>
      </div>
    </section>
  );
}
