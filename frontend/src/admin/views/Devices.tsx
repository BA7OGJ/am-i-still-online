import { useEffect, useState } from "preact/hooks";

import type { AdminApi, AdminDevice, DeviceKind, DevicePlatform } from "../api";

interface Props {
  api: AdminApi;
  onChanged: () => Promise<void>;
}

const KINDS: DeviceKind[] = ["desktop", "laptop", "phone", "watch", "other"];
const PLATFORMS: DevicePlatform[] = [
  "windows",
  "linux",
  "macos",
  "android",
  "ios",
  "legacy",
  "other",
];

function fmtTime(seconds: number | null): string {
  if (seconds === null || seconds <= 0) return "—";
  const date = new Date(seconds * 1000);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function Devices({ api, onChanged }: Props) {
  const [devices, setDevices] = useState<AdminDevice[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [slug, setSlug] = useState("");
  const [name, setName] = useState("");
  const [kind, setKind] = useState<DeviceKind>("desktop");
  const [platform, setPlatform] = useState<DevicePlatform>("windows");

  const reload = async () => {
    try {
      setDevices(await api.listDevices());
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "加载失败");
    }
  };

  useEffect(() => {
    void reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      await reload();
      await onChanged();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "操作失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div class="adm-stack">
      {error !== null ? <div class="adm-alert">{error}</div> : null}
      {notice !== null ? <div class="adm-notice">{notice}</div> : null}

      <section class="adm-card">
        <h2>新建设备</h2>
        <div class="adm-row">
          <input
            class="adm-input"
            placeholder="slug（小写字母/数字/-）"
            value={slug}
            onInput={(event) => {
              setSlug((event.currentTarget as HTMLInputElement).value);
            }}
          />
          <input
            class="adm-input"
            placeholder="显示名"
            value={name}
            onInput={(event) => {
              setName((event.currentTarget as HTMLInputElement).value);
            }}
          />
          <select
            class="adm-input"
            value={kind}
            onChange={(event) => {
              setKind((event.currentTarget as HTMLSelectElement).value as DeviceKind);
            }}
          >
            {KINDS.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
          <select
            class="adm-input"
            value={platform}
            onChange={(event) => {
              setPlatform((event.currentTarget as HTMLSelectElement).value as DevicePlatform);
            }}
          >
            {PLATFORMS.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
          <button
            class="adm-btn"
            disabled={busy}
            onClick={() => {
              void run(async () => {
                const created = await api.createDevice({
                  slug: slug.trim(),
                  display_name: name.trim() === "" ? slug.trim() : name.trim(),
                  kind,
                  platform,
                });
                setNotice(
                  `设备已创建：${created.device.id}。Token 只显示这一次，请立刻复制到客户端：${created.token}`,
                );
                setSlug("");
                setName("");
              });
            }}
          >
            创建
          </button>
        </div>
        <p class="adm-hint">创建后会自动签发一个设备 Token，明文只返回一次。</p>
      </section>

      <section class="adm-card">
        <h2>设备列表（{devices.length}）</h2>
        {devices.length === 0 ? <p class="adm-hint">还没有设备。</p> : null}
        <div class="adm-devices">
          {devices.map((device) => (
            <article key={device.id} class="adm-device">
              <div class="adm-device-head">
                <div>
                  <div class="adm-device-name">{device.display_name}</div>
                  <div class="adm-device-meta">
                    {device.id} · {device.slug} · {device.kind}/{device.platform} · 最后心跳{" "}
                    {fmtTime(device.last_seen_at)}
                  </div>
                </div>
                <div class="adm-row">
                  <label class="adm-check">
                    <input
                      type="checkbox"
                      checked={device.enabled}
                      onChange={(event) => {
                        const enabled = (event.currentTarget as HTMLInputElement).checked;
                        void run(async () => {
                          await api.patchDevice(device.id, { enabled });
                        });
                      }}
                    />
                    启用
                  </label>
                  <label class="adm-check">
                    <input
                      type="checkbox"
                      checked={device.visible_public}
                      onChange={(event) => {
                        const visible = (event.currentTarget as HTMLInputElement).checked;
                        void run(async () => {
                          await api.patchDevice(device.id, { visible_public: visible });
                        });
                      }}
                    />
                    公开
                  </label>
                  <input
                    class="adm-input adm-input-num"
                    type="number"
                    min={0}
                    value={device.sort_order}
                    onChange={(event) => {
                      const sortOrder = Number((event.currentTarget as HTMLInputElement).value);
                      void run(async () => {
                        await api.patchDevice(device.id, { sort_order: sortOrder });
                      });
                    }}
                  />
                </div>
              </div>

              <div class="adm-row">
                <input
                  class="adm-input adm-grow"
                  defaultValue={device.display_name}
                  onBlur={(event) => {
                    const value = (event.currentTarget as HTMLInputElement).value.trim();
                    if (value === "" || value === device.display_name) return;
                    void run(async () => {
                      await api.patchDevice(device.id, { display_name: value });
                    });
                  }}
                />
                <button
                  class="adm-btn"
                  disabled={busy}
                  onClick={() => {
                    void run(async () => {
                      const issued = await api.createToken(device.id);
                      setNotice(`新 Token（只显示一次）：${issued.token}`);
                    });
                  }}
                >
                  签发 Token
                </button>
              </div>

              <TokenList device={device} api={api} run={run} />
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}

function TokenList({
  device,
  api,
  run,
}: {
  device: AdminDevice;
  api: AdminApi;
  run: (action: () => Promise<void>) => Promise<void>;
}) {
  if (device.tokens.length === 0) {
    return <p class="adm-hint">暂无 Token。</p>;
  }
  return (
    <ul class="adm-tokens">
      {device.tokens.map((token) => (
        <li key={token.id}>
          <code>{token.prefix}…</code>
          <span class="adm-hint">
            创建 {fmtTime(token.created_at)} · 最后使用 {fmtTime(token.last_used_at)}
          </span>
          {token.revoked_at !== null ? (
            <span class="adm-tag">已撤销</span>
          ) : (
            <button
              class="adm-btn adm-btn-ghost adm-btn-sm"
              onClick={() => {
                void run(async () => {
                  await api.revokeToken(token.id);
                });
              }}
            >
              撤销
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}
