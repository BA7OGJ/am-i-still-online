/** 总览页：心跳接入设备列表、版本行取不到时隐藏。 */

import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AdminApi, AdminDevice, AdminPresence, AdminSession, ServerVersion } from "../src/admin/api";
import { Dashboard } from "../src/admin/views/Dashboard";

afterEach(cleanup);

const NOW = Math.floor(Date.now() / 1000);

const SESSION: AdminSession = {
  ok: true,
  stage: 3,
  server_time: NOW,
  device_count: 2,
  privacy_mode: false,
  capabilities: [],
};

const PRESENCE: AdminPresence = {
  manual: null,
  auto_status: "likely_active",
  auto_computed_at: NOW,
  privacy_mode: false,
};

function makeDevice(overrides: Partial<AdminDevice>): AdminDevice {
  return {
    id: "dev_1",
    slug: "desktop",
    display_name: "主机",
    kind: "desktop",
    platform: "windows",
    enabled: true,
    visible_public: true,
    sort_order: 0,
    created_at: NOW - 1_000,
    last_seen_at: NOW,
    tokens: [],
    ...overrides,
  };
}

function makeApi(options: {
  devices: AdminDevice[];
  version: ServerVersion | null;
}) {
  const getVersion = vi.fn(async () => {
    if (options.version === null) throw new Error("404");
    return options.version;
  });
  const api = {
    getPresence: vi.fn(async () => PRESENCE),
    listDevices: vi.fn(async () => options.devices),
    getVersion,
  } as unknown as AdminApi;
  return { api, getVersion };
}

describe("Dashboard", () => {
  it("版本接口可用时在底部显示 服务端 v版本 · 短哈希", async () => {
    const { api } = makeApi({
      devices: [makeDevice({})],
      version: {
        name: "presence",
        version: "0.2.0",
        api: "v1",
        commit: "abc1234deadbeef",
        built_at: null,
      },
    });
    render(<Dashboard api={api} session={SESSION} onChanged={async () => undefined} />);

    const line = await screen.findByTestId("server-version");
    expect(line.textContent).toBe("服务端 v0.2.0 · abc1234");
  });

  it("版本接口取不到时整行隐藏", async () => {
    const { api, getVersion } = makeApi({
      devices: [makeDevice({})],
      version: null,
    });
    render(<Dashboard api={api} session={SESSION} onChanged={async () => undefined} />);

    await waitFor(() => {
      expect(getVersion).toHaveBeenCalled();
    });
    await screen.findByText("状态总览");
    expect(screen.queryByTestId("server-version")).toBeNull();
  });

  it("设备列表里的在线心跳接入波形与在线数", async () => {
    const { api } = makeApi({
      devices: [
        makeDevice({ id: "dev_online", online: true, last_seen_at: NOW }),
        makeDevice({ id: "dev_offline", online: false, last_seen_at: NOW - 9_000 }),
      ],
      version: null,
    });
    render(<Dashboard api={api} session={SESSION} onChanged={async () => undefined} />);

    const svg = await screen.findByTestId("heartbeat-svg");
    expect(screen.getByTestId("heartbeat-online").textContent).toContain("在线 1 / 2 台");
    expect(svg.getAttribute("data-beats")).toBe("1");
    expect(screen.getByTestId("heartbeat-status").textContent).toMatch(/最后心跳/);
  });
});
