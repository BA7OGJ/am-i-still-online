/** 键值管理页：分组展示、改隐私、只有自定义字段可删除。 */

import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AdminApi, FieldDefinition } from "../src/admin/api";
import { FieldsView } from "../src/admin/views/FieldsView";

afterEach(cleanup);

function makeField(overrides: Partial<FieldDefinition> = {}): FieldDefinition {
  return {
    key: "cpu_percent",
    label: "CPU",
    value_type: "percentage",
    unit: "%",
    icon: "cpu",
    privacy: "public",
    enum_values: null,
    ttl_seconds: 120,
    min_interval_seconds: 15,
    builtin: true,
    ...overrides,
  };
}

function makeApi(fields: FieldDefinition[]) {
  const patchField = vi.fn(async (key: string, payload: Record<string, unknown>) => {
    const found = fields.find((item) => item.key === key);
    return { ...(found ?? makeField()), ...payload } as FieldDefinition;
  });
  const deleteField = vi.fn(async () => ({ removed_values: 2 }));
  const api = {
    listFields: vi.fn(async () => fields),
    patchField,
    deleteField,
  } as unknown as AdminApi;
  return { api, patchField, deleteField };
}

describe("FieldsView", () => {
  it("按启用/停用分组展示，并标出内置字段", async () => {
    const { api } = makeApi([
      makeField(),
      makeField({ key: "disk_percent", label: "磁盘", privacy: "hidden" }),
    ]);
    render(<FieldsView api={api} onChanged={async () => undefined} />);

    expect(await screen.findByText("正在接收（1）")).toBeTruthy();
    expect(screen.getByText("已停用（1）")).toBeTruthy();
    expect(screen.getByText("cpu_percent")).toBeTruthy();
    expect(screen.getByText("disk_percent")).toBeTruthy();
    // 两个都是内置字段：不出现删除按钮（说明文字里也有"删除"二字，必须按角色查）。
    expect(screen.queryByRole("button", { name: "删除" })).toBeNull();
    expect(screen.getAllByText("内置")).toHaveLength(2);
  });

  it("切换隐私下拉框会调用 patchField", async () => {
    const { api, patchField } = makeApi([makeField()]);
    render(<FieldsView api={api} onChanged={async () => undefined} />);

    const select = await screen.findByRole("combobox");
    (select as HTMLSelectElement).value = "hidden";
    select.dispatchEvent(new Event("change"));

    await waitFor(() => {
      expect(patchField).toHaveBeenCalledWith("cpu_percent", { privacy: "hidden" });
    });
  });

  it("自定义字段可以删除并提示清掉了多少历史值", async () => {
    const { api, deleteField } = makeApi([
      makeField({ key: "room_temp", label: "室温", builtin: false, privacy: "private" }),
    ]);
    render(<FieldsView api={api} onChanged={async () => undefined} />);

    const button = await screen.findByRole("button", { name: "删除" });
    button.dispatchEvent(new MouseEvent("click", { bubbles: true }));

    await waitFor(() => {
      expect(deleteField).toHaveBeenCalledWith("room_temp");
    });
    expect(await screen.findByText(/已删除 room_temp/)).toBeTruthy();
  });

  it("枚举类型把可选值一起显示出来", async () => {
    const { api } = makeApi([
      makeField({
        key: "power_mode",
        label: "电源模式",
        value_type: "enum",
        unit: null,
        enum_values: ["performance", "balanced", "power-saver"],
      }),
    ]);
    render(<FieldsView api={api} onChanged={async () => undefined} />);
    expect(
      await screen.findByText("枚举（performance / balanced / power-saver）"),
    ).toBeTruthy();
  });
});
