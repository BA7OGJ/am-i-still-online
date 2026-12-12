"""键盘接入配置的纯逻辑（**不导入 tkinter**，可在无界面环境直接测试）。

隐私红线：本模块只处理「数据来源 / 数据文件路径 / 阈值 / 统计窗口」，
键盘活动本身来自 KeyStats 写下的**当日累计敲击总次数**；
这里不读取、不保存任何字符、按键名或按键序列，配置文件里也严禁出现 Token。
"""

from __future__ import annotations

import contextlib
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from presence_client_core.keyboard_counter import (
    DEFAULT_SAMPLE_SECONDS,
    MAX_SAMPLE_SECONDS,
    MIN_SAMPLE_SECONDS,
)

# 数据来源：http = 旧的本地回环 HTTP 接收端；keystats = 只读 KeyStats 数据文件。
SOURCE_LABELS: dict[str, str] = {
    "http": "本地 HTTP 接收端",
    "keystats": "KeyStats 文件",
    "both": "两者都用",
}
SOURCES: tuple[str, ...] = tuple(SOURCE_LABELS)
KEYSTATS_SOURCES: tuple[str, ...] = ("keystats", "both")

DEFAULT_SOURCE = "http"
DEFAULT_THRESHOLD_PER_MINUTE = 50
MIN_THRESHOLD_PER_MINUTE = 1
MAX_THRESHOLD_PER_MINUTE = 100_000
DEFAULT_WINDOW_SECONDS = 60
MIN_WINDOW_SECONDS = 60
MAX_WINDOW_SECONDS = 3600

# 系统凭据库里的 Token 前缀；它出现在路径里说明用户误把 Token 粘进了配置。
CREDENTIAL_PREFIX = "pst_"

# 「平均敲击速度」采样周期的合法范围与默认值，唯一真源在 core 的 keyboard_counter。

_MISSING = object()


class KeyboardSettingsError(ValueError):
    """键盘接入配置非法；消息为中文，可直接展示在界面上。"""


def default_source_path() -> str:
    """默认 KeyStats 数据文件路径（保留 %LOCALAPPDATA% 占位，由核心在读取时展开）。"""
    return "%LOCALAPPDATA%\\KeyStats\\daily_stats.json"


@dataclass
class KeyboardSettingsDraft:
    """界面一屏的配置草稿；``enabled`` 同时对应 keyboard.enabled 与 modules.keyboard。"""

    enabled: bool = False
    source: str = DEFAULT_SOURCE
    source_path: str = field(default_factory=default_source_path)
    active_threshold_per_minute: int = DEFAULT_THRESHOLD_PER_MINUTE
    active_window_seconds: int = DEFAULT_WINDOW_SECONDS
    sample_seconds: int = DEFAULT_SAMPLE_SECONDS


