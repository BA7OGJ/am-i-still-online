import type { PublicDevice } from "../api/types";
import {
  asBoolean,
  asForeground,
  asNumber,
  asString,
  CATEGORY_CLASS,
  CATEGORY_LABELS,
  DEVICE_ICONS,
  deviceDotClass,
  deviceTagClass,
  fmtAgo,
  fmtUptime,
  keyboardLevel,
  NETWORK_LABELS,
  PLATFORM_LABELS,
  POWER_MODE_LABELS,
} from "../lib/format";
import { FreshnessBadge } from "./FreshnessBadge";

function Meter({ label, value }: { label: string; value: number | null }) {
  const percent = value === null ? 0 : Math.max(0, Math.min(100, value));
  return (
    <div class="meter">
      <div class="meter-row">
        <span>{label}</span>
        <span>{value === null ? "—" : `${value.toFixed(0)}%`}</span>
      </div>
      <div class="bar">
        <span style={{ width: `${String(percent)}%` }} />
      </div>
    </div>
  );
}

function PhoneBody({ device }: { device: PublicDevice }) {
  const battery = asNumber(device.fields["battery_percent"]);
  const charging = asBoolean(device.fields["charging"]);
  const network = asString(device.fields["network_type"]);
  const screenOn = asBoolean(device.fields["screen_on"]);
  const percent = battery === null ? 0 : Math.max(0, Math.min(100, battery));

  return (
    <>
      <div class="meter">
        <div class="meter-row">
          <span>电量</span>
          <span>
            {battery === null ? "—" : `${battery.toFixed(0)}%`}
            {charging === true ? " ⚡" : ""}
          </span>
        </div>
        <div class="bar">
          <span style={{ width: `${String(percent)}%` }} />
        </div>
      </div>
      <div class="presence-meta">
        <span class="pill">{network === null ? "网络未知" : (NETWORK_LABELS[network] ?? "网络未知")}</span>
        <span class="pill">
          {screenOn === null ? "屏幕状态未知" : `屏幕${screenOn ? "亮起" : "熄灭"}`}
        </span>
      </div>
    </>
  );
}

function ComputerBody({ device }: { device: PublicDevice }) {
  const cpu = asNumber(device.fields["cpu_percent"]);
  const memory = asNumber(device.fields["memory_percent"]);
  const battery = asNumber(device.fields["battery_percent"]);
  const charging = asBoolean(device.fields["charging"]);
  const network = asString(device.fields["network_type"]);
  const powerMode = asString(device.fields["power_mode"]);
  const keyboard = keyboardLevel(
    asNumber(device.fields["keyboard_last_1m"]),
    asBoolean(device.fields["keyboard_active"]),
  );
  const uptime = fmtUptime(asNumber(device.fields["uptime_seconds"]));

  return (
    <>
      <Meter label="CPU" value={cpu} />
      <Meter label="内存" value={memory} />
      {battery !== null ? <Meter label="电量" value={battery} /> : null}
      <div class="presence-meta">
        <span class="pill">键盘 {keyboard ?? "—"}</span>
        <span class="pill">运行 {uptime}</span>
        {charging !== null ? <span class="pill">{charging ? "充电中" : "未充电"}</span> : null}
        {network !== null ? (
          <span class="pill">{NETWORK_LABELS[network] ?? "网络未知"}</span>
        ) : null}
        {powerMode !== null ? (
          <span class="pill">
            电源 {POWER_MODE_LABELS[powerMode] ?? "模式未知"}
          </span>
        ) : null}
      </div>
    </>
  );
}

export function DeviceCard({ device }: { device: PublicDevice }) {
  const offline = !device.online || device.state === "offline";
  const stale = device.freshness === "stale";
  const foreground = asForeground(device.fields["foreground"]);
  const stateClass = deviceTagClass(device.state);
  const cardClass = ["card", "device", offline ? "offline" : stale ? "stale" : ""]
    .filter(Boolean)
    .join(" ");

  const foregroundLine = foreground !== null ? (
    <div class="foreground">
      <span class="app-name">
        {foreground.display_name ?? CATEGORY_LABELS[foreground.category] ?? "其他应用"}
      </span>
      {foreground.title !== undefined ? (
        <span class="app-title" title={foreground.title}>
          {foreground.title}
        </span>
      ) : null}
      <span class={`cat ${CATEGORY_CLASS[foreground.category] ?? ""}`}>
        {CATEGORY_LABELS[foreground.category] ?? "其他"}
      </span>
    </div>
  ) : (
    <div class="foreground" style={{ color: "var(--text-faint)" }}>
      {offline ? "—" : "前台不可用"}
    </div>
  );

  return (
    <article class={cardClass}>
      <div class="device-head">
        <div class="device-name">
          <span class="device-icon" aria-hidden="true">
            {DEVICE_ICONS[device.kind] ?? "🔲"}
          </span>
          {device.display_name}
        </div>
        <span class={`state-tag ${stateClass}`}>{device.state_label}</span>
      </div>

      {foregroundLine}

      {device.kind === "phone" ? (
        <PhoneBody device={device} />
      ) : offline ? (
        <div class="presence-meta">离线，暂无实时数据</div>
      ) : (
        <ComputerBody device={device} />
      )}

      <div class="device-foot">
        <span>
          <span
            class={`dot ${deviceDotClass(device.state)}`}
            style={{ width: "7px", height: "7px", marginRight: "6px" }}
            aria-hidden="true"
          />
          {PLATFORM_LABELS[device.platform] ?? device.platform}
        </span>
        <span>
          <FreshnessBadge freshness={device.freshness} />{" "}
          {fmtAgo(device.last_seen_at === null ? null : Math.floor(Date.now() / 1000) - device.last_seen_at)}
        </span>
      </div>
    </article>
  );
}
