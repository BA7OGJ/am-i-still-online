import { useEffect, useState } from "preact/hooks";

import { fetchWhoami } from "../api/client";
import type { WhoamiPayload } from "../api/types";
import {
  browserLabel,
  DEVICE_TYPE_LABELS,
  fetchProbeIp,
  ipsDiffer,
  osLabel,
} from "../lib/visitor";

interface VisitorCardProps {
  /** `ui.visitor_card.probe_url`（已校验为 http(s)）；空表示不探测。 */
  probeUrl?: string;
}

/** 访客信息卡：只展示「访客自己」这一次访问的信息。
 *
 * 隐私：不写 localStorage、不发给后端；whoami 失败就整卡不渲染（静默降级），
 * 外部探测失败只保留服务器 IP，不弹错误横幅。
 */
export function VisitorCard({ probeUrl = "" }: VisitorCardProps) {
  const [info, setInfo] = useState<WhoamiPayload | null>(null);
  const [probeIp, setProbeIp] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    const load = async (): Promise<void> => {
      const data = await fetchWhoami();
      if (cancelled || data === null) return;
      setInfo(data);

      const target = probeUrl !== "" ? probeUrl : data.probe_url;
      if (target === "") return;
      const external = await fetchProbeIp(target);
      if (!cancelled && external !== null) {
        setProbeIp(external);
      }
    };

    void load();
    return () => {
      cancelled = true;
    };
  }, [probeUrl]);

  if (info === null) return null;

  const mismatch = ipsDiffer(info.ip, probeIp);

  return (
    <section class="card visitor-card" aria-label="访客信息">
      <div class="visitor-head">
        <span class="label">访客</span>
        <span class="visitor-hint">仅本次访问可见，不缓存</span>
      </div>

      <dl class="visitor-grid">
        <div class="visitor-item">
          <dt>IP</dt>
          <dd class="visitor-ip">{info.ip ?? "未知"}</dd>
        </div>
        <div class="visitor-item">
          <dt>设备</dt>
          <dd>{DEVICE_TYPE_LABELS[info.device.type]}</dd>
        </div>
        <div class="visitor-item">
          <dt>系统</dt>
          <dd>{osLabel(info.device.os)}</dd>
        </div>
        <div class="visitor-item">
          <dt>浏览器</dt>
          <dd>{browserLabel(info.device.browser)}</dd>
        </div>
        {probeIp !== null ? (
          <div class="visitor-item">
            <dt>外部探测</dt>
            <dd class="visitor-ip">{probeIp}</dd>
          </div>
        ) : null}
      </dl>

      {mismatch ? <p class="visitor-note">两者不一致（可能经代理）</p> : null}
    </section>
  );
}
