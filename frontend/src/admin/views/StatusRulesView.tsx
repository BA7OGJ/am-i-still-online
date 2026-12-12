/**
 * 状态文案：编辑 `settings.status_rules`（在线状态文字的条件替换）。
 *
 * 契约（后端已定稿，这里做前置校验避免白跑一趟 422）：
 * - 顶层只有 `enabled`（布尔）与 `rules`（最多 10 条）；
 * - 每条规则**只允许** `field / op / value / text / tone` 五个键，且必须齐全；
 * - 语义：按数组顺序匹配，**首个命中**生效；只在字段新鲜时生效；
 * - 替换的是设备卡片上的 `state_label`，不改设备状态本身。
 *
 * 服务端是「整组替换」语义（`PUT /admin/settings/status_rules`），所以每次保存都发完整对象。
 */

import { useEffect, useState } from "preact/hooks";

import type {
  AdminApi,
  StatusRuleField,
  StatusRuleOp,
  StatusRuleTone,
  StatusRules,
} from "../api";
import { charLength } from "../validation";

interface Props {
  api: AdminApi;
  onChanged: () => Promise<void>;
}

/** 服务端允许的字段白名单（顺序即下拉顺序）。 */
export const STATUS_RULE_FIELDS: { value: StatusRuleField; label: string }[] = [
  { value: "keyboard_avg_kpm", label: "平均敲击速度" },
  { value: "keyboard_rate_kpm", label: "实时敲击速度" },
  { value: "keyboard_last_1m", label: "最近 1 分钟击键" },
  { value: "cpu_percent", label: "CPU 占用（%）" },
  { value: "memory_percent", label: "内存占用（%）" },
  { value: "battery_percent", label: "电池电量（%）" },
  { value: "disk_percent", label: "磁盘占用（%）" },
  { value: "uptime_seconds", label: "运行时长（秒）" },
];

export const STATUS_RULE_OPS: { value: StatusRuleOp; label: string }[] = [
  { value: ">=", label: "≥ 大于等于" },
  { value: ">", label: "> 大于" },
  { value: "<=", label: "≤ 小于等于" },
  { value: "<", label: "< 小于" },
  { value: "==", label: "= 等于" },
  { value: "!=", label: "≠ 不等于" },
];

export const STATUS_RULE_TONES: { value: StatusRuleTone; label: string }[] = [
  { value: "ok", label: "良好（ok）" },
  { value: "warn", label: "警示（warn）" },
  { value: "busy", label: "忙碌（busy）" },
  { value: "none", label: "无（none）" },
];

/** 规则条数上限（与后端一致）。 */
export const STATUS_RULE_LIMIT = 10;
/** 单条文案上限（与后端一致）。 */
export const STATUS_RULE_TEXT_LIMIT = 40;
/** 数值允许区间（与后端一致）。 */
export const STATUS_RULE_VALUE_MIN = 0;
export const STATUS_RULE_VALUE_MAX = 10_000_000;

/** 「恢复默认两条」用的默认规则（与后端 seed 一致）。 */
export const DEFAULT_STATUS_RULES: StatusRules = {
  enabled: true,
  rules: [
    { field: "keyboard_avg_kpm", op: ">=", value: 120, text: "奋笔疾书", tone: "ok" },
    { field: "keyboard_avg_kpm", op: "<", value: 10, text: "干不动一点", tone: "warn" },
  ],
};

/** 新增一条规则时的初始值：填一份能直接保存的样例，用户改数字/文案即可。 */
const NEW_RULE: RuleDraft = {
  field: "cpu_percent",
  op: ">=",
  value: "80",
  text: "忙起来了",
  tone: "busy",
};

/** 编辑态：`value` 用字符串保存，允许中间态（空、`-`、`0.`）而不丢用户输入。 */
interface RuleDraft {
  field: StatusRuleField;
  op: StatusRuleOp;
  value: string;
  text: string;
  tone: StatusRuleTone;
}

interface Draft {
  enabled: boolean;
  rules: RuleDraft[];
}

