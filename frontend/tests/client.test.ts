import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchPresence, parsePayload } from "../src/api/client";
import { PRIVACY_PAYLOAD, makePresence } from "./fixtures";

function jsonResponse(body: unknown, init: { status?: number; etag?: string } = {}): Response {
  return new Response(JSON.stringify(body), {
    status: init.status ?? 200,
    headers: {
      "Content-Type": "application/json",
      ...(init.etag === undefined ? {} : { ETag: init.etag }),
    },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("fetchPresence", () => {
  it("200 返回解析后的负载与 ETag", async () => {
    const payload = makePresence();
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(payload, { etag: 'W/"abc"' }));
    vi.stubGlobal("fetch", fetchMock);

    const outcome = await fetchPresence(null);
    expect(outcome.status).toBe("updated");
    if (outcome.status === "updated") {
      expect(outcome.payload.presence.level).toBe("likely_active");
      expect(outcome.etag).toBe('W/"abc"');
    }
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const headers = init.headers as Record<string, string>;
    expect(headers["If-None-Match"]).toBeUndefined();
  });

  it("带 ETag 时发送 If-None-Match，304 表示未变化", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(null, { status: 304 }));
    vi.stubGlobal("fetch", fetchMock);

    const outcome = await fetchPresence('W/"abc"');
    expect(outcome).toEqual({ status: "not-modified" });
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const headers = init.headers as Record<string, string>;
    expect(headers["If-None-Match"]).toBe('W/"abc"');
  });

  it("非 2xx 返回错误，不产生负载", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 503 })));
    const outcome = await fetchPresence(null);
    expect(outcome.status).toBe("error");
  });

  it("网络异常返回错误", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("boom")));
    const outcome = await fetchPresence(null);
    expect(outcome).toEqual({ status: "error", error: "boom" });
  });

  it("结构非法时抛错（不用半截数据渲染）", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ presence: {} })));
    const outcome = await fetchPresence(null);
    expect(outcome.status).toBe("error");
  });
});

describe("parsePayload", () => {
  it("识别隐私模式负载", () => {
    const parsed = parsePayload(PRIVACY_PAYLOAD);
    expect(parsed.privacy_mode).toBe(true);
    expect(parsed.devices).toEqual([]);
  });

  it("拒绝缺少 profile 的普通负载", () => {
    expect(() => parsePayload({ presence: { label: "x", level: "unknown" }, devices: [] })).toThrow(
      TypeError,
    );
  });

  it("拒绝 devices 非数组", () => {
    expect(() =>
      parsePayload({
        presence: { label: "x", level: "unknown" },
        profile: { nickname: "n" },
        devices: "nope",
      }),
    ).toThrow(TypeError);
  });
});
