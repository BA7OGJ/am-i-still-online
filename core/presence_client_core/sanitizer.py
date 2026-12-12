"""本地脱敏：把「进程名」变成「分类 + 展示名」，绝不携带窗口标题/路径/URL。

规则（docs/06 §4）：
- 只接受可执行文件名，任何路径分隔符之前的内容一律丢弃；
- 命中 hidden_apps → 返回 None（表示「无可展示前台」，不是「未知」）；
- 未映射应用 → 使用 default_category；只有显式开启 show_unmapped_name 才带原名；
- 展示名再次清洗，含路径/URL 字符或超长时只保留分类。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .config import AppMapEntry, sanitize_display_name

CATEGORIES: tuple[str, ...] = ("work", "chat", "entertainment", "browse", "other")


@dataclass(frozen=True, slots=True)
class Foreground:
    category: str
    display_name: str | None = None

    def as_payload(self) -> dict[str, str]:
        payload = {"category": self.category}
        if self.display_name:
            payload["display_name"] = self.display_name
        return payload


def basename(process: str) -> str:
    """只保留可执行文件名：遇到任意路径分隔符就取最后一段。"""
    candidate = process.strip().replace("\\", "/")
    return candidate.rsplit("/", 1)[-1]


class AppSanitizer:
    def __init__(
        self,
        app_map: Mapping[str, AppMapEntry],
        hidden_apps: frozenset[str] | set[str],
        *,
        default_category: str = "other",
        show_unmapped_name: bool = False,
    ) -> None:
        self._app_map = {key.lower(): value for key, value in app_map.items()}
        self._hidden = frozenset(name.lower() for name in hidden_apps)
        self._default_category = (
            default_category if default_category in CATEGORIES else "other"
        )
        self._show_unmapped = show_unmapped_name

    def map_process(self, process: str | None) -> Foreground | None:
        if process is None:
            return None
        name = basename(process)
        if not name:
            return None
        lowered = name.lower()
        if lowered in self._hidden:
            # 系统外壳类进程：当作「无可展示前台」。
            return None
        entry = self._app_map.get(lowered)
        if entry is not None:
            display = sanitize_display_name(entry.display)
            return Foreground(category=entry.category, display_name=display)
        if self._show_unmapped:
            display = sanitize_display_name(name)
            return Foreground(category=self._default_category, display_name=display)
        return Foreground(category=self._default_category, display_name=None)
