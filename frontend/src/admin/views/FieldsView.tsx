import { useEffect, useState } from "preact/hooks";

import type { AdminApi, FieldDefinition, FieldPrivacy } from "../api";

interface Props {
  api: AdminApi;
  onChanged: () => Promise<void>;
}

const PRIVACY_LABELS: Record<FieldPrivacy, string> = {
  public: "公开",
  private: "仅存储",
  hidden: "停用",
};

const TYPE_LABELS: Record<string, string> = {
  boolean: "布尔",
  percentage: "百分比",
  integer: "整数",
  duration: "时长",
  timestamp: "时间戳",
  enum: "枚举",
  structured: "结构化",
  float: "小数",
  string: "文本",
};

function typeLabel(field: FieldDefinition): string {
  const base = TYPE_LABELS[field.value_type] ?? field.value_type;
  return field.enum_values !== null && field.enum_values.length > 0
    ? `${base}（${field.enum_values.join(" / ")}）`
    : base;
}

export function FieldsView({ api, onChanged }: Props) {
  const [fields, setFields] = useState<FieldDefinition[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const reload = async () => {
    try {
      setFields(await api.listFields());
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "加载失败");
    }
  };

  useEffect(() => {
    void reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const patch = async (
    key: string,
    payload: { privacy?: FieldPrivacy; ttl_seconds?: number; min_interval_seconds?: number },
  ) => {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      await api.patchField(key, payload);
      await reload();
      await onChanged();
      setNotice(`已保存 ${key}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "保存失败");
    } finally {
      setBusy(null);
    }
  };

  const remove = async (key: string) => {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      const result = await api.deleteField(key);
      await reload();
      await onChanged();
      setNotice(`已删除 ${key}（清掉 ${String(result.removed_values)} 条历史取值）`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "删除失败");
    } finally {
      setBusy(null);
    }
  };

  if (fields === null) {
    return <div class="adm-card">{error ?? "加载中…"}</div>;
  }

  const grouped: { title: string; items: FieldDefinition[] }[] = [
    { title: "正在接收", items: fields.filter((f) => f.privacy !== "hidden") },
    { title: "已停用", items: fields.filter((f) => f.privacy === "hidden") },
  ];

  return (
    <section class="adm-card">
      <h2>键值管理</h2>
      <p class="adm-hint">
        这里列出服务端能接收的全部字段。**停用**后上报会被拒收（历史值保留，可随时恢复）；
        <strong>删除</strong>只对自定义字段开放，内置字段请用停用——否则下次启动会被重新种回来。
      </p>

      {error !== null ? <div class="adm-alert">{error}</div> : null}
      {notice !== null ? <div class="adm-notice">{notice}</div> : null}

      {grouped.map((group) => (
        <div class="adm-stack" key={group.title}>
          <h3 class="adm-hint">
            {group.title}（{group.items.length}）
          </h3>
          {group.items.length === 0 ? (
            <p class="adm-hint">没有字段。</p>
          ) : (
            <table class="adm-table">
              <thead>
                <tr>
                  <th>键</th>
                  <th>名称</th>
                  <th>类型</th>
                  <th>隐私</th>
                  <th>新鲜度 ttl / 最小间隔（秒）</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {group.items.map((field) => (
                  <tr key={field.key}>
                    <td>
                      <code>{field.key}</code>
                    </td>
                    <td>{field.label}</td>
                    <td class="adm-hint">{typeLabel(field)}</td>
                    <td>
                      <select
                        class="adm-input adm-input-num"
                        value={field.privacy}
                        disabled={busy === field.key}
                        onChange={(event) => {
                          const value = (event.currentTarget as HTMLSelectElement)
                            .value as FieldPrivacy;
                          void patch(field.key, { privacy: value });
                        }}
                      >
                        {(Object.keys(PRIVACY_LABELS) as FieldPrivacy[]).map((privacy) => (
                          <option key={privacy} value={privacy}>
                            {PRIVACY_LABELS[privacy]}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td>
                      <div class="adm-row">
                        <input
                          class="adm-input adm-input-num"
                          type="number"
                          min={5}
                          max={86400}
                          value={field.ttl_seconds}
                          disabled={busy === field.key}
                          onChange={(event) => {
                            const value = Number((event.currentTarget as HTMLInputElement).value);
                            if (Number.isFinite(value) && value >= 5) {
                              void patch(field.key, { ttl_seconds: Math.trunc(value) });
                            }
                          }}
                        />
                        <input
                          class="adm-input adm-input-num"
                          type="number"
                          min={1}
                          max={3600}
                          value={field.min_interval_seconds}
                          disabled={busy === field.key}
                          onChange={(event) => {
                            const value = Number((event.currentTarget as HTMLInputElement).value);
                            if (Number.isFinite(value) && value >= 1) {
                              void patch(field.key, {
                                min_interval_seconds: Math.trunc(value),
                              });
                            }
                          }}
                        />
                      </div>
                    </td>
                    <td>
                      {field.builtin ? (
                        <span class="adm-tag">内置</span>
                      ) : (
                        <button
                          class="adm-btn adm-btn-sm adm-btn-danger"
                          disabled={busy === field.key}
                          onClick={() => void remove(field.key)}
                        >
                          删除
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ))}
    </section>
  );
}
