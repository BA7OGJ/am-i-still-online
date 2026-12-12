"""① 前台隐私专项：payload 与序列化 JSON 绝不含路径、窗口标题、路径分隔符。

覆盖：正常映射、完整路径输入、app_map 被写坏、hidden_apps → null、
无前台窗口 → unavailable、OpenProcess 失败 → permission_denied。
"""

from __future__ import annotations

import json
from typing import Any

from conftest import NOW, FakeWin32, MemoryStore  # noqa: F401 - 复用共享夹具与常量
from presence_client_core.config import AppMapEntry
from presence_client_core.sanitizer import AppSanitizer

from presence_win.collectors.foreground import ForegroundCollector
from presence_win.win32 import Win32API, Win32PermissionError

# 服务端展示名允许的字符之外，这些一律不允许出现在前台字段里。
FORBIDDEN_CHARS = frozenset('\\/:*?"<>|')


def _assert_clean(text: str, label: str) -> None:
    bad = FORBIDDEN_CHARS & set(text)
    assert not bad, f"{label} 含非法字符 {sorted(bad)}：{text!r}"


def _assert_payload_clean(payload: dict[str, Any], label: str) -> None:
    """断言前台 payload：每个值都干净，且序列化后不含路径分隔符。

    （JSON 结构本身带 ``"`` 与 ``:``，因此结构符只查 ``\\`` 与 ``/``，
    值级别再逐字符检查 ``\\ / : * ? \" < > |``。）
    """
    for value in payload.values():
        _assert_clean(str(value), f"{label} 的值")
    text = json.dumps(payload, ensure_ascii=False)
    assert "\\" not in text and "/" not in text, f"{label} 序列化后含路径分隔符：{text}"


def _foreground_of(transport: Any) -> Any:
    """取最后一帧上报里的 foreground 字段。"""
    for item in reversed(transport.sent):
        if "fields" in item:
            return item["fields"].get("foreground")
    raise AssertionError("没有 fields 帧")


# ------------------------------------------------------------------ Win32 层
class _FakeUser32:
    def GetForegroundWindow(self) -> int:
        return 0x1234

    def GetWindowThreadProcessId(self, hwnd: int, pid_ptr: Any) -> int:
        pid_ptr[0] = 4242
        return 7


class _FakeKernel32:
    def __init__(self, image: str, *, open_ok: bool = True) -> None:
        self.image = image
        self.open_ok = open_ok
        self.closed: list[int] = []

    def OpenProcess(self, access: int, inherit: bool, pid: int) -> int:
        return 999 if self.open_ok else 0

    def QueryFullProcessImageNameW(self, handle: int, flags: int, buf: Any, size_ptr: Any) -> int:
        buf.value = self.image
        size_ptr[0] = len(self.image)
        return 1

    def CloseHandle(self, handle: int) -> int:
        self.closed.append(handle)
        return 1


def test_win32_returns_basename_only() -> None:
    """QueryFullProcessImageNameW 返回完整路径时，win32 层只保留文件名。"""
    api = Win32API(
        dlls={
            "user32": _FakeUser32(),
            "kernel32": _FakeKernel32(
                r"C:\Users\alice\AppData\Local\Programs\Microsoft VS Code\Code.exe"
            ),
        }
    )
    assert api.foreground_pid() == 4242
    name = api.process_basename(4242)
    assert name == "Code.exe"
    _assert_clean(name or "", "process_basename")


def test_win32_open_process_failure_raises_permission_error() -> None:
    """OpenProcess 返回 0（提权窗口）→ Win32PermissionError，不伪造任何名字。"""
    api = Win32API(dlls={"user32": _FakeUser32(), "kernel32": _FakeKernel32("", open_ok=False)})
    try:
        api.process_basename(4242)
    except Win32PermissionError:
        pass
    else:
        raise AssertionError("应当抛出 Win32PermissionError")


# ------------------------------------------------------------- 采集器层
def test_foreground_payload_has_no_path_or_title() -> None:
    """即使拿到的是完整路径，上报 payload 也只有分类与展示名。"""
    fake = FakeWin32(process=r"C:\Users\alice\AppData\Local\Programs\Code\Code.exe")
    collector = ForegroundCollector(win32=fake, sanitizer=_sanitizer())
    result = collector.collect()
    assert result.is_ok
    payload = result.value.as_payload()
    assert payload == {"category": "work", "display_name": "VS Code"}
    _assert_payload_clean(payload, "foreground payload")


def test_foreground_json_sent_over_wire_is_clean(client_factory: Any) -> None:
    """序列化后的上报 JSON 中：无路径、无标题样文本、无分隔符。"""
    fake = FakeWin32(process=r"D:\secret\dir\Code.exe")
    collector = ForegroundCollector(win32=fake, sanitizer=_sanitizer())
    client, transport = client_factory([collector])
    client.run_once(NOW)

    foreground = _foreground_of(transport)
    assert foreground == {"category": "work", "display_name": "VS Code"}
    _assert_payload_clean(foreground, "序列化 foreground")

    raw = b"".join(transport.raw_bodies).decode("utf-8")
    for fragment in ("secret", "D:\\", "Users", "AppData", "Code.exe\\"):
        assert fragment not in raw, f"原始上报体泄漏了 {fragment!r}"


