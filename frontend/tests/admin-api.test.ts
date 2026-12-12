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
});
