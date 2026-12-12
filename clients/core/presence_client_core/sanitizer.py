"""本地脱敏：把「进程名」变成「分类 + 展示名（+ 可选的窗口标题）」。

规则（docs/06 §4）：
- 只接受可执行文件名，任何路径分隔符之前的内容一律丢弃；
- 命中 hidden_apps → 返回 None（表示「无可展示前台」，不是「未知」）；
- 未映射应用 → 使用 default_category；只有显式开启 show_unmapped_name 才带原名；
- 展示名再次清洗，含路径/URL 字符或超长时只保留分类。

窗口标题（所有者 2026-12-11 决定改为「清洗后公开」）：
- **默认不读**：只有配置 `show_window_title: true` 才会去取标题，开关在客户端一侧；
- 取到后先过 :func:`sanitize_window_title`：命中敏感词、含路径或 URL、无有效字符一律丢弃；
- 去扩展名、"文档 - 应用名" 里的应用名后缀，聚合成 `"文档 · 项目"` 形式，截断到 40 字符；
- 标题同时用于**本机**分类纠偏（如标题含 YouTube → entertainment），该纠偏不改变隐私面。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from .config import AppMapEntry, sanitize_display_name

CATEGORIES: tuple[str, ...] = ("work", "chat", "entertainment", "browse", "other")

TITLE_MAX_LEN = 40

# 命中即整条丢弃：这些词意味着标题本身就在描述私密内容（docs/08 §4）。
TITLE_BLOCKLIST: tuple[str, ...] = (
    "银行",
    "支付",
    "转账",
    "密码",
    "验证码",
    "登录",
    "账号",
    "工资",
    "薪资",
    "报销",
    "发票",
    "合同",
    "离职",
    "简历",
    "身份证",
    "社保",
    "医保",
    "体检",
    "病历",
    "保单",
    "贷款",
    "信用卡",
    "存款",
    "收入",
    "报税",
    "绩效",
    "考核",
    "面试",
    "私密",
    "password",
    "passwd",
    "signin",
    "sign in",
    "login",
    "bank",
    "payment",
    "salary",
    "invoice",
    "resume",
    "medical",
    "private",
    "secret",
    "token",
    "otp",
    "2fa",
)

# 标题关键词 → 分类纠偏（只在本机生效，不上传关键词）。
CATEGORY_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "chat",
        (
            "微信",
            "wechat",
            "qq",
            "telegram",
            "slack",
            "discord",
            "teams",
            "钉钉",
            "飞书",
            "lark",
            "whatsapp",
            "messenger",
        ),
    ),
    (
        "entertainment",
        (
            "youtube",
            "bilibili",
            "哔哩哔哩",
            "netflix",
            "爱奇艺",
            "腾讯视频",
            "优酷",
            "spotify",
            "steam",
            "网易云音乐",
        ),
    ),
    (
        "work",
        (
            "github",
            "gitlab",
            "vscode",
            "visual studio",
            "intellij",
            "pycharm",
            "figma",
            "notion",
            "jira",
            "confluence",
            "excel",
            "powerpoint",
            "outlook",
            "会议",
        ),
    ),
    ("browse", ("chrome", "firefox", "edge", "safari", "浏览器")),
)

_TITLE_SEPARATORS = re.compile(r"\s+[-—–|·]\s+")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]+")
_WHITESPACE = re.compile(r"\s+")
_EXTENSIONS: tuple[str, ...] = (
    ".docx",
    ".doc",
    ".xlsx",
    ".xls",
    ".pptx",
    ".ppt",
    ".pdf",
    ".md",
    ".txt",
    ".py",
    ".tsx",
    ".ts",
    ".js",
    ".json",
    ".yaml",
    ".yml",
    ".png",
    ".jpg",
    ".jpeg",
    ".zip",
)


@dataclass(frozen=True, slots=True)
class Foreground:
    category: str
    display_name: str | None = None
    title: str | None = None

    def as_payload(self) -> dict[str, str]:
        payload = {"category": self.category}
        if self.display_name:
            payload["display_name"] = self.display_name
        if self.title:
            payload["title"] = self.title
        return payload


def basename(process: str) -> str:
    """只保留可执行文件名：遇到任意路径分隔符就取最后一段。"""
    candidate = process.strip().replace("\\", "/")
    return candidate.rsplit("/", 1)[-1]


def _strip_extension(text: str) -> str:
    lowered = text.lower()
    for extension in _EXTENSIONS:
        if lowered.endswith(extension) and len(lowered) > len(extension):
            return text[: -len(extension)]
    return text


def category_hint(title: str | None) -> str | None:
    """按标题关键词猜分类；只在本机使用，不上传关键词。"""
    if not title:
        return None
    lowered = title.lower()
    for category, words in CATEGORY_HINTS:
        if any(word in lowered for word in words):
            return category
    return None


def sanitize_window_title(raw: str | None, *, app_display: str | None = None) -> str | None:
    """把原始窗口标题清洗成可公开的短标题；无法安全表达时返回 None。

    宁可少显示，也不猜：任何一步不确定就整条丢弃。
    """
    if not raw:
        return None
    text = _WHITESPACE.sub(" ", _CONTROL_CHARS.sub(" ", raw)).strip()
    if len(text) < 2:
        return None
    lowered = text.lower()
    if any(word in lowered for word in TITLE_BLOCKLIST):
        return None
    if "://" in lowered or "www." in lowered:
        return None
    if "\\" in text or "/" in text:
        return None

    segments = [segment.strip() for segment in _TITLE_SEPARATORS.split(text) if segment.strip()]
    if len(segments) > 1 and app_display and segments[-1].lower() == app_display.lower():
        # "文档 - 应用名" 的常见格式：去掉尾部应用名，应用名另有字段承载。
        segments.pop()
    if not segments:
        return None

    segments[0] = _strip_extension(segments[0])
    joined = " · ".join(segment for segment in segments if segment)
    if not joined or not any(ch.isalnum() for ch in joined):
        return None
    if app_display and joined.lower() == app_display.lower():
        return None
    if len(joined) > TITLE_MAX_LEN:
        joined = joined[: TITLE_MAX_LEN - 1] + "…"
    return joined


class AppSanitizer:
    def __init__(
        self,
        app_map: Mapping[str, AppMapEntry],
        hidden_apps: frozenset[str] | set[str],
        *,
        default_category: str = "other",
        show_unmapped_name: bool = False,
        show_window_title: bool = False,
    ) -> None:
        self._app_map = {key.lower(): value for key, value in app_map.items()}
        self._hidden = frozenset(name.lower() for name in hidden_apps)
        self._default_category = (
            default_category if default_category in CATEGORIES else "other"
        )
        self._show_unmapped = show_unmapped_name
        self._show_window_title = show_window_title

    @property
    def reads_window_title(self) -> bool:
        """采集器用它决定要不要调用 `GetWindowTextW`（关掉就完全不读）。"""
        return self._show_window_title

    def map_process(
        self, process: str | None, *, raw_title: str | None = None
    ) -> Foreground | None:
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
            title = self._sanitize_title(raw_title, app_display=display)
            return Foreground(
                category=category_hint(title) or entry.category,
                display_name=display,
                title=title,
            )
        if self._show_unmapped:
            display = sanitize_display_name(name)
            title = self._sanitize_title(raw_title, app_display=display)
            return Foreground(
                category=category_hint(title) or self._default_category,
                display_name=display,
                title=title,
            )
        title = self._sanitize_title(raw_title)
        return Foreground(
            category=category_hint(title) or self._default_category,
            display_name=None,
            title=title,
        )

    def _sanitize_title(
        self, raw_title: str | None, *, app_display: str | None = None
    ) -> str | None:
        """开关关掉时连清洗都不做（调用方也就不会去读标题）。"""
        if not self._show_window_title:
            return None
        return sanitize_window_title(raw_title, app_display=app_display)
