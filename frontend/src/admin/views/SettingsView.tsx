import { useEffect, useState } from "preact/hooks";

import type { AdminApi, SettingsMap } from "../api";

interface Props {
  api: AdminApi;
  onChanged: () => Promise<void>;
}

type Group = Record<string, unknown>;

function str(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function num(value: unknown, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function bool(value: unknown, fallback = false): boolean {
  return typeof value === "boolean" ? value : fallback;
}

export function SettingsView({ api, onChanged }: Props) {
  const [settings, setSettings] = useState<SettingsMap | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void (async () => {
      try {
        setSettings(await api.getSettings());
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "加载失败");
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const save = async (key: string, value: Group) => {
    setBusy(true);
    setError(null);
    try {
      // 服务端是「整组替换」语义：必须把同一组的全部键都带上。
      await api.putSetting(key, value);
      setSettings(await api.getSettings());
      setNotice(`已保存 ${key}`);
      await onChanged();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "保存失败");
    } finally {
      setBusy(false);
    }
  };

  if (settings === null) {
    return <div class="adm-card">{error ?? "加载中…"}</div>;
  }

  const profile = settings["profile"] ?? {};
  const theme = settings["theme"] ?? {};
  const publicOptions = settings["public_options"] ?? {};
  const keyboard = settings["keyboard"] ?? {};

  return (
    <div class="adm-stack">
      {error !== null ? <div class="adm-alert">{error}</div> : null}
      {notice !== null ? <div class="adm-notice">{notice}</div> : null}

      <ProfileCard value={profile} busy={busy} onSave={(next) => save("profile", next)} />
      <ThemeCard value={theme} busy={busy} onSave={(next) => save("theme", next)} />
      <PublicOptionsCard
        value={publicOptions}
        busy={busy}
        onSave={(next) => save("public_options", next)}
      />
      <KeyboardCard value={keyboard} busy={busy} onSave={(next) => save("keyboard", next)} />

      <section class="adm-card">
        <h2>阈值（只读）</h2>
        <pre class="adm-pre">{JSON.stringify(settings["thresholds"] ?? {}, null, 2)}</pre>
        <p class="adm-hint">
          阈值改动会影响活跃判定，暂未开放编辑；需要调整时直接改 `settings.thresholds`
          或 `app/db/seed.py` 的默认值。
        </p>
      </section>
    </div>
  );
}

function ProfileCard({
  value,
  busy,
  onSave,
}: {
  value: Group;
  busy: boolean;
  onSave: (next: Group) => void;
}) {
  const [draft, setDraft] = useState({
    nickname: str(value["nickname"]),
    avatar_text: str(value["avatar_text"]),
    avatar_url: str(value["avatar_url"]),
    bio: str(value["bio"]),
  });
  return (
    <section class="adm-card">
      <h2>个人资料</h2>
      <div class="adm-form">
        <label>
          昵称
          <input
            class="adm-input"
            value={draft.nickname}
            onInput={(e) => {
              setDraft({ ...draft, nickname: (e.currentTarget as HTMLInputElement).value });
            }}
          />
        </label>
        <label>
          头像文字
          <input
            class="adm-input"
            maxLength={2}
            value={draft.avatar_text}
            onInput={(e) => {
              setDraft({ ...draft, avatar_text: (e.currentTarget as HTMLInputElement).value });
            }}
          />
        </label>
        <label>
          头像 URL（可空）
          <input
            class="adm-input"
            value={draft.avatar_url}
            onInput={(e) => {
              setDraft({ ...draft, avatar_url: (e.currentTarget as HTMLInputElement).value });
            }}
          />
        </label>
        <label>
          一句话简介
          <input
            class="adm-input"
            value={draft.bio}
            onInput={(e) => {
              setDraft({ ...draft, bio: (e.currentTarget as HTMLInputElement).value });
            }}
          />
        </label>
      </div>
      <div class="adm-row adm-row-end">
        <button
          class="adm-btn"
          disabled={busy}
          onClick={() => {
            onSave({
              nickname: draft.nickname,
              avatar_text: draft.avatar_text,
              avatar_url: draft.avatar_url,
              bio: draft.bio,
            });
          }}
        >
          保存资料
        </button>
      </div>
    </section>
  );
}

function ThemeCard({
  value,
  busy,
  onSave,
}: {
  value: Group;
  busy: boolean;
  onSave: (next: Group) => void;
}) {
  const [draft, setDraft] = useState({
    accent: str(value["accent"], "#6ea8fe"),
    accent2: str(value["accent2"], "#8b8cf0"),
    background: str(value["background"], "gradient"),
    background_value: str(value["background_value"]),
    overlay: num(value["overlay"], 0.55),
    card_opacity: num(value["card_opacity"], 1),
  });
  return (
    <section class="adm-card">
      <h2>主题（下发给公开页）</h2>
      <div class="adm-form">
        <label>
          强调色
          <input
            class="adm-input"
            type="color"
            value={draft.accent}
            onInput={(e) => {
              setDraft({ ...draft, accent: (e.currentTarget as HTMLInputElement).value });
            }}
          />
        </label>
        <label>
          次强调色
          <input
            class="adm-input"
            type="color"
            value={draft.accent2}
            onInput={(e) => {
              setDraft({ ...draft, accent2: (e.currentTarget as HTMLInputElement).value });
            }}
          />
        </label>
        <label>
          背景类型
          <select
            class="adm-input"
            value={draft.background}
            onChange={(e) => {
              setDraft({ ...draft, background: (e.currentTarget as HTMLSelectElement).value });
            }}
          >
            {["gradient", "color", "image", "none"].map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
        </label>
        <label>
          背景值（渐变色值 / #颜色 / 图片 URL）
          <input
            class="adm-input"
            value={draft.background_value}
            onInput={(e) => {
              setDraft({ ...draft, background_value: (e.currentTarget as HTMLInputElement).value });
            }}
          />
        </label>
        <label>
          遮罩 {draft.overlay.toFixed(2)}
          <input
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={draft.overlay}
            onInput={(e) => {
              setDraft({ ...draft, overlay: Number((e.currentTarget as HTMLInputElement).value) });
            }}
          />
        </label>
        <label>
          卡片不透明度 {draft.card_opacity.toFixed(2)}
          <input
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={draft.card_opacity}
            onInput={(e) => {
              setDraft({
                ...draft,
                card_opacity: Number((e.currentTarget as HTMLInputElement).value),
              });
            }}
          />
        </label>
      </div>
      <p class="adm-hint">
        当前公开页是极简深色，会用强调色画进度条与描边；渐变/遮罩在极简主题下基本不生效
        （背景图为 `none`）。
      </p>
      <div class="adm-row adm-row-end">
        <button class="adm-btn" disabled={busy} onClick={() => onSave({ ...draft })}>
          保存主题
        </button>
      </div>
    </section>
  );
}

function PublicOptionsCard({
  value,
  busy,
  onSave,
}: {
  value: Group;
  busy: boolean;
  onSave: (next: Group) => void;
}) {
  const [draft, setDraft] = useState({
    show_app_name: bool(value["show_app_name"], true),
    show_window_title: bool(value["show_window_title"], true),
    show_timeline: bool(value["show_timeline"], true),
    show_keyboard_level: bool(value["show_keyboard_level"], true),
  });
  const items: { key: keyof typeof draft; label: string; desc: string }[] = [
    { key: "show_app_name", label: "公开应用名", desc: "前台应用的映射名（如 VS Code）" },
    { key: "show_window_title", label: "公开窗口标题", desc: "客户端已清洗的短标题（≤40 字）" },
    { key: "show_timeline", label: "公开时间轴", desc: "阶段 4 才有数据，当前恒为空" },
    { key: "show_keyboard_level", label: "公开键盘等级", desc: "活跃/一般/很少，不显示次数" },
  ];
  return (
    <section class="adm-card">
      <h2>公开内容开关</h2>
      {items.map((item) => (
        <label key={item.key} class="adm-check adm-check-block">
          <input
            type="checkbox"
            checked={draft[item.key]}
            onChange={(e) => {
              setDraft({ ...draft, [item.key]: (e.currentTarget as HTMLInputElement).checked });
            }}
          />
          <span>
            {item.label}
            <span class="adm-hint"> {item.desc}</span>
          </span>
        </label>
      ))}
      <div class="adm-row adm-row-end">
        <button class="adm-btn" disabled={busy} onClick={() => onSave({ ...draft })}>
          保存开关
        </button>
      </div>
    </section>
  );
}

function KeyboardCard({
  value,
  busy,
  onSave,
}: {
  value: Group;
  busy: boolean;
  onSave: (next: Group) => void;
}) {
  const [draft, setDraft] = useState({
    enabled: bool(value["enabled"]),
    window_seconds: num(value["window_seconds"], 900),
  });
  return (
    <section class="adm-card">
      <h2>键盘统计通道</h2>
      <label class="adm-check adm-check-block">
        <input
          type="checkbox"
          checked={draft.enabled}
          onChange={(e) => {
            setDraft({ ...draft, enabled: (e.currentTarget as HTMLInputElement).checked });
          }}
        />
        <span>
          启用键盘上报
          <span class="adm-hint"> 客户端也必须打开 modules.keyboard 与 keyboard.enabled</span>
        </span>
      </label>
      <div class="adm-form">
        <label>
          统计窗口（秒）
          <input
            class="adm-input"
            type="number"
            min={60}
            max={3600}
            value={draft.window_seconds}
            onChange={(e) => {
              setDraft({
                ...draft,
                window_seconds: Number((e.currentTarget as HTMLInputElement).value),
              });
            }}
          />
        </label>
      </div>
      <div class="adm-row adm-row-end">
        <button class="adm-btn" disabled={busy} onClick={() => onSave({ ...draft })}>
          保存键盘设置
        </button>
      </div>
    </section>
  );
}