function str(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const FIELD_VALUES = STATUS_RULE_FIELDS.map((item) => item.value);
const OP_VALUES = STATUS_RULE_OPS.map((item) => item.value);
const TONE_VALUES = STATUS_RULE_TONES.map((item) => item.value);

export function isStatusRuleField(value: unknown): value is StatusRuleField {
  return typeof value === "string" && (FIELD_VALUES as string[]).includes(value);
}

export function isStatusRuleOp(value: unknown): value is StatusRuleOp {
  return typeof value === "string" && (OP_VALUES as string[]).includes(value);
}

export function isStatusRuleTone(value: unknown): value is StatusRuleTone {
  return typeof value === "string" && (TONE_VALUES as string[]).includes(value);
}

/** 把服务端的 `settings.status_rules` 归一成编辑草稿；旧后端没有这组时退回默认两条。 */
export function readStatusRules(source: Record<string, unknown>): Draft {
  const enabled = typeof source["enabled"] === "boolean" ? source["enabled"] : true;
  const rawRules = Array.isArray(source["rules"])
    ? source["rules"]
    : DEFAULT_STATUS_RULES.rules;
  const rules: RuleDraft[] = [];
  for (const raw of rawRules.slice(0, STATUS_RULE_LIMIT)) {
    if (!isRecord(raw)) continue;
    rules.push({
      field: isStatusRuleField(raw["field"]) ? raw["field"] : "cpu_percent",
      op: isStatusRuleOp(raw["op"]) ? raw["op"] : ">=",
      value:
        typeof raw["value"] === "number" && Number.isFinite(raw["value"])
          ? String(raw["value"])
          : "",
      text: str(raw["text"]),
      tone: isStatusRuleTone(raw["tone"]) ? raw["tone"] : "none",
    });
  }
  return { enabled, rules };
}

/** 草稿 → 整组 PUT 的 payload：恰好五个键，且都齐全。 */
export function toStatusRulesPayload(draft: Draft): StatusRules {
  return {
    enabled: draft.enabled,
    rules: draft.rules.map((rule) => ({
      field: rule.field,
      op: rule.op,
      value: Number(rule.value.trim()),
      text: rule.text.trim(),
      tone: rule.tone,
    })),
  };
}

/** 保存前的完整校验；返回第一条错误文案，全部通过返回 null。 */
export function validateStatusRules(draft: Draft): string | null {
  if (draft.rules.length > STATUS_RULE_LIMIT) {
    return `最多只能有 ${String(STATUS_RULE_LIMIT)} 条规则（当前 ${String(draft.rules.length)} 条）`;
  }
  for (const [index, rule] of draft.rules.entries()) {
    const position = index + 1;
    if (!isStatusRuleField(rule.field)) {
      return `第 ${String(position)} 条规则：字段不合法`;
    }
    if (!isStatusRuleOp(rule.op)) {
      return `第 ${String(position)} 条规则：条件不合法`;
    }
    if (!isStatusRuleTone(rule.tone)) {
      return `第 ${String(position)} 条规则：色调不合法`;
    }
    const rawValue = rule.value.trim();
    if (rawValue === "") {
      return `第 ${String(position)} 条规则：数值不能为空`;
    }
    const value = Number(rawValue);
    if (!Number.isFinite(value)) {
      return `第 ${String(position)} 条规则：数值必须是数字`;
    }
    if (value < STATUS_RULE_VALUE_MIN || value > STATUS_RULE_VALUE_MAX) {
      return `第 ${String(position)} 条规则：数值必须在 ${String(
        STATUS_RULE_VALUE_MIN,
      )}–${String(STATUS_RULE_VALUE_MAX)} 之间`;
    }
    const text = rule.text.trim();
    // 控制字符（含换行、制表符）在状态文字里没有意义，跟后端一样拒收。
    if (/[\u0000-\u001f\u007f-\u009f]/.test(rule.text)) {
      return `第 ${String(position)} 条规则：文案不能含控制字符`;
    }
    if (charLength(text) < 1 || charLength(text) > STATUS_RULE_TEXT_LIMIT) {
      return `第 ${String(position)} 条规则：文案需要 1–${String(
        STATUS_RULE_TEXT_LIMIT,
      )} 个字符`;
    }
  }
  return null;
}

type Feedback = { kind: "error" | "notice"; text: string } | null;

export function StatusRulesView({ api, onChanged }: Props) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [busy, setBusy] = useState(false);
  const [presetNotice, setPresetNotice] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const settings = await api.getSettings();
        if (cancelled) return;
        setDraft(readStatusRules(settings["status_rules"] ?? {}));
        setLoadError(null);
      } catch (cause) {
        if (!cancelled) {
          setLoadError(cause instanceof Error ? cause.message : "加载失败");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (draft === null) {
    return <div class="adm-card">{loadError ?? "加载中…"}</div>;
  }

  const patchRule = (index: number, part: Partial<RuleDraft>) => {
    setFeedback(null);
    setPresetNotice(null);
    setDraft((previous) =>
      previous === null
        ? previous
        : {
            ...previous,
            rules: previous.rules.map((rule, position) =>
              position === index ? { ...rule, ...part } : rule,
            ),
          },
    );
  };

  const addRule = () => {
    setFeedback(null);
    setPresetNotice(null);
    setDraft((previous) => {
      if (previous === null || previous.rules.length >= STATUS_RULE_LIMIT) return previous;
      return { ...previous, rules: [...previous.rules, { ...NEW_RULE }] };
    });
  };

  const moveRule = (index: number, delta: number) => {
    setFeedback(null);
    setPresetNotice(null);
    setDraft((previous) => {
      if (previous === null) return previous;
      const target = index + delta;
      const current = previous.rules[index];
      const swap = previous.rules[target];
      if (current === undefined || swap === undefined) return previous;
      const rules = previous.rules.map((rule) => ({ ...rule }));
      rules[index] = swap;
      rules[target] = current;
      return { ...previous, rules };
    });
  };

  const removeRule = (index: number) => {
    setFeedback(null);
    setPresetNotice(null);
    setDraft((previous) =>
      previous === null
        ? previous
        : { ...previous, rules: previous.rules.filter((_rule, position) => position !== index) },
    );
  };

  /** 只填表单、不保存；用户确认后点「保存」才写后端。 */
  const restoreDefaults = () => {
    setFeedback(null);
    setDraft({
      enabled: DEFAULT_STATUS_RULES.enabled,
      rules: DEFAULT_STATUS_RULES.rules.map((rule) => ({
        ...rule,
        value: String(rule.value),
      })),
    });
    setPresetNotice("已填入默认两条规则，点「保存」后生效");
  };

  const save = async () => {
    const invalid = validateStatusRules(draft);
    if (invalid !== null) {
      setFeedback({ kind: "error", text: invalid });
      return;
    }
    setBusy(true);
    setFeedback(null);
    setPresetNotice(null);
    try {
      const payload = toStatusRulesPayload(draft);
      await api.putSetting("status_rules", payload);
      // 用提交后的值回填，让本地草稿与服务端一致（文案已 trim）。
      setDraft(readStatusRules(payload));
      setFeedback({ kind: "notice", text: "已保存，公开页下一次轮询生效" });
      await onChanged();
    } catch (cause) {
      setFeedback({
        kind: "error",
        text: cause instanceof Error ? cause.message : "保存失败",
      });
    } finally {
      setBusy(false);
    }
  };

  const atLimit = draft.rules.length >= STATUS_RULE_LIMIT;

  return (
    <div class="adm-stack">
      <section class="adm-card">
        <h2>状态文案</h2>
        <p class="adm-hint">
          按顺序匹配，第一个命中的规则替换设备状态文字；只在字段新鲜时生效，不改变设备状态本身。
        </p>

        <label class="adm-check">
          <input
            type="checkbox"
            aria-label="启用状态文案规则"
            checked={draft.enabled}
            disabled={busy}
            onChange={(event) => {
              const enabled = (event.currentTarget as HTMLInputElement).checked;
              setFeedback(null);
              setPresetNotice(null);
              setDraft({ ...draft, enabled });
            }}
          />
          <span>启用（{draft.enabled ? "开" : "关"}）</span>
        </label>

        {feedback !== null ? (
          feedback.kind === "error" ? (
            <div class="adm-hint adm-error">{feedback.text}</div>
          ) : (
            <div class="adm-notice">{feedback.text}</div>
          )
        ) : null}

        <div class="adm-row">
          <span class="adm-hint">
            规则（当前 {draft.rules.length} / {STATUS_RULE_LIMIT} 条）
          </span>
          <button
            class="adm-btn adm-btn-ghost adm-btn-sm"
            disabled={busy}
            onClick={restoreDefaults}
          >
            恢复默认两条
          </button>
          {presetNotice !== null ? <span class="adm-hint">{presetNotice}</span> : null}
        </div>

        {draft.rules.length === 0 ? <p class="adm-hint">还没有规则，设备卡片沿用默认状态文字。</p> : null}

        {draft.rules.map((rule, index) => {
          const length = charLength(rule.text);
          const tooLong = length > STATUS_RULE_TEXT_LIMIT;
          return (
            <div class="adm-row adm-rule-row" key={index}>
              <span class="adm-hint adm-rule-index">第 {index + 1} 条</span>
              <select
                class="adm-input"
                aria-label={`第 ${index + 1} 条字段`}
                value={rule.field}
                disabled={busy}
                onChange={(event) => {
                  const value = (event.currentTarget as HTMLSelectElement).value;
                  if (isStatusRuleField(value)) patchRule(index, { field: value });
                }}
              >
                {STATUS_RULE_FIELDS.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
              <select
                class="adm-input adm-input-num"
                aria-label={`第 ${index + 1} 条条件`}
                value={rule.op}
                disabled={busy}
                onChange={(event) => {
                  const value = (event.currentTarget as HTMLSelectElement).value;
                  if (isStatusRuleOp(value)) patchRule(index, { op: value });
                }}
              >
                {STATUS_RULE_OPS.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
              <input
                class="adm-input adm-input-num"
                type="number"
                aria-label={`第 ${index + 1} 条数值`}
                min={STATUS_RULE_VALUE_MIN}
                max={STATUS_RULE_VALUE_MAX}
                value={rule.value}
                disabled={busy}
                onInput={(event) => {
                  patchRule(index, { value: (event.currentTarget as HTMLInputElement).value });
                }}
              />
              <input
                class="adm-input adm-grow"
                aria-label={`第 ${index + 1} 条文案`}
                placeholder="替换后的状态文字（≤40 字）"
                value={rule.text}
                disabled={busy}
                onInput={(event) => {
                  patchRule(index, { text: (event.currentTarget as HTMLInputElement).value });
                }}
              />
              <span class={tooLong ? "adm-error" : "adm-hint"}>
                {length} / {STATUS_RULE_TEXT_LIMIT}
              </span>
              <select
                class="adm-input"
                aria-label={`第 ${index + 1} 条色调`}
                value={rule.tone}
                disabled={busy}
                onChange={(event) => {
                  const value = (event.currentTarget as HTMLSelectElement).value;
                  if (isStatusRuleTone(value)) patchRule(index, { tone: value });
                }}
              >
                {STATUS_RULE_TONES.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
              <button
                class="adm-btn adm-btn-ghost adm-btn-sm"
                aria-label={`上移第 ${index + 1} 条`}
                disabled={busy || index === 0}
                onClick={() => {
                  moveRule(index, -1);
                }}
              >
                上移
              </button>
              <button
                class="adm-btn adm-btn-ghost adm-btn-sm"
                aria-label={`下移第 ${index + 1} 条`}
                disabled={busy || index === draft.rules.length - 1}
                onClick={() => {
                  moveRule(index, 1);
                }}
              >
                下移
              </button>
              <button
                class="adm-btn adm-btn-danger adm-btn-sm"
                aria-label={`删除第 ${index + 1} 条`}
                disabled={busy}
                onClick={() => {
                  removeRule(index);
                }}
              >
                删除
              </button>
            </div>
          );
        })}

        <div class="adm-row adm-row-end">
          <span class="adm-hint">按顺序匹配，首个命中生效；最多 10 条。</span>
          <button class="adm-btn adm-btn-ghost" disabled={busy || atLimit} onClick={addRule}>
            + 添加规则
          </button>
          <button
            class="adm-btn"
            disabled={busy}
            onClick={() => {
              void save();
            }}
          >
            保存
          </button>
        </div>
      </section>
    </div>
  );
}
