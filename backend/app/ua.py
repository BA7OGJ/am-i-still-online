"""极简 UA 解析（不引依赖）。

只产出三个粗粒度标签：设备类型 / 系统 / 浏览器。用途是公开页那张「访客 IP 卡」
显示「你用什么设备在看」，因此**故意不做指纹识别**：不取版本号、不取语言、
不取屏幕尺寸，也不落库。
"""

from __future__ import annotations

import re

DEVICE_TYPES = ("desktop", "mobile", "tablet", "bot", "unknown")

_BOT = re.compile(r"bot|crawler|spider|slurp|facebookexternalhit|python-requests|curl/", re.I)
_TABLET = re.compile(r"ipad|tablet|kindle|silk|playbook", re.I)
_MOBILE = re.compile(r"mobi|iphone|ipod|android.*mobile|windows phone", re.I)

_OS_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Windows", re.compile(r"Windows NT", re.I)),
    ("Android", re.compile(r"Android", re.I)),
    ("iOS", re.compile(r"iPhone|iPad|iPod", re.I)),
    ("macOS", re.compile(r"Macintosh|Mac OS X", re.I)),
    ("Linux", re.compile(r"Linux|X11", re.I)),
)

_BROWSER_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    # 顺序有意义：Edge/Opera 的 UA 里也含 Chrome，Chrome 的 UA 里也含 Safari。
    ("Edge", re.compile(r"Edg[A-Za-z]*/", re.I)),
    ("Opera", re.compile(r"OPR/|Opera", re.I)),
    ("Firefox", re.compile(r"Firefox/", re.I)),
    ("Chrome", re.compile(r"Chrome/|CriOS|Chromium", re.I)),
    ("Safari", re.compile(r"Safari/", re.I)),
)


def device_type(user_agent: str | None) -> str:
    if not user_agent:
        return "unknown"
    if _BOT.search(user_agent):
        return "bot"
    if _TABLET.search(user_agent):
        return "tablet"
    if _MOBILE.search(user_agent):
        return "mobile"
    return "desktop"


def _first_match(rules: tuple[tuple[str, re.Pattern[str]], ...], text: str) -> str:
    for label, pattern in rules:
        if pattern.search(text):
            return label
    return "unknown"


def parse_user_agent(user_agent: str | None, *, limit: int = 256) -> dict[str, str]:
    """返回 `{type, os, browser}`；最多只看 UA 前 `limit` 个字符。"""
    if not user_agent:
        return {"type": "unknown", "os": "unknown", "browser": "unknown"}
    text = user_agent[:limit]
    return {
        "type": device_type(text),
        "os": _first_match(_OS_RULES, text),
        "browser": _first_match(_BROWSER_RULES, text),
    }
