"""本地脱敏测试：不得产出路径、URL 或原始进程名；标题必须清洗后才能出现。"""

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


# ---------------------------------------------------------------- 窗口标题清洗
def _title_sanitizer(*, show_title: bool = True, show_unmapped: bool = False) -> AppSanitizer:
    return AppSanitizer(
        APP_MAP,
        {"ShellExperienceHost.exe"},
        default_category="other",
        show_unmapped_name=show_unmapped,
        show_window_title=show_title,
    )


def test_title_is_not_read_unless_enabled() -> None:
    sanitizer = _title_sanitizer(show_title=False)
    assert sanitizer.reads_window_title is False
    result = sanitizer.map_process("Code.exe", raw_title="main.py - VS Code")
    assert result is not None
    assert result.title is None
    assert "title" not in result.as_payload()


def test_title_keeps_document_and_drops_app_suffix() -> None:
    result = _title_sanitizer().map_process("Code.exe", raw_title="森林status - VS Code")
    assert result is not None
    assert result.title == "森林status"
    assert result.as_payload() == {
        "category": "work",
        "display_name": "VS Code",
        "title": "森林status",
    }


def test_title_joins_document_and_project() -> None:
    result = _title_sanitizer().map_process("Code.exe", raw_title="main.py - api - VS Code")
    assert result is not None
    assert result.title == "main · api"


def test_title_drops_trailing_app_name_when_mapped() -> None:
    result = _title_sanitizer().map_process("Code.exe", raw_title="main.py - VS Code")
    assert result is not None
    assert result.title == "main"


def test_title_blocklist_drops_secret_documents() -> None:
    for raw in (
        "离职申请.docx - Word",
        "2026年度绩效评估.xlsx - Excel",
        "招商银行 - Chrome",
        "工资单.xlsx - Excel",
        "password.txt - Notepad",
    ):
        result = _title_sanitizer().map_process("Code.exe", raw_title=raw)
        assert result is not None
        assert result.title is None, raw


def test_title_rejects_paths_urls_and_control_chars() -> None:
    for raw in (
        "C:\\Users\\me\\secret.txt",
        "/home/me/notes.md",
        "https://example.com/x",
        "www.example.com",
    ):
        result = _title_sanitizer().map_process("Code.exe", raw_title=raw)
        assert result is not None
        assert result.title is None, raw


def test_title_control_chars_are_normalized_not_kept() -> None:
    result = _title_sanitizer().map_process("Code.exe", raw_title="bad\x00\x1ftitle")
    assert result is not None
    assert result.title == "bad title"


def test_title_is_truncated() -> None:
    result = _title_sanitizer().map_process("Code.exe", raw_title="很长的标题" * 20)
    assert result is not None
    assert result.title is not None
    assert len(result.title) == 40
    assert result.title.endswith("…")


def test_title_hint_overrides_category() -> None:
    result = _title_sanitizer().map_process(
        "MysteryApp.exe", raw_title="YouTube - Google Chrome | 哔哩哔哩"
    )
    assert result is not None
    assert result.category == "entertainment"


def test_title_equal_to_app_name_is_dropped() -> None:
    result = _title_sanitizer().map_process("Code.exe", raw_title="VS Code")
    assert result is not None
    assert result.title is None
