"""字段值解析与校验。

设计要点：
- 字段「类型」来自内置枚举（`value_type`），不接受任意 JSON 结构。
- `foreground` 是唯一的受控结构化字段，只允许 `category` + `display_name`。
- 错误消息只包含字段键与原因，**不回显字段原值**，避免把敏感内容写进响应或日志。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, NoReturn

from app.db.models import FieldDefinition

FOREGROUND_CATEGORIES: tuple[str, ...] = ("work", "chat", "entertainment", "browse", "other")
FOREGROUND_ALLOWED_KEYS = frozenset({"category", "display_name", "title"})
# 路径 / URL / 标题分隔符：出现即拒绝（docs/08 §4）。
FORBIDDEN_NAME_CHARS = frozenset("\\/:*?\"<>|")
# 窗口标题：允许常见标点（`:` `|` `-` 在标题里很常见），只拒绝路径与 URL 结构。
FORBIDDEN_TITLE_CHARS = frozenset("\\/")
MAX_DISPLAY_NAME = 40
MAX_TITLE = 40
MAX_STRING_LEN = 64
MAX_KEY_LEN = 48


class FieldValueError(ValueError):
    """字段值非法（由调用方转换为 422）。"""


@dataclass(frozen=True, slots=True)
class ParsedValue:
    """解析后的字段值：文本用于展示，数值用于查询与判定。"""

    value_text: str | None
    value_num: float | None
    quality: str
    decoded: Any


@dataclass(frozen=True, slots=True)
class Range:
    minimum: float | None = None
    maximum: float | None = None


# 内置字段的取值范围（服务端权威，客户端不得放宽）。
RANGES: dict[str, Range] = {
    "cpu_percent": Range(0, 100),
    "memory_percent": Range(0, 100),
    "disk_percent": Range(0, 100),
    "battery_percent": Range(0, 100),
    "memory_used_mb": Range(0, 10_000_000),
    "uptime_seconds": Range(0, 4_000_000_000),
    "keyboard_total_in_window": Range(0, 10_000_000),
    "keyboard_last_1m": Range(0, 100_000),
    "keyboard_last_5m": Range(0, 500_000),
    "keyboard_last_15m": Range(0, 1_500_000),
    # 键盘活跃速率（次/分）：客户端把累计计数换算成每分钟速率，两位小数。
    "keyboard_rate_kpm": Range(0, 100_000),
    "keyboard_avg_kpm": Range(0, 100_000),
}


def _reject(message: str) -> NoReturn:
    raise FieldValueError(message)


def _check_number(key: str, value: Any, *, integer: bool) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _reject(f"字段 '{key}' 类型错误")
    if integer and not isinstance(value, int):
        _reject(f"字段 '{key}' 必须是整数")
    number = float(value)
    bounds = RANGES.get(key)
    if bounds is not None:
        if bounds.minimum is not None and number < bounds.minimum:
            _reject(f"字段 '{key}' 超出范围")
        if bounds.maximum is not None and number > bounds.maximum:
            _reject(f"字段 '{key}' 超出范围")
    return number


def _check_string(key: str, value: Any) -> str:
    if not isinstance(value, str):
        _reject(f"字段 '{key}' 类型错误")
    cleaned = value.strip()
    if len(cleaned) > MAX_STRING_LEN:
        _reject(f"字段 '{key}' 过长")
    if any(ord(ch) < 32 for ch in cleaned):
        _reject(f"字段 '{key}' 含控制字符")
    return cleaned


def _parse_foreground(value: Any) -> str:
    if not isinstance(value, dict):
        _reject("字段 'foreground' 必须是对象")
    extra = set(value) - FOREGROUND_ALLOWED_KEYS
    if extra:
        _reject("字段 'foreground' 含未允许的子键")
    category = value.get("category")
    if category not in FOREGROUND_CATEGORIES:
        _reject("字段 'foreground' 的 category 非法")
    payload: dict[str, str] = {"category": str(category)}
    display_name = value.get("display_name")
    if display_name is not None:
        if not isinstance(display_name, str):
            _reject("字段 'foreground' 的 display_name 类型错误")
        name = display_name.strip()
        if len(name) > MAX_DISPLAY_NAME:
            _reject("字段 'foreground' 的 display_name 过长")
        if any(ch in FORBIDDEN_NAME_CHARS for ch in name):
            _reject("字段 'foreground' 的 display_name 含路径或 URL 字符")
        if any(ord(ch) < 32 for ch in name):
            _reject("字段 'foreground' 的 display_name 含控制字符")
        if name:
            payload["display_name"] = name
    title = value.get("title")
    if title is not None:
        if not isinstance(title, str):
            _reject("字段 'foreground' 的 title 类型错误")
        text = title.strip()
        if len(text) > MAX_TITLE:
            _reject("字段 'foreground' 的 title 过长")
        if any(ch in FORBIDDEN_TITLE_CHARS for ch in text):
            _reject("字段 'foreground' 的 title 含路径字符")
        if "://" in text or "www." in text.lower():
            _reject("字段 'foreground' 的 title 含 URL")
        if any(ord(ch) < 32 for ch in text):
            _reject("字段 'foreground' 的 title 含控制字符")
        if text:
            payload["title"] = text
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def parse_value(
    key: str, value: Any, definition: FieldDefinition, *, now: int
) -> ParsedValue:
    """按字段定义解析一个上报值；非法时抛 FieldValueError。

    `value is None` 表示客户端「无法获取」，落库为 `quality=unavailable`，
    公开页显示为未知，**不会回填旧值**。
    """
    if value is None:
        return ParsedValue(None, None, "unavailable", None)

    value_type = definition.value_type

    if value_type == "structured":
        if key != "foreground":
            _reject(f"字段 '{key}' 不支持结构化取值")
        text = _parse_foreground(value)
        return ParsedValue(text, None, "ok", json.loads(text))

    if value_type == "boolean":
        if not isinstance(value, bool):
            _reject(f"字段 '{key}' 类型错误")
        return ParsedValue("true" if value else "false", 1.0 if value else 0.0, "ok", value)

    if value_type == "enum":
        if not isinstance(value, str):
            _reject(f"字段 '{key}' 类型错误")
        allowed = definition.enum_values or []
        if value not in allowed:
            _reject(f"字段 '{key}' 取值不在枚举内")
        return ParsedValue(value, None, "ok", value)

    if value_type in {"percentage", "float"}:
        number = _check_number(key, value, integer=False)
        return ParsedValue(_format_number(number), number, "ok", number)

    if value_type in {"integer", "duration"}:
        number = _check_number(key, value, integer=True)
        return ParsedValue(str(int(number)), number, "ok", int(number))

    if value_type == "timestamp":
        if isinstance(value, bool) or not isinstance(value, int):
            _reject(f"字段 '{key}' 必须是整数时间戳")
        if value < 0 or value > now + 300:
            _reject(f"字段 '{key}' 时间戳超出范围")
        return ParsedValue(str(value), float(value), "ok", value)

    # string 及未识别的自定义类型：只允许短文本。
    text = _check_string(key, value)
    return ParsedValue(text, None, "ok", text)


def _format_number(number: float) -> str:
    if number == int(number):
        return str(int(number))
    return f"{number:.4f}".rstrip("0").rstrip(".")


def decode_value(
    definition: FieldDefinition, value_text: str | None, value_num: float | None
) -> Any:
    """把库里的值还原为公开输出需要的 Python 值。"""
    if value_text is None and value_num is None:
        return None
    if definition.value_type == "boolean":
        return value_text == "true"
    if definition.value_type == "structured":
        if not value_text:
            return None
        try:
            parsed = json.loads(value_text)
        except json.JSONDecodeError:  # pragma: no cover - 仅当库被外部写入
            return None
        return parsed if isinstance(parsed, dict) else None
    if definition.value_type in {"percentage", "float"}:
        return value_num
    if definition.value_type in {"integer", "duration", "timestamp"}:
        return int(value_num) if value_num is not None else None
    return value_text
