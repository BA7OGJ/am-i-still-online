"""本地脱敏测试：不得产出标题、路径、URL 或原始进程名。"""

from __future__ import annotations

from presence_client_core.config import AppMapEntry
from presence_client_core.sanitizer import AppSanitizer, Foreground, basename

APP_MAP = {
    "Code.exe": AppMapEntry(display="VS Code", category="work"),
    "WeChat.exe": AppMapEntry(display="微信", category="chat"),
}


def _sanitizer(*, show_unmapped: bool = False) -> AppSanitizer:
    return AppSanitizer(
        APP_MAP,
        {"ShellExperienceHost.exe", "SearchHost.exe"},
        default_category="other",
        show_unmapped_name=show_unmapped,
    )


def test_basename_strips_paths() -> None:
    assert basename(r"C:\Program Files\App\Code.exe") == "Code.exe"
    assert basename("/usr/bin/firefox") == "firefox"
    assert basename("Code.exe") == "Code.exe"
    assert basename("") == ""


def test_mapped_process_returns_display_and_category() -> None:
    result = _sanitizer().map_process("Code.exe")
    assert result == Foreground(category="work", display_name="VS Code")
    assert result.as_payload() == {"category": "work", "display_name": "VS Code"}


def test_mapping_is_case_insensitive_and_uses_basename() -> None:
    result = _sanitizer().map_process(r"D:\tools\CODE.EXE")
    assert result is not None
    assert result.display_name == "VS Code"


def test_hidden_app_returns_none() -> None:
    assert _sanitizer().map_process("ShellExperienceHost.exe") is None


def test_unknown_process_not_shown_by_default() -> None:
    result = _sanitizer().map_process("MysteryApp.exe")
    assert result == Foreground(category="other", display_name=None)
    assert result is not None
    assert result.as_payload() == {"category": "other"}


def test_unknown_process_shown_when_enabled() -> None:
    result = _sanitizer(show_unmapped=True).map_process("MysteryApp.exe")
    assert result is not None
    assert result.display_name == "MysteryApp.exe"


def test_windows_title_like_text_is_rejected() -> None:
    # 即使映射表被写坏，展示名也不能带路径/URL。
    sanitizer = AppSanitizer(
        {"Bad.exe": AppMapEntry(display="C:\\Users\\me\\secret.txt", category="work")},
        set(),
    )
    result = sanitizer.map_process("Bad.exe")
    assert result is not None
    assert result.display_name is None
    assert result.category == "work"


def test_none_process_is_unavailable() -> None:
    assert _sanitizer().map_process(None) is None
