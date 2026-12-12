import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../src/App";
import { Footer } from "../src/components/Footer";
import { makePresence, makeUi, makeWhoami } from "./fixtures";

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json", ETag: 'W/"ui-test"' },
  });
}

interface FetchRoute {
  presence: unknown;
  /** 缺省表示 whoami 失败（500）。 */
  whoami?: unknown;
  /** 缺省表示外部探测失败（500）。 */
  probeText?: string;
}

function stubFetch(route: FetchRoute) {
  const mock = vi.fn(async (input: RequestInfo | URL) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    if (url.includes("/api/v1/public/whoami")) {
      if (route.whoami === undefined) return new Response("{}", { status: 500 });
      return jsonResponse(route.whoami);
    }
    if (url.startsWith("http")) {
      if (route.probeText === undefined) return new Response("", { status: 500 });
      return new Response(route.probeText, { status: 200 });
    }
    return jsonResponse(route.presence);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

function calledUrls(mock: ReturnType<typeof stubFetch>): string[] {
  return mock.mock.calls.map((call) => String(call[0]));
}

function resetRoot(): void {
  document.documentElement.removeAttribute("style");
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.className = "";
}

beforeEach(() => {
  localStorage.clear();
  resetRoot();
  document.querySelectorAll("[data-presence-custom]").forEach((node) => node.remove());
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("毛玻璃与背景图", () => {
  it("ui.glass 开关落到 CSS 变量与根类名", async () => {
    stubFetch({ presence: makePresence({ ui: makeUi({ glass: true }) }) });
    render(<App />);
    await screen.findByText("Windows 主机");

    const root = document.documentElement;
    await waitFor(() => {
      expect(root.style.getPropertyValue("--glass-blur")).toBe("14px");
    });
    expect(root.style.getPropertyValue("--card-alpha")).toBe("0.58");
    expect(root.classList.contains("glass")).toBe(true);

    cleanup();
    resetRoot();
    stubFetch({ presence: makePresence({ ui: makeUi({ glass: false }) }) });
    render(<App />);
    await screen.findByText("Windows 主机");

    await waitFor(() => {
      expect(root.style.getPropertyValue("--glass-blur")).toBe("0px");
    });
    expect(root.style.getPropertyValue("--card-alpha")).toBe("1");
    expect(root.classList.contains("glass")).toBe(false);
  });

  it("ui.background_image 生效，为空时回退主题背景", async () => {
    stubFetch({
      presence: makePresence({
        ui: makeUi({ background_image: "https://example.com/bg.jpg" }),
      }),
    });
    render(<App />);
    await screen.findByText("Windows 主机");

    await waitFor(() => {
      expect(document.documentElement.style.getPropertyValue("--bg-image")).toBe(
        'url("https://example.com/bg.jpg")',
      );
    });
    expect(document.documentElement.classList.contains("has-bg-image")).toBe(true);

    cleanup();
    resetRoot();
    stubFetch({ presence: makePresence({ ui: makeUi() }) });
    render(<App />);
    await screen.findByText("Windows 主机");

    // 空串 → 回退到服务端主题（fixtures 里是 gradient）。
    await waitFor(() => {
      expect(document.documentElement.style.getPropertyValue("--bg-image")).toContain(
        "linear-gradient",
      );
    });
    expect(document.documentElement.classList.contains("has-bg-image")).toBe(false);
  });

  it("丢弃非法的背景图与非法外链（不注入 javascript:）", async () => {
    stubFetch({
      presence: makePresence({
        ui: makeUi({
          background_image: "javascript:alert(1)",
          pskreport: {
            enabled: true,
            title: "PSK",
            note: "",
            link: "javascript:alert(1)",
          },
        }),
      }),
    });
    render(<App />);
    await screen.findByText("Windows 主机");

    await waitFor(() => {
      expect(document.documentElement.style.getPropertyValue("--bg-image")).toContain(
        "linear-gradient",
      );
    });
    expect(document.documentElement.style.getPropertyValue("--bg-image")).not.toContain(
      "javascript",
    );
    expect(document.querySelector(".psk-open")).toBeNull();
  });
});

describe("自定义 CSS / JS 注入", () => {
  it("注入节点在 <head> 末尾：样式表顺序上位于主题之后", async () => {
    stubFetch({
      presence: makePresence({
        ui: makeUi({ custom_css: ":root{--accent:#123456}" }),
      }),
    });
    render(<App />);
    await screen.findByText("Windows 主机");

    await waitFor(() => {
      expect(document.querySelectorAll('[data-presence-custom="css"]')).toHaveLength(1);
    });
    const node = document.querySelector('[data-presence-custom="css"]');
    // 追加到 head 最后 → 普通作者样式在主题变量之后生效（详见 UI.md §5.7）
    expect(document.head.lastElementChild).toBe(node);
    // 主题变量已经写在 <html> 内联样式上（custom_css 要覆盖需 !important）
    expect(document.documentElement.style.getPropertyValue("--accent")).not.toBe("");
  });

  it("切换访客预设（data-theme 变化）不会删除注入的节点", async () => {
    stubFetch({
      presence: makePresence({
        ui: makeUi({ custom_css: ".footer-main{color:red}", custom_js: "void 0;" }),
      }),
    });
    render(<App />);
    await screen.findByText("Windows 主机");

    await waitFor(() => {
      expect(document.querySelectorAll('[data-presence-custom="css"]')).toHaveLength(1);
    });
    const cssNode = document.querySelector('[data-presence-custom="css"]');
    const jsNode = document.querySelector('[data-presence-custom="js"]');

    fireEvent.click(screen.getByRole("button", { name: /主题设置/ }));
    fireEvent.click(screen.getByRole("button", { name: /深夜/ }));

    await waitFor(() => {
      expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    });
    // 注入逻辑按内容去重，切主题不会重建/删除节点
    expect(document.querySelector('[data-presence-custom="css"]')).toBe(cssNode);
    expect(document.querySelector('[data-presence-custom="js"]')).toBe(jsNode);
    expect(document.querySelectorAll('[data-presence-custom="css"]')).toHaveLength(1);
  });

  it("同一份内容只注入一次", async () => {
    stubFetch({
      presence: makePresence({
        ui: makeUi({
          custom_css: ".footer-main{color:red}",
          custom_js: "void 0;",
        }),
      }),
    });
    render(<App />);
    await screen.findByText("Windows 主机");

    await waitFor(() => {
      expect(document.querySelectorAll('[data-presence-custom="css"]')).toHaveLength(1);
      expect(document.querySelectorAll('[data-presence-custom="js"]')).toHaveLength(1);
    });
    const styles = document.querySelectorAll('[data-presence-custom="css"]');
    const scripts = document.querySelectorAll('[data-presence-custom="js"]');
    expect(styles[0]?.textContent).toBe(".footer-main{color:red}");
    expect(scripts[0]?.textContent).toBe("void 0;");
  });

  it("内容变化后重新加载：只保留替换后的那一份", async () => {
    stubFetch({
      presence: makePresence({ ui: makeUi({ custom_css: ".a{color:red}" }) }),
    });
    render(<App />);
    await screen.findByText("Windows 主机");
    await waitFor(() => {
      expect(document.querySelectorAll('[data-presence-custom="css"]')).toHaveLength(1);
    });

    cleanup();
    stubFetch({
      presence: makePresence({ ui: makeUi({ custom_css: ".b{color:blue}" }) }),
    });
    render(<App />);
    await screen.findByText("Windows 主机");
    await waitFor(() => {
      const nodes = document.querySelectorAll('[data-presence-custom="css"]');
      expect(nodes).toHaveLength(1);
      expect(nodes[0]?.textContent).toBe(".b{color:blue}");
    });
  });

  it("注意：注入节点不受隐私模式影响（样式属于展示配置）", async () => {
    stubFetch({
      presence: {
        privacy_mode: true,
        presence: {
          label: "隐私模式：暂不展示详细状态",
          level: "private",
          contact_hint: null,
          tone: "none",
          manual: null,
          computed_at: 1_700_000_000,
        },
        devices: [],
        timeline: null,
        ui: makeUi({ custom_css: ".card{outline:1px solid red}" }),
        updated_at: 1_700_000_000,
      },
    });
    render(<App />);
    await screen.findByText("隐私模式：暂不展示详细状态");
    await waitFor(() => {
      expect(document.querySelectorAll('[data-presence-custom="css"]')).toHaveLength(1);
    });
  });
});

describe("页脚精简", () => {
  it("默认单行「© 年份 昵称」，隐私说明默认收起", () => {
    render(<Footer nickname="森林" />);
    const year = String(new Date().getFullYear());
    expect(document.querySelector(".footer-main")?.textContent).toBe(`© ${year} 森林`);

    // 默认不渲染隐私面板。
    expect(document.querySelector(".footer-privacy-panel")).toBeNull();
    const button = screen.getByRole("button", { name: "隐私" });
    expect(button.getAttribute("aria-expanded")).toBe("false");

    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByText(/数据由设备主动上报/)).toBeTruthy();
    expect(screen.getByText(/不采集输入内容、位置或 Wi-Fi 名称/)).toBeTruthy();
  });

  it("footer_text 非空时替换默认文案，仍保留隐私入口", () => {
    render(<Footer footerText="沪ICP备00000000号" nickname="森林" />);
    expect(document.querySelector(".footer-main")?.textContent).toBe("沪ICP备00000000号");
    expect(screen.getByRole("button", { name: "隐私" })).toBeTruthy();
  });

  it("App 把 ui.footer_text 交给页脚", async () => {
    stubFetch({
      presence: makePresence({ ui: makeUi({ footer_text: "© 2026 森林小站" }) }),
    });
    render(<App />);
    await screen.findByText("Windows 主机");
    expect(document.querySelector(".footer-main")?.textContent).toBe("© 2026 森林小站");
    expect(screen.getByRole("button", { name: "隐私" })).toBeTruthy();
  });
});

describe("PSK Reporter 展示位", () => {
  it("关闭时不渲染", async () => {
    stubFetch({ presence: makePresence({ ui: makeUi() }) });
    render(<App />);
    await screen.findByText("Windows 主机");
    expect(document.querySelector(".pskreport")).toBeNull();
  });

  it("开启时渲染标题、说明、外链与「数据待接入」占位", async () => {
    stubFetch({
      presence: makePresence({
        ui: makeUi({
          pskreport: {
            enabled: true,
            title: "我的 PSK",
            note: "最近一小时",
            link: "https://pskreport.example.com",
          },
        }),
      }),
    });
    render(<App />);
    await screen.findByText("Windows 主机");

    expect(document.querySelector(".psk-title")?.textContent).toBe("我的 PSK");
    expect(screen.getByText("最近一小时")).toBeTruthy();
    expect(screen.getByText("PSK Reporter 数据待接入")).toBeTruthy();

    const link = document.querySelector(".psk-open");
    expect(link).not.toBeNull();
    expect(link?.getAttribute("href")).toBe("https://pskreport.example.com");
    expect(link?.getAttribute("target")).toBe("_blank");
    expect(link?.getAttribute("rel")).toBe("noopener noreferrer");
  });

  it("title 为空时回退到默认标题", async () => {
    stubFetch({
      presence: makePresence({
        ui: makeUi({
          pskreport: { enabled: true, title: "", note: "", link: "" },
        }),
      }),
    });
    render(<App />);
    await screen.findByText("Windows 主机");
    expect(document.querySelector(".psk-title")?.textContent).toBe("PSK Reporter");
  });
});

describe("访客信息卡", () => {
  it("关闭时不发 whoami 请求", async () => {
    const mock = stubFetch({ presence: makePresence({ ui: makeUi() }) });
    render(<App />);
    await screen.findByText("Windows 主机");

    expect(calledUrls(mock).some((url) => url.includes("/whoami"))).toBe(false);
    expect(document.querySelector(".visitor-card")).toBeNull();
  });

  it("开启时展示 IP/设备/系统/浏览器，并提示探测 IP 不一致", async () => {
    const mock = stubFetch({
      presence: makePresence({
        ui: makeUi({
          visitor_card: { enabled: true, probe_url: "https://api.ip.sb/ip" },
        }),
      }),
      whoami: makeWhoami(),
      probeText: '{"ip": "203.0.113.99"}',
    });
    render(<App />);
    await screen.findByText("Windows 主机");

    expect(await screen.findByText("203.0.113.7")).toBeTruthy();
    expect(screen.getByText("桌面")).toBeTruthy();
    const cardText = document.querySelector(".visitor-card")?.textContent ?? "";
    expect(cardText).toContain("Windows");
    expect(cardText).toContain("Chrome");

    expect(await screen.findByText("203.0.113.99")).toBeTruthy();
    expect(screen.getByText("两者不一致（可能经代理）")).toBeTruthy();
    expect(calledUrls(mock).some((url) => url.includes("/whoami"))).toBe(true);
    expect(calledUrls(mock).some((url) => url.startsWith("https://api.ip.sb/ip"))).toBe(true);
  });

  it("IP 一致时不显示不一致提示", async () => {
    stubFetch({
      presence: makePresence({
        ui: makeUi({ visitor_card: { enabled: true, probe_url: "https://ifconfig.me/ip" } }),
      }),
      whoami: makeWhoami(),
      probeText: "203.0.113.7\n",
    });
    render(<App />);
    await screen.findByText("203.0.113.7");
    expect(await screen.findByText("外部探测")).toBeTruthy();
    expect(screen.queryByText(/不一致/)).toBeNull();
  });

  it("whoami 失败时静默降级：不渲染卡片、不影响主体", async () => {
    const mock = stubFetch({
      presence: makePresence({
        ui: makeUi({ visitor_card: { enabled: true, probe_url: "" } }),
      }),
    });
    render(<App />);
    await screen.findByText("Windows 主机");

    await waitFor(() => {
      expect(calledUrls(mock).some((url) => url.includes("/whoami"))).toBe(true);
    });
    expect(document.querySelector(".visitor-card")).toBeNull();
    expect(document.querySelectorAll(".device")).toHaveLength(3);
    expect(screen.queryByText(/无法获取/)).toBeNull();
  });

  it("外部探测失败只显示服务器 IP，不给错误横幅", async () => {
    stubFetch({
      presence: makePresence({
        ui: makeUi({ visitor_card: { enabled: true, probe_url: "https://ipv4.icanhazip.com" } }),
      }),
      whoami: makeWhoami(),
      // probeText 缺省 → 探测服务返回 500
    });
    render(<App />);
    await screen.findByText("203.0.113.7");

    await waitFor(() => {
      expect(document.querySelector(".visitor-note")).toBeNull();
    });
    expect(screen.queryByText("外部探测")).toBeNull();
    expect(screen.queryByText(/不一致/)).toBeNull();
  });
});

describe("移动端结构（只断言 DOM，不做真实布局）", () => {
  it("单列网格 / 页脚 / Hero 的结构类都在", async () => {
    stubFetch({ presence: makePresence({ ui: makeUi() }) });
    render(<App />);
    await screen.findByText("Windows 主机");

    const container = document.querySelector(".container");
    expect(container).not.toBeNull();
    expect(container?.querySelector(".grid")).not.toBeNull();
    // 移动端媒体查询里用到这些类名：
    expect(container?.querySelector(".presence-line")).not.toBeNull();
    const footer = container?.querySelector(".site-footer");
    expect(footer?.querySelector(".footer-line")).not.toBeNull();
    expect(footer?.querySelector(".footer-main")).not.toBeNull();
    expect(footer?.querySelector(".footer-privacy")).not.toBeNull();
    // 页脚只保留一行主文案，不堆叠旧的长段落。
    expect(document.querySelectorAll(".site-footer .footer-main")).toHaveLength(1);
    expect(document.querySelector(".site-footer .footer-privacy-panel")).toBeNull();
  });
});
