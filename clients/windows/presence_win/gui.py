"""客户端配置窗口（tkinter，标准库）：服务器地址 / Token / 键盘接入 / 连接状态。

导入本模块**不会创建任何窗口**；只有调用 :func:`main` 才会建窗。

隐私与安全：
- Token 只写系统凭据库，**不写 config.yaml**，界面上也只显示「已保存（长度 N）」；
- 键盘部分只读 KeyStats 的**当日累计敲击总次数**，不采集字符、按键名或按键序列；
- 连接状态来自真实请求（``server-time``），失败就显示失败原因，不伪造「已连接」。
"""

from __future__ import annotations

import contextlib
import os
import sys
import threading
from pathlib import Path
from typing import Any

from . import desktop
from .client_settings import (
    DEFAULT_BASE_URL,
    ClientDraft,
    ClientSettingsError,
    ConnectionReport,
    check_connection,
    forget_token,
    load_client_draft,
    save_client_draft,
    stored_token_state,
)
from .keyboard_settings import (
    SOURCE_LABELS,
    SOURCES,
    KeyboardSettingsDraft,
    KeyboardSettingsError,
)

WINDOW_TITLE = "presence · 客户端配置"
INTRO_TEXT = (
    "键盘部分只读 KeyStats 的当日累计敲击总次数，不采集字符、按键名或按键序列；"
    "Token 只存系统凭据库，不写配置文件。"
)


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

    # ---- 读配置（读不出来也开窗，用默认值，并提示原因）----
    load_error: str | None = None
    try:
        draft = load_client_draft(path)
    except ClientSettingsError as error:
        draft = ClientDraft(base_url=DEFAULT_BASE_URL, keyboard=KeyboardSettingsDraft())
        load_error = f"读取配置失败：{error}"

    root = tkinter.Tk()
    root.title(WINDOW_TITLE)
    root.resizable(False, False)

    base_var = tkinter.StringVar(value=draft.base_url or DEFAULT_BASE_URL)
    device_var = tkinter.StringVar(value=draft.device_id)
    token_var = tkinter.StringVar(value="")
    cred_var = tkinter.StringVar(value="")
    enabled_var = tkinter.BooleanVar(value=draft.keyboard_draft().enabled)
    path_var = tkinter.StringVar(value=draft.keyboard_draft().source_path)
    threshold_var = tkinter.StringVar(
        value=str(draft.keyboard_draft().active_threshold_per_minute)
    )
    window_var = tkinter.StringVar(value=str(draft.keyboard_draft().active_window_seconds))
    sample_var = tkinter.StringVar(value=str(draft.keyboard_draft().sample_seconds))
    conn_var = tkinter.StringVar(value="连接状态：未检测")
    status_var = tkinter.StringVar(value=load_error or f"配置文件：{path}")

    # 凭据状态：只报长度，不显示 Token 原文
    stored_token, cred_text = stored_token_state(draft.device_id)
    cred_var.set(cred_text)

    frame = ttk.Frame(root, padding=12)
    frame.grid(row=0, column=0, sticky="nsew")
    frame.columnconfigure(0, weight=1)

    ttk.Label(frame, text=INTRO_TEXT, wraplength=560, justify="left").grid(
        row=0, column=0, sticky="w", pady=(0, 10)
    )

    # ---------------------------------------------------------------- 服务器
    server_box = ttk.LabelFrame(frame, text="服务器与设备", padding=10)
    server_box.grid(row=1, column=0, sticky="ew")
    server_box.columnconfigure(1, weight=1)

    ttk.Label(server_box, text="服务器地址").grid(row=0, column=0, sticky="w", pady=4)
    ttk.Entry(server_box, textvariable=base_var, width=52).grid(
        row=0, column=1, columnspan=2, sticky="ew", pady=4
    )

    ttk.Label(server_box, text="设备 ID").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Entry(server_box, textvariable=device_var, width=28).grid(
        row=1, column=1, sticky="w", pady=4
    )
    ttk.Button(
        server_box,
        text="查凭据",
        command=lambda: cred_var.set(stored_token_state(device_var.get().strip())[1]),
    ).grid(row=1, column=2, sticky="e", padx=(6, 0), pady=4)

    ttk.Label(server_box, text="Token").grid(row=2, column=0, sticky="w", pady=4)
    token_entry = ttk.Entry(server_box, textvariable=token_var, width=40, show="*")
    token_entry.grid(row=2, column=1, sticky="ew", pady=4)

    show_var = tkinter.BooleanVar(value=False)

    def toggle_token() -> None:
        token_entry.configure(show="" if show_var.get() else "*")

    ttk.Checkbutton(server_box, text="显示", variable=show_var, command=toggle_token).grid(
        row=2, column=2, sticky="e", padx=(6, 0), pady=4
    )

    def on_forget() -> None:
        device_id = device_var.get().strip()
        try:
            removed = forget_token(device_id) if device_id else False
        except ClientSettingsError as error:
            status_var.set(f"删除 Token 失败：{error}")
            return
        cred_var.set("已删除本机保存的 Token" if removed else "本机没有保存的 Token")

    credential_row = ttk.Frame(server_box)
    credential_row.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(2, 0))
    ttk.Label(credential_row, textvariable=cred_var, wraplength=380, justify="left").grid(
        row=0, column=0, sticky="w"
    )
    ttk.Button(credential_row, text="移除", command=on_forget).grid(row=0, column=1, sticky="e")

    # ---------------------------------------------------------------- 连接状态
    conn_row = ttk.Frame(server_box)
    conn_row.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(8, 0))
    check_button = ttk.Button(conn_row, text="测试连接")
    check_button.grid(row=0, column=0, sticky="w")
    ttk.Label(conn_row, textvariable=conn_var, wraplength=420, justify="left").grid(
        row=0, column=1, sticky="w", padx=(10, 0)
    )

    def apply_report(report: ConnectionReport) -> None:
        mark = "✅" if report.ok else "❌"
        conn_var.set(f"{mark} {report.detail}")
        check_button.configure(state="normal")

    def on_check() -> None:
        """在后台线程里探测，结果回到主线程更新界面（避免窗口卡住）。"""
        check_button.configure(state="disabled")
        conn_var.set("连接状态：检测中…")
        base_url = base_var.get().strip()
        device_id = device_var.get().strip()
        token = token_var.get().strip() or (stored_token or "")

        def worker() -> None:
            try:
                report = check_connection(base_url, device_id, token)
            except Exception as error:  # 兜底：任何异常都要在界面上说清楚
                report = ConnectionReport(ok=False, detail=f"检测失败：{error}")
            with contextlib.suppress(tkinter.TclError):
                root.after(0, lambda: apply_report(report))

        threading.Thread(target=worker, daemon=True).start()

    check_button.configure(command=on_check)

    # ---------------------------------------------------------------- 键盘
    keyboard_box = ttk.LabelFrame(frame, text="键盘接入", padding=10)
    keyboard_box.grid(row=2, column=0, sticky="ew", pady=(10, 0))
    keyboard_box.columnconfigure(1, weight=1)

    ttk.Checkbutton(keyboard_box, text="启用键盘接入", variable=enabled_var).grid(
        row=0, column=0, columnspan=3, sticky="w", pady=(0, 6)
    )

    source_codes = tuple(SOURCES)
    source_labels = [SOURCE_LABELS[code] for code in source_codes]
    ttk.Label(keyboard_box, text="数据来源").grid(row=1, column=0, sticky="w", pady=4)
    source_box = ttk.Combobox(keyboard_box, values=source_labels, state="readonly", width=32)
    source_box.grid(row=1, column=1, columnspan=2, sticky="ew", pady=4)
    current_source = draft.keyboard_draft().source
    source_box.current(source_codes.index(current_source) if current_source in source_codes else -1)

    ttk.Label(keyboard_box, text="KeyStats 数据文件").grid(row=2, column=0, sticky="w", pady=4)
    ttk.Entry(keyboard_box, textvariable=path_var, width=46).grid(
        row=2, column=1, sticky="ew", pady=4
    )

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

    ttk.Button(keyboard_box, text="浏览…", command=on_browse).grid(
        row=2, column=2, sticky="e", padx=(6, 0), pady=4
    )

    ttk.Label(keyboard_box, text="活跃阈值（次/分钟）").grid(row=3, column=0, sticky="w", pady=4)
    ttk.Entry(keyboard_box, textvariable=threshold_var, width=12).grid(
        row=3, column=1, sticky="w", pady=4
    )
    ttk.Label(keyboard_box, text="统计窗口（秒）").grid(row=4, column=0, sticky="w", pady=4)
    ttk.Entry(keyboard_box, textvariable=window_var, width=12).grid(
        row=4, column=1, sticky="w", pady=4
    )
    ttk.Label(keyboard_box, text="平均速度采样周期（秒）").grid(
        row=5, column=0, sticky="w", pady=4
    )
    ttk.Entry(keyboard_box, textvariable=sample_var, width=12).grid(
        row=5, column=1, sticky="w", pady=4
    )
    ttk.Label(keyboard_box, text="30–600：每满这个周期结算一次平均敲击速度").grid(
        row=6, column=0, columnspan=3, sticky="w"
    )

    # ---------------------------------------------------------------- 按钮
    def on_save() -> None:
        try:
            index = source_box.current()
            if not 0 <= index < len(source_codes):
                raise KeyboardSettingsError("keyboard.source 非法：请先选择数据来源")
            candidate = ClientDraft(
                base_url=base_var.get().strip(),
                device_id=device_var.get().strip(),
                keyboard=KeyboardSettingsDraft(
                    enabled=bool(enabled_var.get()),
                    source=source_codes[index],
                    source_path=path_var.get().strip(),
                    active_threshold_per_minute=_parse_int(
                        threshold_var.get(), "活跃阈值（次/分钟）"
                    ),
                    active_window_seconds=_parse_int(window_var.get(), "统计窗口（秒）"),
                    sample_seconds=_parse_int(sample_var.get(), "平均速度采样周期（秒）"),
                ),
                token=token_var.get().strip(),
            )
            changes = save_client_draft(path, candidate)
        except (ClientSettingsError, KeyboardSettingsError) as error:
            status_var.set(f"保存失败：{error}")
            return
        if token_var.get().strip():
            token_var.set("")
            show_var.set(False)
            toggle_token()
        cred_var.set(stored_token_state(candidate.device_id)[1])
        if changes:
            status_var.set(f"已保存：{', '.join(changes)}")
        else:
            status_var.set("无改动")

    buttons = ttk.Frame(frame)
    buttons.grid(row=3, column=0, sticky="e", pady=(10, 4))
    ttk.Button(buttons, text="保存", command=on_save).grid(row=0, column=0, padx=(0, 6))
    ttk.Button(buttons, text="关闭", command=root.destroy).grid(row=0, column=1)

    ttk.Label(frame, textvariable=status_var, wraplength=560, justify="left").grid(
        row=4, column=0, sticky="w"
    )
    root.protocol("WM_DELETE_WINDOW", root.destroy)

    # 打开窗口后自动探测一次（后台线程，不阻塞界面）
    root.after(200, on_check)

    try:
        root.mainloop()
    finally:
        with contextlib.suppress(tkinter.TclError):
            root.destroy()

    # 关窗 ≠ 停止采集：弹一次原生通知 + 常驻托盘图标（.NET NotifyIcon）。
    if not desktop.on_window_closed(path):
        _safe_write(
            "托盘启动失败（PowerShell 不可用？）；"
            "采集是否在跑请用 presence_win status 查看。\n"
        )
    return 0


def _safe_write(text: str) -> None:
    """pythonw 下 sys.stdout/stderr 可能是 None，写日志时不能崩。"""
    stream = sys.stderr or sys.stdout
    if stream is None:
        return
    with contextlib.suppress(OSError, ValueError):
        stream.write(text)
        stream.flush()


def main(config_path: str | Path | None = None, *, app: Any = None) -> int:
    """打开客户端配置窗口。

    返回 ``0`` 表示成功关闭，``2`` 表示环境不支持（如无 tkinter / 无桌面会话）。
    ``app`` 可注入窗口工厂（签名 ``app(config_path) -> int``），便于无头环境替换。
    """
    if app is not None:
        return int(app(config_path))
    path = Path(config_path) if config_path else default_config_path()
    try:
        import tkinter
    except ImportError:
        _safe_write("当前环境缺少 tkinter，无法打开图形界面；请安装带 Tk 的 Python 后重试。\n")
        return 2
    try:
        return _run_window(path)
    except tkinter.TclError as error:
        _safe_write(f"无法打开图形界面（{error}）；请在 Windows 桌面会话中重试。\n")
        return 2


__all__ = ["default_config_path", "main"]
