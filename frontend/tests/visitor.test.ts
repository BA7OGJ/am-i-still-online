import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchWhoami, parseWhoami } from "../src/api/client";
import {
  browserLabel,
  DEVICE_TYPE_LABELS,
  fetchProbeIp,
  ipsDiffer,
  osLabel,
  parseProbeIp,
} from "../src/lib/visitor";
import { makeWhoami } from "./fixtures";

afterEach(() => {
  vi.unstubAllGlobals();
});

function textResponse(body: string, status = 200): Response {
  return new Response(body, { status, headers: { "Content-Type": "text/plain" } });
}

describe("parseProbeIp", () => {
  it("兼容纯文本（含换行/空白）", () => {
    expect(parseProbeIp("203.0.113.7\n")).toBe("203.0.113.7");
    expect(parseProbeIp("  198.51.100.4  ")).toBe("198.51.100.4");
    expect(parseProbeIp("2001:db8::1")).toBe("2001:db8::1");
  });

  it("兼容 JSON（ip.sb / 自建服务）", () => {
    expect(parseProbeIp('{"ip": "203.0.113.9"}')).toBe("203.0.113.9");
    expect(parseProbeIp('{ "ip" : "2001:db8::2" }')).toBe("2001:db8::2");
    expect(parseProbeIp('{"ip":"198.51.100.4"}  \n')).toBe("198.51.100.4");
  });

  it("不认识的内容返回 null（不猜）", () => {
    expect(parseProbeIp("")).toBe(null);
    expect(parseProbeIp("not an ip")).toBe(null);
    expect(parseProbeIp('{"error": "quota"}')).toBe(null);
    expect(parseProbeIp("<html>blocked</html>")).toBe(null);
  });
});

describe("fetchProbeIp", () => {
  it("拒绝非 http(s) 地址，且不发请求", async () => {
    const mock = vi.fn();
    vi.stubGlobal("fetch", mock);
    expect(await fetchProbeIp("javascript:alert(1)")).toBe(null);
    expect(mock).not.toHaveBeenCalled();
  });

  it("解析纯文本探测结果", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(textResponse("203.0.113.7")));
    expect(await fetchProbeIp("https://ipv4.icanhazip.com")).toBe("203.0.113.7");
  });

  it("解析 JSON 探测结果", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(textResponse(JSON.stringify({ ip: "203.0.113.9" }))),
    );
    expect(await fetchProbeIp("https://api.ip.sb/ip")).toBe("203.0.113.9");
  });

  it("非 2xx / 网络异常 / 内容不认识都返回 null", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(textResponse("blocked", 503)));
    expect(await fetchProbeIp("https://ifconfig.me/ip")).toBe(null);

    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    expect(await fetchProbeIp("https://ifconfig.me/ip")).toBe(null);

    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(textResponse("<html>oops</html>")));
    expect(await fetchProbeIp("https://ifconfig.me/ip")).toBe(null);
  });
});

describe("ipsDiffer", () => {
  it("任一为空不提示；相同不提示；不同才提示", () => {
    expect(ipsDiffer(null, "203.0.113.7")).toBe(false);
    expect(ipsDiffer("203.0.113.7", null)).toBe(false);
    expect(ipsDiffer("203.0.113.7", " 203.0.113.7 ")).toBe(false);
    expect(ipsDiffer("203.0.113.7", "203.0.113.9")).toBe(true);
  });
});

describe("访客文案映射", () => {
  it("设备类型 / 系统 / 浏览器都有人话兜底", () => {
    expect(DEVICE_TYPE_LABELS.desktop).toBe("桌面");
    expect(DEVICE_TYPE_LABELS.mobile).toBe("手机");
    expect(DEVICE_TYPE_LABELS.tablet).toBe("平板");
    expect(DEVICE_TYPE_LABELS.bot).toBe("爬虫");
    expect(DEVICE_TYPE_LABELS.unknown).toBe("未知");
    expect(osLabel("unknown")).toBe("未知");
    expect(osLabel("iOS")).toBe("iOS");
    expect(browserLabel("unknown")).toBe("未知");
  });
});

describe("parseWhoami", () => {
  it("解析合法响应", () => {
    const parsed = parseWhoami(makeWhoami());
    expect(parsed).not.toBeNull();
    expect(parsed?.ip).toBe("203.0.113.7");
    expect(parsed?.device.type).toBe("desktop");
    expect(parsed?.device.os).toBe("Windows");
    expect(parsed?.device.browser).toBe("Chrome");
  });

  it("ip 为 null、枚举未知时归一化", () => {
    const parsed = parseWhoami({
      ok: true,
      ip: null,
      device: { type: "smartfridge", os: "Plan9", browser: "Lynx" },
      probe_url: "",
    });
    expect(parsed?.ip).toBeNull();
    expect(parsed?.device.type).toBe("unknown");
    expect(parsed?.device.os).toBe("unknown");
    expect(parsed?.device.browser).toBe("unknown");
  });

  it("ok 不为 true 或结构非法时返回 null", () => {
    expect(parseWhoami({ ok: false })).toBeNull();
    expect(parseWhoami(null)).toBeNull();
    expect(parseWhoami("nope")).toBeNull();
    expect(parseWhoami([])).toBeNull();
  });
});

describe("fetchWhoami", () => {
  it("成功时返回访客信息", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(makeWhoami()))));
    const info = await fetchWhoami();
    expect(info?.ip).toBe("203.0.113.7");
  });

  it("非 2xx / 网络异常 / 结构异常都静默返回 null", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 500 })));
    expect(await fetchWhoami()).toBeNull();

    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    expect(await fetchWhoami()).toBeNull();

    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("not-json", { status: 200 })));
    expect(await fetchWhoami()).toBeNull();
  });
});
