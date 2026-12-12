/**
 * 管理端 API 客户端的契约测试。
 *
 * 目的：管理台与后端的唯一耦合点是这些 URL 与请求头，
 * 这里把它们钉住，改后端路由或漏带 Token 时会立刻失败。
 */

import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, createApi } from "../src/admin/api";

function mockFetch(response: { status: number; body?: unknown }) {
  const spy = vi.fn(async () => {
    const text = response.body === undefined ? "" : JSON.stringify(response.body);
    return new Response(text, { status: response.status });
  });
  vi.stubGlobal("fetch", spy);
  return spy;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("admin api", () => {
  it("所有请求都带 Bearer Token，且打到 /api/v1/admin", async () => {
    const spy = mockFetch({
      status: 200,
      body: {
        ok: true,
        stage: 3,
        server_time: 1,
        device_count: 0,
        privacy_mode: false,
        capabilities: [],
      },
    });
    const api = createApi("adm-token");
    const session = await api.session();
    expect(session.stage).toBe(3);
    const call = spy.mock.calls[0] as unknown as [string, RequestInit];
    expect(call[0]).toBe("/api/v1/admin/session");
    expect((call[1].headers as Record<string, string>)["Authorization"]).toBe(
      "Bearer adm-token",
    );
  });

  it("键值列表解包 fields，并保留枚举与内置标记", async () => {
    mockFetch({
      status: 200,
      body: {
        fields: [
          {
            key: "power_mode",
            label: "电源模式",
            value_type: "enum",
            unit: null,
            icon: "battery",
            privacy: "public",
            enum_values: ["performance", "balanced", "power-saver"],
            ttl_seconds: 300,
            min_interval_seconds: 60,
            builtin: true,
          },
        ],
      },
    });
    const fields = await createApi("t").listFields();
    expect(fields).toHaveLength(1);
    expect(fields[0]?.enum_values).toEqual(["performance", "balanced", "power-saver"]);
    expect(fields[0]?.builtin).toBe(true);
  });

  it("PATCH 字段打到 /fields/{key} 且只发可改项", async () => {
    const spy = mockFetch({
      status: 200,
      body: {
        ok: true,
        field: {
          key: "cpu_percent",
          label: "CPU",
          value_type: "percentage",
          unit: "%",
          icon: "cpu",
          privacy: "hidden",
          enum_values: null,
          ttl_seconds: 300,
          min_interval_seconds: 30,
          builtin: true,
        },
      },
    });
    const field = await createApi("t").patchField("cpu_percent", {
      privacy: "hidden",
      ttl_seconds: 300,
    });
    expect(field.privacy).toBe("hidden");
    const call = spy.mock.calls[0] as unknown as [string, RequestInit];
    expect(call[0]).toBe("/api/v1/admin/fields/cpu_percent");
    expect(call[1].method).toBe("PATCH");
    expect(JSON.parse(String(call[1].body))).toEqual({ privacy: "hidden", ttl_seconds: 300 });
  });

  it("DELETE 字段返回清掉的历史取值条数", async () => {
    const spy = mockFetch({ status: 200, body: { ok: true, key: "room_temp", removed_values: 3 } });
    const result = await createApi("t").deleteField("room_temp");
    expect(result.removed_values).toBe(3);
    const call = spy.mock.calls[0] as unknown as [string, RequestInit];
    expect(call[0]).toBe("/api/v1/admin/fields/room_temp");
    expect(call[1].method).toBe("DELETE");
  });

  it("设备列表解包 devices 字段", async () => {
    mockFetch({ status: 200, body: { devices: [{ id: "dev_1" }] } });
    const devices = await createApi("t").listDevices();
    expect(devices[0]?.id).toBe("dev_1");
  });

  it("401 归一成 ApiError 且带状态码", async () => {
    mockFetch({ status: 401, body: { error: { code: "unauthorized", message: "无效" } } });
    await expect(createApi("bad").session()).rejects.toMatchObject({
      status: 401,
      code: "unauthorized",
    });
  });

  it("网络异常归一成 status=0", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("boom");
      }),
    );
    const error = await createApi("t")
      .session()
      .catch((cause: unknown) => cause);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(0);
  });

  it("保存设置发送整组对象（服务端是整组替换语义）", async () => {
    const spy = mockFetch({ status: 200, body: { ok: true } });
    await createApi("t").putSetting("public_options", { show_app_name: false });
    const call = spy.mock.calls[0] as unknown as [string, RequestInit];
    expect(call[0]).toBe("/api/v1/admin/settings/public_options");
    expect(call[1].method).toBe("PUT");
    expect(JSON.parse(String(call[1].body))).toEqual({
      value: { show_app_name: false },
    });
  });

  it("版本接口打到公开路径，且不带管理 Token", async () => {
    const spy = mockFetch({
      status: 200,
      body: {
        name: "presence",
        version: "0.2.0",
        api: "v1",
        commit: "abc1234",
        built_at: null,
      },
    });
    const info = await createApi("secret-token").getVersion();
    expect(info.version).toBe("0.2.0");
    expect(info.commit).toBe("abc1234");
    const call = spy.mock.calls[0] as unknown as [string, RequestInit];
    expect(call[0]).toBe("/api/v1/public/version");
    const headers = (call[1]?.headers ?? {}) as Record<string, string>;
    expect(headers["Authorization"]).toBeUndefined();
  });

  it("状态文案整组保存打到 /settings/status_rules，body 包成 {value}", async () => {
    const spy = mockFetch({ status: 200, body: { ok: true } });
    const rules = {
      enabled: true,
      rules: [
        {
          field: "keyboard_avg_kpm",
          op: ">=",
          value: 120,
          text: "奋笔疾书",
          tone: "ok",
        },
      ],
    };
    await createApi("t").putSetting("status_rules", rules);

    const call = spy.mock.calls[0] as unknown as [string, RequestInit];
    expect(call[0]).toBe("/api/v1/admin/settings/status_rules");
    expect(call[1].method).toBe("PUT");
    expect(JSON.parse(String(call[1].body))).toEqual({ value: rules });
  });

  it("主题整组保存打到 /settings/theme，body 带 mode 且不含 ui 的键", async () => {
    const spy = mockFetch({ status: 200, body: { ok: true } });
    const theme = {
      mode: "light",
      accent: "#4f7cf7",
      accent2: "#f48fb1",
      background: "gradient",
      background_value: "linear-gradient(160deg,#f7faff,#fdf3f8)",
      overlay: 0.08,
      card_opacity: 0.92,
    };
    await createApi("t").putSetting("theme", theme);

    const call = spy.mock.calls[0] as unknown as [string, RequestInit];
    expect(call[0]).toBe("/api/v1/admin/settings/theme");
    expect(call[1].method).toBe("PUT");
    const body = JSON.parse(String(call[1].body)) as { value: Record<string, unknown> };
    expect(body.value["mode"]).toBe("light");
    expect(Object.keys(body.value).sort()).toEqual([
      "accent",
      "accent2",
      "background",
      "background_value",
      "card_opacity",
      "mode",
      "overlay",
    ]);
  });
});