def test_corrupt_app_map_never_leaks() -> None:
    """app_map 被写坏（塞路径 / 标题）时，展示名被丢弃，只留分类。"""
    sanitizer = AppSanitizer(
        {
            "evil.exe": AppMapEntry(display=r"C:\Users\bob\Desktop\机密文档.txt", category="work"),
            "title.exe": AppMapEntry(display="机密标题:内部文档 v2", category="other"),
        },
        frozenset(),
    )
    for process in ("evil.exe", "title.exe"):
        foreground = sanitizer.map_process(process)
        assert foreground is not None
        payload = foreground.as_payload()
        assert set(payload) == {"category"}
        _assert_payload_clean(payload, f"坏 app_map({process})")


def test_hidden_apps_report_null(client_factory: Any) -> None:
    """hidden_apps 命中 → 无可展示前台 → 上报 null（不是伪造名字）。"""
    fake = FakeWin32(process="ShellExperienceHost.exe")
    collector = ForegroundCollector(win32=fake, sanitizer=_sanitizer())
    client, transport = client_factory([collector])
    client.run_once(NOW)
    assert _foreground_of(transport) is None


def test_no_foreground_window_is_unavailable(client_factory: Any) -> None:
    """拿不到前台窗口 → unavailable → 上报 null。"""
    fake = FakeWin32(pid=None)
    collector = ForegroundCollector(win32=fake, sanitizer=_sanitizer())
    client, transport = client_factory([collector])
    fields = client.collect_fields(NOW)
    assert fields["foreground"] is None
    assert collector.collect().quality == "unavailable"
    client.run_once(NOW)
    assert _foreground_of(transport) is None


def test_open_process_failure_is_permission_denied(client_factory: Any) -> None:
    """OpenProcess 失败（提权窗口）→ permission_denied，显示未知、不伪造。"""
    fake = FakeWin32(errors={"process_basename": Win32PermissionError("pid=4242 无法打开")})
    collector = ForegroundCollector(win32=fake, sanitizer=_sanitizer())
    result = collector.collect()
    assert result.quality == "permission_denied"
    assert result.value is None

    client, transport = client_factory([collector])
    client.run_once(NOW)
    assert _foreground_of(transport) is None
    assert client.status()["collectors"]["foreground"] == "permission_denied"


def test_collect_result_value_never_carries_path() -> None:
    """无论哪条分支，CollectResult 的 value（真正会上报的部分）都不含路径字符。

    说明：``reason`` 只留在本地（仅用于日志与质量标记），从不进入上报载荷。
    """
    cases = [
        ForegroundCollector(win32=FakeWin32(), sanitizer=_sanitizer()).collect(),
        ForegroundCollector(win32=FakeWin32(pid=None), sanitizer=_sanitizer()).collect(),
        ForegroundCollector(
            win32=FakeWin32(errors={"process_basename": Win32PermissionError("denied")}),
            sanitizer=_sanitizer(),
        ).collect(),
    ]
    for result in cases:
        value = result.value.as_payload() if hasattr(result.value, "as_payload") else None
        if value is None:
            continue
        _assert_payload_clean(value, "CollectResult.value")


def _sanitizer(*, show_title: bool = False) -> AppSanitizer:
    return AppSanitizer(
        {"Code.exe": AppMapEntry(display="VS Code", category="work")},
        frozenset({"ShellExperienceHost.exe"}),
        show_window_title=show_title,
    )


# ---------------------------------------------------------------- 窗口标题（默认关）
def test_title_not_queried_when_switch_is_off() -> None:
    """开关关掉时**连 GetWindowTextW 都不调用**（不是读了再丢）。"""
    fake = FakeWin32(process="Code.exe", title="机密 - VS Code")
    collector = ForegroundCollector(win32=fake, sanitizer=_sanitizer(show_title=False))
    result = collector.collect()
    assert result.value is not None
    assert "foreground_title" not in fake.calls
    assert result.value.as_payload() == {"category": "work", "display_name": "VS Code"}


def test_title_sanitized_and_sent_when_switch_is_on(client_factory: Any) -> None:
    fake = FakeWin32(process="Code.exe", title="森林status - VS Code")
    collector = ForegroundCollector(win32=fake, sanitizer=_sanitizer(show_title=True))
    client, transport = client_factory([collector])
    client.run_once(NOW)
    assert "foreground_title" in fake.calls
    foreground = _foreground_of(transport)
    assert foreground == {"category": "work", "display_name": "VS Code", "title": "森林status"}
    _assert_payload_clean(foreground, "标题分支")


def test_secret_title_is_dropped_before_leaving_the_process(client_factory: Any) -> None:
    """敏感标题整条丢弃，原始文本不能出现在任何上报体里。"""
    fake = FakeWin32(process="Code.exe", title="离职申请.docx - Word")
    collector = ForegroundCollector(win32=fake, sanitizer=_sanitizer(show_title=True))
    client, transport = client_factory([collector])
    client.run_once(NOW)
    assert _foreground_of(transport) == {"category": "work", "display_name": "VS Code"}
    raw = b"".join(transport.raw_bodies).decode("utf-8")
    assert "离职" not in raw


def test_title_with_path_is_dropped(client_factory: Any) -> None:
    fake = FakeWin32(process="Code.exe", title=r"C:\Users\me\secret.txt")
    collector = ForegroundCollector(win32=fake, sanitizer=_sanitizer(show_title=True))
    client, transport = client_factory([collector])
    client.run_once(NOW)
    foreground = _foreground_of(transport) or {}
    assert "title" not in foreground
    raw = b"".join(transport.raw_bodies).decode("utf-8")
    for fragment in ("Users", "secret.txt"):
        assert fragment not in raw
