/**
 * 「状态文案」面板（`settings.status_rules`）：
 * 默认两条、增删排序、前置校验（文案长度 / 数值区间 / 条数上限）、整组 PUT 与后端错误回显。
 */

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, type AdminApi, type SettingsMap, type StatusRule, type StatusRules } from "../src/admin/api";
import { App as AdminApp } from "../src/admin/App";
import { StatusRulesView } from "../src/admin/views/StatusRulesView";
import { makeStatusRules } from "./fixtures";

afterEach(cleanup);

function makeManyRules(count: number): StatusRules {
  return makeStatusRules({
    rules: Array.from({ length: count }, (_unused, index) => ({
      field: "cpu_percent" as const,
      op: ">=" as const,
      value: 70 + index,
      text: `规则 ${index + 1}`,
      tone: "ok" as const,
    })),
  });
}

function makeApi(initial: StatusRules = makeStatusRules()) {
  const state = { value: initial };
  const getSettings = vi.fn(async (): Promise<SettingsMap> => ({
    status_rules: state.value,
  }));
  const putSetting = vi.fn(async (key: string, value: Record<string, unknown>) => {
    expect(key).toBe("status_rules");
    state.value = value as StatusRules;
  });
  const api = { getSettings, putSetting } as unknown as AdminApi;
  return { api, getSettings, putSetting };
}

async function open(rules: StatusRules = makeStatusRules()) {
  const { api, putSetting } = makeApi(rules);
  render(<StatusRulesView api={api} onChanged={async () => undefined} />);
  await screen.findByLabelText("第 1 条文案");
  return { api, putSetting };
}

function valueOf(label: string): string {
  return (screen.getByLabelText(label) as HTMLInputElement).value;
}

function lastPayload(putSetting: ReturnType<typeof vi.fn>): StatusRules {
  const call = putSetting.mock.calls[putSetting.mock.calls.length - 1] as unknown as [
    string,
    StatusRules,
  ];
  return call[1];
}

