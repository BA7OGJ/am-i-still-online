import { useEffect, useRef, useState } from "preact/hooks";

import type {
  AdminApi,
  AdminDevice,
  AdminSession,
  AdminPresence,
  ManualStatusValue,
  ServerVersion,
} from "../api";
import { Heartbeat } from "./Heartbeat";

interface Props {
  api: AdminApi;
  session: AdminSession;
  onChanged: () => Promise<void>;
}

/** 设备轮询间隔：≥10 秒，避免打爆管理端限流。 */
const DEVICE_POLL_MS = 12_000;
/** 保留最近多少次心跳脉冲（够画 6 个槽位即可）。 */
const BEAT_HISTORY = 8;
/** 旧后端没有 online 字段时的估算窗口。 */
const ONLINE_WINDOW_SECONDS = 180;

const MANUAL_OPTIONS: { value: ManualStatusValue["status"]; label: string }[] = [
  { value: "available", label: "可以联系" },
  { value: "busy", label: "暂时忙碌" },
  { value: "resting", label: "正在休息" },
  { value: "later", label: "稍后再联系" },
  { value: "do_not_disturb", label: "请勿打扰" },
];

function fmtTime(seconds: number | null): string {
  if (seconds === null || seconds <= 0) return "—";
  const date = new Date(seconds * 1000);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/** 优先用服务端的 online；旧后端没这个字段时按 last_seen_at 估算。 */
function isDeviceOnline(device: AdminDevice, nowSeconds: number): boolean {
  if (typeof device.online === "boolean") return device.online;
  return device.last_seen_at !== null && nowSeconds - device.last_seen_at <= ONLINE_WINDOW_SECONDS;
}

export function Dashboard({ api, session, onChanged }: Props) {
  const [presence, setPresence] = useState<AdminPresence | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<ManualStatusValue["status"]>("busy");
  const [note, setNote] = useState("");

  const [devices, setDevices] = useState<AdminDevice[] | null>(null);
  const [beats, setBeats] = useState<number[]>([]);
  const lastSeenRef = useRef<number | null>(null);
  const [version, setVersion] = useState<ServerVersion | null>(null);

  const reload = async () => {
    try {
      setPresence(await api.getPresence());
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "加载失败");
    }
  };

  useEffect(() => {
    void reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 心跳只依赖设备列表：轮询 ≥10 秒、页面隐藏时暂停、失败静默（不打断总览主流程）。
  useEffect(() => {
    let timer: number | null = null;
    let cancelled = false;

    const poll = async () => {
      if (document.visibilityState === "hidden") return;
      try {
        const list = await api.listDevices();
        if (cancelled) return;
        setDevices(list);
        const nowSeconds = Date.now() / 1000;
        let latest = 0;
        for (const device of list) {
          if (!isDeviceOnline(device, nowSeconds)) continue;
          if (device.last_seen_at !== null && device.last_seen_at > latest) {
            latest = device.last_seen_at;
          }
        }
        if (latest > 0 && (lastSeenRef.current === null || latest > lastSeenRef.current)) {
          lastSeenRef.current = latest;
          const detectedAt = Date.now();
          setBeats((previous) => [...previous, detectedAt].slice(-BEAT_HISTORY));
        }
      } catch {
        // 心跳只是辅助展示：保留上一次波形，等下一轮再试。
      }
    };

    const stop = () => {
      if (timer !== null) {
        window.clearInterval(timer);
        timer = null;
      }
    };
    const start = () => {
      if (timer !== null) return;
      void poll();
      timer = window.setInterval(() => {
        void poll();
      }, DEVICE_POLL_MS);
    };
    const onVisibility = () => {
      if (document.visibilityState === "hidden") stop();
      else start();
    };

    start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      cancelled = true;
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [api]);

  // 版本行：公开接口，取不到就整行隐藏（源码直跑时 commit 可能为空）。
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const info = await api.getVersion();
        if (!cancelled) setVersion(info);
      } catch {
        if (!cancelled) setVersion(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [api]);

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

  const onlineDevices =
    devices === null
      ? []
      : devices.filter((device) => isDeviceOnline(device, Date.now() / 1000));
  const latestOnlineSeen = onlineDevices.reduce<number | null>((latest, device) => {
    if (device.last_seen_at === null) return latest;
    return latest === null || device.last_seen_at > latest ? device.last_seen_at : latest;
  }, null);

  return (
    <div class="adm-stack">
      {error !== null ? <div class="adm-alert">{error}</div> : null}

      <section class="adm-card">
        <h2>状态总览</h2>
        {devices === null ? (
          <p class="adm-hint">心跳读取中…</p>
        ) : (
          <Heartbeat
            beats={beats}
            onlineCount={onlineDevices.length}
            deviceCount={devices.length}
            lastSeenAt={latestOnlineSeen}
          />
        )}
        <div class="adm-grid-3">
          <div class="adm-stat">
            <span class="adm-stat-label">自动判定</span>
            <span class="adm-stat-value">{presence?.auto_status ?? "—"}</span>
            <span class="adm-stat-hint">{fmtTime(presence?.auto_computed_at ?? 0)}</span>
          </div>
          <div class="adm-stat">
            <span class="adm-stat-label">手动状态</span>
            <span class="adm-stat-value">{presence?.manual?.status ?? "未设置"}</span>
            <span class="adm-stat-hint">{presence?.manual?.note ?? "—"}</span>
          </div>
          <div class="adm-stat">
            <span class="adm-stat-label">设备 / 隐私模式</span>
            <span class="adm-stat-value">
              {session.device_count} / {session.privacy_mode ? "开" : "关"}
            </span>
            <span class="adm-stat-hint">服务端阶段 {session.stage}</span>
          </div>
        </div>
      </section>

      <section class="adm-card">
        <h2>全局开关</h2>
        <div class="adm-row">
          <button
            class="adm-btn"
            disabled={busy}
            onClick={() => {
              void run(() => api.setPrivacyMode(!(presence?.privacy_mode ?? false)));
            }}
          >
            {presence?.privacy_mode === true ? "关闭隐私模式" : "开启隐私模式"}
          </button>
          <button
            class="adm-btn adm-btn-danger"
            disabled={busy}
            onClick={() => {
              void run(() => api.setPauseReporting(true));
            }}
          >
            一键停止全部上报
          </button>
          <button
            class="adm-btn"
            disabled={busy}
            onClick={() => {
              void run(() => api.setPauseReporting(false));
            }}
          >
            恢复上报
          </button>
        </div>
        <p class="adm-hint">
          隐私模式：公开页只显示统一提示，不渲染任何设备数据。停止上报会把所有设备置为禁用，
          客户端下次请求收到 403 后暂停。
        </p>
      </section>

      <section class="adm-card">
        <h2>手动状态</h2>
        <div class="adm-row">
          <select
            class="adm-input"
            value={status}
            onChange={(event) => {
              setStatus((event.currentTarget as HTMLSelectElement).value as ManualStatusValue["status"]);
            }}
          >
            {MANUAL_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
          <input
            class="adm-input adm-grow"
            placeholder="备注（可选，≤80 字）"
            maxLength={80}
            value={note}
            onInput={(event) => {
              setNote((event.currentTarget as HTMLInputElement).value);
            }}
          />
          <button
            class="adm-btn"
            disabled={busy}
            onClick={() => {
              void run(() => api.setManual({ status, note: note.trim() === "" ? null : note.trim() }));
            }}
          >
            应用
          </button>
          <button
            class="adm-btn adm-btn-ghost"
            disabled={busy}
            onClick={() => {
              void run(async () => {
                await api.clearManual();
                setNote("");
              });
            }}
          >
            清除
          </button>
        </div>
        <p class="adm-hint">手动状态优先于自动判定；清除后回到自动计算。</p>
      </section>

      {version !== null &&
      typeof version.version === "string" &&
      version.version.trim() !== "" ? (
        <p class="adm-hint adm-version" data-testid="server-version">
          服务端 v{version.version}
          {typeof version.commit === "string" && version.commit !== ""
            ? ` · ${version.commit.slice(0, 7)}`
            : ""}
        </p>
      ) : null}
    </div>
  );
}