# ------------------------------------------------------------------ 读取
def load_draft(config_path: str | Path) -> KeyboardSettingsDraft:
    """读取配置生成草稿。

    - 文件不存在：返回默认值（不抛异常）；
    - YAML 解析失败：抛 :class:`KeyboardSettingsError`。
    """
    path = Path(config_path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return KeyboardSettingsDraft()
    except OSError as error:
        raise KeyboardSettingsError(f"读取配置文件失败：{error}") from None

    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as error:
        detail = _yaml_error_text(error)
        raise KeyboardSettingsError(f"配置文件 YAML 解析失败（{detail}）") from None

    if raw is None:
        data: dict[str, Any] = {}
    elif isinstance(raw, dict):
        data = raw
    else:
        raise KeyboardSettingsError("配置文件顶层必须是映射（键值对）")

    keyboard = _section(data, "keyboard")
    modules = _section(data, "modules")
    path_value = keyboard.get("source_path")
    if path_value is None:
        source_path = default_source_path()
    elif isinstance(path_value, str):
        source_path = path_value
    else:
        raise KeyboardSettingsError("keyboard.source_path 必须是字符串或 null")

    # 两个开关必须同时为 true 才生效，界面只暴露一个复选框。
    enabled = _read_bool(keyboard, "enabled", False, "keyboard.enabled") and _read_bool(
        modules, "keyboard", False, "modules.keyboard"
    )
    return KeyboardSettingsDraft(
        enabled=enabled,
        source=_read_str(keyboard, "source", DEFAULT_SOURCE, "keyboard.source"),
        source_path=source_path,
        active_threshold_per_minute=_read_int(
            keyboard,
            "active_threshold_per_minute",
            DEFAULT_THRESHOLD_PER_MINUTE,
            "keyboard.active_threshold_per_minute",
        ),
        active_window_seconds=_read_int(
            keyboard,
            "active_window_seconds",
            DEFAULT_WINDOW_SECONDS,
            "keyboard.active_window_seconds",
        ),
        sample_seconds=_read_int(
            keyboard,
            "sample_seconds",
            DEFAULT_SAMPLE_SECONDS,
            "keyboard.sample_seconds",
        ),
    )


def _section(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise KeyboardSettingsError(f"{name} 段必须是映射")
    return value


def _read_str(section: dict[str, Any], key: str, default: str, label: str) -> str:
    value = section.get(key)
    if value is None:
        return default
    if not isinstance(value, str):
        raise KeyboardSettingsError(f"{label} 必须是字符串")
    return value


def _read_bool(section: dict[str, Any], key: str, default: bool, label: str) -> bool:
    value = section.get(key)
    if value is None:
        return default
    if not isinstance(value, bool):
        raise KeyboardSettingsError(f"{label} 必须是布尔值")
    return value


def _read_int(section: dict[str, Any], key: str, default: int, label: str) -> int:
    value = section.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise KeyboardSettingsError(f"{label} 必须是整数")
    return value


def _yaml_error_text(error: yaml.YAMLError) -> str:
    lines = str(error).strip().splitlines()
    return lines[0] if lines else type(error).__name__


# ------------------------------------------------------------------ 校验
def validate_draft(draft: KeyboardSettingsDraft) -> None:
    """校验草稿；任何问题都抛 :class:`KeyboardSettingsError`（中文、指明字段）。"""
    if not isinstance(draft.enabled, bool):
        raise KeyboardSettingsError("keyboard.enabled 必须是布尔值")
    if draft.source not in SOURCES:
        raise KeyboardSettingsError(
            f"keyboard.source 非法：{draft.source!r}，只允许 http / keystats / both"
        )
    _check_int_range(
        draft.active_threshold_per_minute,
        "keyboard.active_threshold_per_minute",
        MIN_THRESHOLD_PER_MINUTE,
        MAX_THRESHOLD_PER_MINUTE,
        "次/分钟",
    )
    _check_int_range(
        draft.active_window_seconds,
        "keyboard.active_window_seconds",
        MIN_WINDOW_SECONDS,
        MAX_WINDOW_SECONDS,
        "秒",
    )
    _check_int_range(
        draft.sample_seconds,
        "keyboard.sample_seconds",
        MIN_SAMPLE_SECONDS,
        MAX_SAMPLE_SECONDS,
        "秒",
    )
    if draft.source in KEYSTATS_SOURCES and (
        not isinstance(draft.source_path, str) or not draft.source_path.strip()
    ):
        raise KeyboardSettingsError(
            "keyboard.source_path 不能为空：选择 KeyStats 时必须指定数据文件"
        )
    path_text = draft.source_path if isinstance(draft.source_path, str) else ""
    if CREDENTIAL_PREFIX in path_text:
        raise KeyboardSettingsError(
            "keyboard.source_path 不允许包含 Token（pst_ 前缀）；配置文件中严禁保存 Token"
        )


def _check_int_range(value: Any, label: str, minimum: int, maximum: int, unit: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise KeyboardSettingsError(f"{label} 必须是整数（单位：{unit}）")
    if not minimum <= value <= maximum:
        raise KeyboardSettingsError(
            f"{label} 超出范围：允许 {minimum}-{maximum}（{unit}），当前 {value}"
        )


# ------------------------------------------------------------------ 保存
def save_draft(config_path: str | Path, draft: KeyboardSettingsDraft) -> list[str]:
    """校验并原子保存草稿，返回被改动的点分键名列表（无改动返回空列表）。

    只写 keyboard 段的来源/阈值/采样键、keyboard.enabled 与 modules.keyboard；
    其余键（含 server、token_file 等）原样保留，绝不写入任何 Token。
    **注意**：写入是「重新序列化整份 YAML」，因此只有文件开头的注释块会被保留
    （那里通常写着「Token 不进本文件」这类安全提醒），段内注释不会保留。
    """
    validate_draft(draft)
    path = Path(config_path)
    data, original_text = _read_for_update(path)
    keyboard = _section_for_update(data, "keyboard")
    modules = _section_for_update(data, "modules")

    changes: list[str] = []
    _assign(keyboard, "enabled", draft.enabled, "keyboard.enabled", changes)
    _assign(keyboard, "source", draft.source, "keyboard.source", changes)
    _assign(keyboard, "source_path", draft.source_path, "keyboard.source_path", changes)
    _assign(
        keyboard,
        "active_threshold_per_minute",
        draft.active_threshold_per_minute,
        "keyboard.active_threshold_per_minute",
        changes,
    )
    _assign(
        keyboard,
        "active_window_seconds",
        draft.active_window_seconds,
        "keyboard.active_window_seconds",
        changes,
    )
    _assign(
        keyboard,
        "sample_seconds",
        draft.sample_seconds,
        "keyboard.sample_seconds",
        changes,
    )
    _assign(modules, "keyboard", draft.enabled, "modules.keyboard", changes)

    if not changes:
        return []
    data["keyboard"] = keyboard
    data["modules"] = modules
    _atomic_write(path, data, header=_leading_comments(original_text))
    return changes


def _read_for_update(path: Path) -> tuple[dict[str, Any], str]:
    """读回整份配置与其原文（原文只用来保留文件头注释）。"""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}, ""
    except OSError as error:
        raise KeyboardSettingsError(f"读取配置文件失败：{error}") from None
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as error:
        detail = _yaml_error_text(error)
        raise KeyboardSettingsError(
            f"配置文件 YAML 解析失败（{detail}），未覆盖原文件"
        ) from None
    if raw is None:
        return {}, text
    if not isinstance(raw, dict):
        raise KeyboardSettingsError("配置文件顶层必须是映射（键值对），未覆盖原文件")
    return raw, text


def _leading_comments(text: str) -> str:
    """取文件开头的注释/空行块；遇到第一行正文就停止。"""
    kept: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            break
        kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept)


def _section_for_update(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise KeyboardSettingsError(f"{name} 段必须是映射，未覆盖原文件")
    return dict(value)


def _assign(
    section: dict[str, Any], key: str, value: Any, label: str, changes: list[str]
) -> None:
    current = section.get(key, _MISSING)
    if current is _MISSING or current != value or type(current) is not type(value):
        section[key] = value
        changes.append(label)


def _atomic_write(path: Path, data: dict[str, Any], *, header: str = "") -> None:
    """同目录 ``*.tmp`` + ``os.replace`` 原子写入（utf-8 / LF）。"""
    body = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False)
    text = f"{header}\n{body}" if header else body
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f"{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except OSError as error:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise KeyboardSettingsError(f"保存配置失败：{error}") from None