describe("StatusRulesView", () => {
  it("渲染默认两条规则、启用开关与「首个命中」说明", async () => {
    const { putSetting } = await open();

    expect(valueOf("第 1 条文案")).toBe("奋笔疾书");
    expect(valueOf("第 1 条数值")).toBe("120");
    expect(valueOf("第 1 条条件")).toBe(">=");
    expect(valueOf("第 2 条文案")).toBe("干不动一点");
    expect(valueOf("第 2 条数值")).toBe("10");
    expect(valueOf("第 2 条条件")).toBe("<");
    expect(
      (screen.getByLabelText("启用状态文案规则") as HTMLInputElement).checked,
    ).toBe(true);
    expect(
      screen.getByText(/按顺序匹配，第一个命中的规则替换设备状态文字/),
    ).toBeTruthy();
    expect(putSetting).not.toHaveBeenCalled();
  });

  it("添加规则后保存 3 条，payload 每条恰好五个键", async () => {
    const { putSetting } = await open();

    fireEvent.click(screen.getByRole("button", { name: /添加规则/ }));
    expect(valueOf("第 3 条文案")).toBe("忙起来了");

    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledTimes(1);
    });

    const payload = lastPayload(putSetting);
    expect(Object.keys(payload).sort()).toEqual(["enabled", "rules"]);
    expect(payload.enabled).toBe(true);
    expect(payload.rules).toHaveLength(3);
    expect(payload.rules[2]).toEqual({
      field: "cpu_percent",
      op: ">=",
      value: 80,
      text: "忙起来了",
      tone: "busy",
    });
    for (const rule of payload.rules) {
      expect(Object.keys(rule).sort()).toEqual(["field", "op", "text", "tone", "value"]);
    }
  });

  it("上移 / 下移改变规则顺序，并按新顺序保存", async () => {
    const { putSetting } = await open();

    // 第一条不能上移、最后一条不能下移。
    expect((screen.getByLabelText("上移第 1 条") as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByLabelText("下移第 2 条") as HTMLButtonElement).disabled).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "下移第 1 条" }));
    expect(valueOf("第 1 条文案")).toBe("干不动一点");
    expect(valueOf("第 2 条文案")).toBe("奋笔疾书");

    fireEvent.click(screen.getByRole("button", { name: "上移第 2 条" }));
    expect(valueOf("第 1 条文案")).toBe("奋笔疾书");

    fireEvent.click(screen.getByRole("button", { name: "下移第 1 条" }));
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledTimes(1);
    });
    const payload = lastPayload(putSetting);
    expect(payload.rules.map((rule: StatusRule) => rule.text)).toEqual([
      "干不动一点",
      "奋笔疾书",
    ]);
  });

  it("删除规则后只提交剩余条目", async () => {
    const { putSetting } = await open();

    fireEvent.click(screen.getByRole("button", { name: "删除第 1 条" }));
    expect(screen.queryByLabelText("第 2 条文案")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledTimes(1);
    });
    const payload = lastPayload(putSetting);
    expect(payload.rules).toHaveLength(1);
    expect(payload.rules[0]?.text).toBe("干不动一点");
  });

  it("文案超过 40 字：实时字数变红并拒绝保存", async () => {
    const { putSetting } = await open();

    fireEvent.input(screen.getByLabelText("第 1 条文案"), {
      target: { value: "字".repeat(41) },
    });
    expect(screen.getByText("41 / 40")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    expect(await screen.findByText(/第 1 条规则：文案需要 1–40 个字符/)).toBeTruthy();
    expect(putSetting).not.toHaveBeenCalled();
  });

  it("非法数值（负数）拒绝保存且不发请求", async () => {
    const { putSetting } = await open();

    fireEvent.input(screen.getByLabelText("第 2 条数值"), { target: { value: "-5" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));

    expect(
      await screen.findByText(/第 2 条规则：数值必须在 0–10000000 之间/),
    ).toBeTruthy();
    expect(putSetting).not.toHaveBeenCalled();
  });

  it("数值留空拒绝保存", async () => {
    const { putSetting } = await open();

    fireEvent.input(screen.getByLabelText("第 1 条数值"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));

    expect(await screen.findByText(/第 1 条规则：数值不能为空/)).toBeTruthy();
    expect(putSetting).not.toHaveBeenCalled();
  });

  it("满 10 条时「添加规则」禁用（9 条仍可加到 10 条）", async () => {
    const nine = await open(makeManyRules(9));
    const add = screen.getByRole("button", { name: /添加规则/ }) as HTMLButtonElement;
    expect(add.disabled).toBe(false);
    fireEvent.click(add);
    expect(screen.getByLabelText("第 10 条文案")).toBeTruthy();
    expect((screen.getByRole("button", { name: /添加规则/ }) as HTMLButtonElement).disabled).toBe(
      true,
    );
    expect(nine.putSetting).not.toHaveBeenCalled();

    cleanup();
    await open(makeManyRules(10));
    expect((screen.getByRole("button", { name: /添加规则/ }) as HTMLButtonElement).disabled).toBe(
      true,
    );
  });

  it("保存时整组 PUT status_rules，且包含改过的字段/条件/色调", async () => {
    const { putSetting } = await open();

    fireEvent.change(screen.getByLabelText("第 1 条字段"), {
      target: { value: "battery_percent" },
    });
    fireEvent.change(screen.getByLabelText("第 1 条条件"), {
      target: { value: "<=" },
    });
    fireEvent.change(screen.getByLabelText("第 1 条色调"), {
      target: { value: "busy" },
    });
    fireEvent.input(screen.getByLabelText("第 1 条数值"), { target: { value: "20" } });

    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledTimes(1);
    });

    expect(putSetting.mock.calls[0]?.[0]).toBe("status_rules");
    expect(lastPayload(putSetting).rules[0]).toEqual({
      field: "battery_percent",
      op: "<=",
      value: 20,
      text: "奋笔疾书",
      tone: "busy",
    });
    expect(await screen.findByText("已保存，公开页下一次轮询生效")).toBeTruthy();
  });

  it("关闭开关后保存 enabled=false", async () => {
    const { putSetting } = await open();

    fireEvent.click(screen.getByLabelText("启用状态文案规则"));
    fireEvent.click(screen.getByRole("button", { name: "保存" }));

    await waitFor(() => {
      expect(putSetting).toHaveBeenCalledTimes(1);
    });
    expect(lastPayload(putSetting).enabled).toBe(false);
  });

  it("「恢复默认两条」只填表单、不直接保存", async () => {
    const { putSetting } = await open();

    fireEvent.input(screen.getByLabelText("第 1 条文案"), { target: { value: "改过的" } });
    fireEvent.click(screen.getByLabelText("启用状态文案规则"));
    fireEvent.click(screen.getByRole("button", { name: "恢复默认两条" }));

    expect(valueOf("第 1 条文案")).toBe("奋笔疾书");
    expect(valueOf("第 2 条文案")).toBe("干不动一点");
    expect(
      (screen.getByLabelText("启用状态文案规则") as HTMLInputElement).checked,
    ).toBe(true);
    expect(screen.getByText(/已填入默认两条规则/)).toBeTruthy();
    expect(putSetting).not.toHaveBeenCalled();
  });

  it("后端 422 时用红字显示后端错误信息", async () => {
    const { putSetting } = await open();
    putSetting.mockRejectedValueOnce(
      new ApiError(422, "validation_error", "status_rules.rules[0].text 不能为空"),
    );

    fireEvent.click(screen.getByRole("button", { name: "保存" }));

    const error = await screen.findByText("status_rules.rules[0].text 不能为空");
    expect(error.className).toContain("adm-hint");
    expect(error.className).toContain("adm-error");
    expect(screen.queryByText("已保存，公开页下一次轮询生效")).toBeNull();
  });
});

describe("管理台 tab", () => {
  afterEach(() => {
    sessionStorage.clear();
    cleanup();
    vi.unstubAllGlobals();
  });

  it("「状态文案」排在「键值」之后，点开就是规则面板", async () => {
    sessionStorage.setItem("presence:admin:token", "adm-token");
    const json = (body: unknown) =>
      new Response(JSON.stringify(body), { status: 200 });
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/admin/session")) {
          return json({
            ok: true,
            stage: 3,
            server_time: 1,
            device_count: 0,
            privacy_mode: false,
            capabilities: [],
          });
        }
        if (url.endsWith("/admin/settings")) {
          return json({ settings: { status_rules: makeStatusRules() } });
        }
        if (url.endsWith("/admin/presence")) {
          return json({
            manual: null,
            auto_status: "unknown",
            auto_computed_at: 0,
            privacy_mode: false,
          });
        }
        if (url.endsWith("/admin/devices")) return json({ devices: [] });
        if (url.endsWith("/public/version")) {
          return json({
            name: "presence",
            version: "0.2.0",
            api: "v1",
            commit: null,
            built_at: null,
          });
        }
        return new Response("{}", { status: 404 });
      }),
    );

    render(<AdminApp />);
    const tab = await screen.findByRole("button", { name: "状态文案" });
    const labels = screen
      .getAllByRole("button")
      .map((button: Element) => button.textContent?.trim() ?? "");
    expect(labels.indexOf("状态文案")).toBe(labels.indexOf("键值") + 1);

    fireEvent.click(tab);
    expect(await screen.findByLabelText("第 1 条文案")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "状态文案" })).toBeTruthy();
  });
});
