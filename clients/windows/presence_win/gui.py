"""键盘接入配置窗口（tkinter，标准库）。

导入本模块**不会创建任何窗口**；只有调用 :func:`main` 才会建窗。
隐私说明：界面只配置「数据来源 / 数据文件 / 活跃阈值 / 统计窗口」，
读取的是 KeyStats 记录下来的**当日累计敲击总次数**，
不采集字符、按键名或按键序列，也不做任何键盘钩子。
"""

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path
from typing import Any

from .keyboard_settings import (
    SOURCE_LABELS,
    SOURCES,
    KeyboardSettingsDraft,
    KeyboardSettingsError,
    default_source_path,
    load_draft,
    save_draft,
)

WINDOW_TITLE = "presence · 键盘接入配置"
INTRO_TEXT = "只读取 KeyStats 记录的当日累计敲击总次数；不采集字符、按键名或按键序列。"


def default_config_path() -> Path:
    """默认配置路径：与 ``cli.default_config_path`` 一致（独立运行时兜底）。"""
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "presence" / "config.yaml"
    return Path.home() / ".presence" / "config.yaml"


def _parse_int(text: str, label: str) -> int:
    """把输入框文本转成整数；失败时抛中文错误。"""
    try:
        return int(text.strip())
    except (TypeError, ValueError):
        raise KeyboardSettingsError(f"{label} 必须是整数（当前：{text!r}）") from None


def _run_window(path: Path) -> int:
    """创建并运行窗口；返回进程退出码。"""
    import tkinter
    from tkinter import filedialog, ttk

    root = tkinter.Tk()
    root.title(WINDOW_TITLE)
    root.resizable(False, False)

    try:
        draft = load_draft(path)
        load_error: str | None = None
    except KeyboardSettingsError as error:
        # 读不出来时仍开窗（用默认值），但先提示；保存时 save_draft 会再次拒绝坏文件。
        draft = KeyboardSettingsDraft(source_path=default_source_path())
        load_error = f"读取配置失败：{error}"

    enabled_var = tkinter.BooleanVar(value=draft.enabled)
    path_var = tkinter.StringVar(value=draft.source_path)
    threshold_var = tkinter.StringVar(value=str(draft.active_threshold_per_minute))
    window_var = tkinter.StringVar(value=str(draft.active_window_seconds))
    status_var = tkinter.StringVar(value=load_error or f"配置文件：{path}")

    source_codes = tuple(SOURCES)
    source_labels = [SOURCE_LABELS[code] for code in source_codes]

    frame = ttk.Frame(root, padding=12)
    frame.grid(row=0, column=0, sticky="nsew")
    frame.columnconfigure(1, weight=1)

    ttk.Label(frame, text=INTRO_TEXT, wraplength=440, justify="left").grid(
        row=0, column=0, columnspan=3, sticky="w", pady=(0, 8)
    )
    ttk.Checkbutton(frame, text="启用键盘接入", variable=enabled_var).grid(
        row=1, column=0, columnspan=3, sticky="w", pady=(0, 8)
    )

    ttk.Label(frame, text="数据来源").grid(row=2, column=0, sticky="w", pady=4)
    source_box = ttk.Combobox(
        frame, values=source_labels, state="readonly", width=32
    )
    source_box.grid(row=2, column=1, columnspan=2, sticky="ew", pady=4)
    if draft.source in source_codes:
        source_box.current(source_codes.index(draft.source))
    else:
        source_box.current(-1)

    ttk.Label(frame, text="KeyStats 数据文件").grid(row=3, column=0, sticky="w", pady=4)
    path_entry = ttk.Entry(frame, textvariable=path_var, width=46)
    path_entry.grid(row=3, column=1, sticky="ew", pady=4)

    def on_browse() -> None:
        selected = filedialog.askopenfilename(
            parent=root,
            title="选择 KeyStats 数据文件",
            filetypes=[
                ("KeyStats 数据库", "*.db"),
                ("JSON 文件", "*.json"),
                ("所有文件", "*.*"),
            ],
        )
        if selected:
            path_var.set(selected)

    ttk.Button(frame, text="浏览…", command=on_browse).grid(
        row=3, column=2, sticky="e", padx=(6, 0), pady=4
    )

    ttk.Label(frame, text="活跃阈值（次/分钟）").grid(row=4, column=0, sticky="w", pady=4)
    ttk.Entry(frame, textvariable=threshold_var, width=12).grid(
        row=4, column=1, sticky="w", pady=4
    )
    ttk.Label(frame, text="统计窗口（秒）").grid(row=5, column=0, sticky="w", pady=4)
    ttk.Entry(frame, textvariable=window_var, width=12).grid(
        row=5, column=1, sticky="w", pady=4
    )

    def on_save() -> None:
        try:
            index = source_box.current()
            if not 0 <= index < len(source_codes):
                raise KeyboardSettingsError("keyboard.source 非法：请先选择数据来源")
            candidate = KeyboardSettingsDraft(
                enabled=bool(enabled_var.get()),
                source=source_codes[index],
                source_path=path_var.get().strip(),
                active_threshold_per_minute=_parse_int(
                    threshold_var.get(), "活跃阈值（次/分钟）"
                ),
                active_window_seconds=_parse_int(window_var.get(), "统计窗口（秒）"),
            )
            changes = save_draft(path, candidate)
        except KeyboardSettingsError as error:
            status_var.set(f"保存失败：{error}")
            return
        if changes:
            status_var.set(f"已保存：{', '.join(changes)}（YAML 已重写，仅保留文件头注释）")
        else:
            status_var.set("无改动")

    def on_close() -> None:
        root.destroy()

    buttons = ttk.Frame(frame)
    buttons.grid(row=6, column=0, columnspan=3, sticky="e", pady=(10, 4))
    ttk.Button(buttons, text="保存", command=on_save).grid(row=0, column=0, padx=(0, 6))
    ttk.Button(buttons, text="关闭", command=on_close).grid(row=0, column=1)
    ttk.Label(frame, textvariable=status_var, wraplength=440, justify="left").grid(
        row=7, column=0, columnspan=3, sticky="w"
    )
    root.protocol("WM_DELETE_WINDOW", on_close)

    try:
        root.mainloop()
    finally:
        with contextlib.suppress(tkinter.TclError):
            root.destroy()
    return 0


def main(config_path: str | Path | None = None, *, app: Any = None) -> int:
    """打开键盘接入配置窗口。

    返回 ``0`` 表示成功关闭，``2`` 表示环境不支持（如无 tkinter / 无桌面会话）。
    ``app`` 可注入窗口工厂（签名 ``app(config_path) -> int``），便于无头环境替换。
    """
    if app is not None:
        return int(app(config_path))
    path = Path(config_path) if config_path else default_config_path()
    try:
        import tkinter
    except ImportError:
        print(
            "当前环境缺少 tkinter，无法打开图形界面；请安装带 Tk 的 Python 后重试。",
            file=sys.stderr,
        )
        return 2
    try:
        return _run_window(path)
    except tkinter.TclError as error:
        print(
            f"无法打开图形界面（{error}）；请在 Windows 桌面会话中重试。",
            file=sys.stderr,
        )
        return 2


__all__ = ["default_config_path", "main"]
