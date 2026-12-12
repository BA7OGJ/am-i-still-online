"""公开序列化器（白名单式）。

规则（docs/08 §5）：
1. 只输出显式列在白名单里的键，不做「排除法」。
2. 字段级：只输出 `privacy == 'public'` 的字段；新增字段默认 private。
3. 值为 `unavailable` 或超过 `stale_multiplier × ttl` 时**不输出**，页面显示未知，
   绝不用旧值冒充新值。
4. SSE / REST 复用同一个函数（阶段 4 引入 SSE 时同样走这里）。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from app.analysis import engine
from app.db.models import FieldDefinition
from app.presence.service import PresenceSnapshot

# 公开设备对象的键白名单（新增键必须同时改这里与 docs/05、08）。
PUBLIC_DEVICE_KEYS: frozenset[str] = frozenset(
    {
        "id",
        "display_name",
        "kind",
        "platform",
        "online",
        "freshness",
        "last_seen_at",
        "state",
        "state_label",
        "fields",
    }
)

# 主题只暴露这些键；值与写入时使用同一套校验（禁止任意 CSS/HTML 注入）。
PUBLIC_THEME_KEYS: tuple[str, ...] = (
    "mode",
    "accent",
    "accent2",
    "background",
    "background_value",
    "overlay",
    "card_opacity",
)

PII_FORBIDDEN_KEYS: frozenset[str] = frozenset(
    {
        "ssid",
        "bssid",
        "path",
        "url",
        "title",
        "window_title",
        "cmdline",
        "ip",
        "location",
        "latitude",
        "longitude",
        "text",
        "keys",
        "keystrokes",
        "content",
    }
)


# ---------------------------------------------------------------- 状态文案规则
# 所有者 2026-12-12 决定：状态文字可按「某个数值字段满足条件」自定义替换。
# 只替换展示文案，不改变 activity engine 判出的 `state`（颜色与语义仍由 state 决定）。
RULE_FIELDS: tuple[str, ...] = (
    "keyboard_avg_kpm",
    "keyboard_rate_kpm",
    "keyboard_last_1m",
    "cpu_percent",
    "memory_percent",
    "battery_percent",
    "disk_percent",
    "uptime_seconds",
)

_COMPARATORS: dict[str, Callable[[float, float], bool]] = {
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
}


def _rule_matches(
    device: engine.DeviceSnapshot, rule: Mapping[str, Any], now: int
) -> bool:
    key = rule.get("field")
    op = rule.get("op")
    target = rule.get("value")
    if not isinstance(key, str) or key not in RULE_FIELDS:
        return False
    comparator = _COMPARATORS.get(op) if isinstance(op, str) else None
    if comparator is None or isinstance(target, bool) or not isinstance(target, (int, float)):
        return False
    state = device.fields.get(key)
    # 只有「新鲜」的证据才参与判定：过期值不能用来改文案（docs/07、§6.3）。
    if state is None or not engine.is_fresh(state, now):
        return False
    actual = state.value
    if isinstance(actual, bool) or not isinstance(actual, (int, float)):
        return False
    return comparator(float(actual), float(target))


def status_label_for(
    device: engine.DeviceSnapshot,
    default_label: str,
    rules: Mapping[str, Any] | None,
    now: int,
) -> str:
    """按顺序匹配规则，返回首个命中的自定义文案；都不命中时返回默认文案。"""
    raw = rules or {}
    if not bool(raw.get("enabled", False)):
        return default_label
    items = raw.get("rules")
    if not isinstance(items, list):
        return default_label
    for rule in items:
        if not isinstance(rule, Mapping):
            continue
        text = rule.get("text")
        if not isinstance(text, str) or not text:
            continue
        if _rule_matches(device, rule, now):
            return text
    return default_label

def _safe_label(labels: Mapping[str, str], key: str, fallback: str) -> str:
    return labels.get(key, fallback)


def public_theme(theme: Mapping[str, Any]) -> dict[str, Any]:
    """按白名单导出主题；缺失的键不输出，由前端回退到内置默认值。"""
    return {key: theme[key] for key in PUBLIC_THEME_KEYS if key in theme}


def is_online(device: engine.DeviceSnapshot, now: int, thresholds: Mapping[str, int]) -> bool:
    return not engine.is_offline(device, now, thresholds)


def device_freshness(
    device: engine.DeviceSnapshot, now: int, thresholds: Mapping[str, int]
) -> str:
    """fresh / stale / unknown：以最新可展示字段为准。"""
    displayable = [f for f in device.fields.values() if engine.is_displayable(f, now, thresholds)]
    if not displayable:
        return "unknown"
    newest = min(displayable, key=lambda f: now - f.observed_at)
    if now - newest.observed_at <= max(1, newest.ttl):
        return "fresh"
    return "stale"


def _public_field_value(
    definition: FieldDefinition, field_state: engine.FieldState, options: Mapping[str, bool]
) -> Any | None:
    """把字段值转成公开 JSON 值；返回 None 表示不输出该字段。"""
    value = field_state.value
    if value is None:
        return None
    if definition.value_type == "structured":
        if not isinstance(value, dict):
            return None
        category = value.get("category")
        if not isinstance(category, str):
            return None
        if not options.get("show_app_name", False):
            # 默认只暴露分类，不暴露应用名（D7）。
            return {"category": category}
        display_name = value.get("display_name")
        payload: dict[str, Any] = {"category": category}
        if isinstance(display_name, str) and display_name:
            payload["display_name"] = display_name
        # 窗口标题：仅在 `public_options.show_window_title` 打开时公开（所有者 2026-12-11 决定）。
        # 客户端已做本地清洗（黑名单/去路径/截断），服务端再做一次结构校验（ingest/values.py）。
        if options.get("show_window_title", False):
            title = value.get("title")
            if isinstance(title, str) and title:
                payload["title"] = title
        return payload
    return value


def build_public_fields(
    device: engine.DeviceSnapshot,
    definitions: Mapping[str, FieldDefinition],
    now: int,
    thresholds: Mapping[str, int],
    options: Mapping[str, bool],
) -> dict[str, Any]:
    """只遍历字段定义中出现且 privacy=public 的键。"""
    result: dict[str, Any] = {}
    for key in sorted(definitions):
        definition = definitions[key]
        if definition.privacy != "public":
            continue
        field_state = device.field(key)
        if field_state is None:
            continue
        if not engine.is_displayable(field_state, now, thresholds):
            continue
        value = _public_field_value(definition, field_state, options)
        if value is None:
            continue
        result[key] = value
    return result


def build_public_device(
    device: engine.DeviceSnapshot,
    state: str,
    labels: Mapping[str, str],
    definitions: Mapping[str, FieldDefinition],
    options: Mapping[str, bool],
    now: int,
    thresholds: Mapping[str, int],
    rules: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    default_label = _safe_label(labels, f"device.{state}", state)
    payload: dict[str, Any] = {
        "id": device.id,
        "display_name": device.display_name,
        "kind": device.kind,
        "platform": device.platform,
        "online": is_online(device, now, thresholds),
        "freshness": device_freshness(device, now, thresholds),
        "last_seen_at": device.last_seen_at,
        "state": state,
        # 文案可被所有者的条件规则替换（只改字，不改 state 的语义与配色）。
        "state_label": status_label_for(device, default_label, rules, now),
        "fields": build_public_fields(device, definitions, now, thresholds, options),
    }
    # 白名单自检：任何越界键在这里就会暴露（测试也会断言）。
    assert set(payload) <= PUBLIC_DEVICE_KEYS, "公开设备对象出现白名单外的键"
    return payload


def _number(value: Any, default: float, *, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return max(lo, min(hi, float(value)))


def public_page_settings(page: Mapping[str, Any] | None) -> dict[str, Any]:
    """公开页的刷新/去抖配置。只放展示节拍，不含任何隐私内容。"""
    raw = page or {}
    return {
        "poll_seconds": int(_number(raw.get("poll_seconds"), 15, lo=3, hi=300)),
        "debounce_enabled": bool(raw.get("debounce_enabled", True)),
        "debounce_seconds": int(_number(raw.get("debounce_seconds"), 8, lo=0, hi=120)),
        "debounce_threshold_percent": int(
            _number(raw.get("debounce_threshold_percent"), 3, lo=0, hi=50)
        ),
    }


# 自定义注入的上限（写入侧也按同一数字校验，这里再兜一层，防止老数据越界）。
MAX_CUSTOM_INJECTION = 8000
MAX_FOOTER_TEXT = 120


def _safe_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


def _safe_group(raw: Any) -> Mapping[str, Any]:
    return raw if isinstance(raw, Mapping) else {}


def public_ui(ui: Mapping[str, Any] | None) -> dict[str, Any]:
    """公开发布的外观/注入配置（白名单 + 截断）。

    `custom_css` / `custom_js` 是所有者有意公开发布到页面的样式与脚本，
    因此这里原样透传；它们由管理 Token 保护写入，且不敢放任何密钥（文档已警告）。
    """
    raw = ui or {}
    psk = _safe_group(raw.get("pskreport"))
    visitor = _safe_group(raw.get("visitor_card"))
    return {
        "glass": bool(raw.get("glass", False)),
        "background_image": _safe_text(raw.get("background_image"), 400),
        "custom_css": _safe_text(raw.get("custom_css"), MAX_CUSTOM_INJECTION),
        "custom_js": _safe_text(raw.get("custom_js"), MAX_CUSTOM_INJECTION),
        "footer_text": _safe_text(raw.get("footer_text"), MAX_FOOTER_TEXT),
        "pskreport": {
            "enabled": bool(psk.get("enabled", False)),
            "title": _safe_text(psk.get("title"), 60) or "PSK Reporter",
            "note": _safe_text(psk.get("note"), 200),
            "link": _safe_text(psk.get("link"), 400),
        },
        "visitor_card": {
            "enabled": bool(visitor.get("enabled", True)),
            "probe_url": _safe_text(visitor.get("probe_url"), 400),
        },
    }


def build_public_payload(
    snapshot: PresenceSnapshot,
    *,
    profile: Mapping[str, Any],
    labels: Mapping[str, str],
    options: Mapping[str, bool],
    now: int,
    thresholds: Mapping[str, int],
    theme: Mapping[str, Any] | None = None,
    page: Mapping[str, Any] | None = None,
    ui: Mapping[str, Any] | None = None,
    rules: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if snapshot.privacy_mode:
        return build_privacy_payload(snapshot, labels, now, theme, page, ui)

    devices = [
        build_public_device(
            device,
            snapshot.states[device.id],
            labels,
            snapshot.definitions,
            options,
            now,
            thresholds,
            rules,
        )
        for device in snapshot.devices
    ]
    level_label = _safe_label(labels, f"presence.{snapshot.level}", snapshot.level)
    if snapshot.manual is not None:
        # 手动状态的文案优先展示；颜色沿用映射后的级别。
        level_label = str(snapshot.manual.get("label") or level_label)
    payload: dict[str, Any] = {
        "page": public_page_settings(page),
        "profile": {
            "nickname": profile.get("nickname"),
            "avatar_url": profile.get("avatar_url"),
            "avatar_text": profile.get("avatar_text"),
            "bio": profile.get("bio"),
        },
        "presence": {
            "label": level_label,
            "level": snapshot.level,
            "contact_hint": snapshot.contact_hint,
            "tone": snapshot.contact_tone,
            "manual": snapshot.manual,
            "computed_at": snapshot.computed_at,
        },
        "devices": devices,
        # 时间轴在阶段 4 实现；当前固定返回 null（不返回空数组，避免暗示「无活动」）。
        "timeline": None,
        "theme": public_theme(theme or {}),
        "ui": public_ui(ui),
        "updated_at": snapshot.updated_at,
    }
    return payload


def build_privacy_payload(
    snapshot: PresenceSnapshot,
    labels: Mapping[str, str],
    now: int,
    theme: Mapping[str, Any] | None = None,
    page: Mapping[str, Any] | None = None,
    ui: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """隐私模式：不返回任何设备数据，也不返回个人资料（主题、节拍与外观属于展示配置，保留）。"""
    return {
        "privacy_mode": True,
        "theme": public_theme(theme or {}),
        # 隐私模式下也要保留刷新节拍，否则页面不会继续轮询去发现"已退出隐私模式"。
        "page": public_page_settings(page),
        # 外观配置同样保留：隐私提示本身也需要按所有者设定渲染。
        "ui": public_ui(ui),
        "presence": {
            "label": _safe_label(labels, "presence.private", "隐私模式：暂不展示详细状态"),
            "level": "private",
            "contact_hint": None,
            "tone": "none",
            "manual": None,
            "computed_at": snapshot.computed_at,
        },
        "devices": [],
        "timeline": None,
        "updated_at": now,
    }
