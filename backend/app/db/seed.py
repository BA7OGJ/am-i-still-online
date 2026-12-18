"""内置字段定义与默认设置（首次启动写入，幂等）。"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import DeviceField, FieldDefinition, Setting

# key, label, value_type, privacy, ttl_seconds, min_interval_seconds, unit, icon, enum_values
#
# 隐私默认值遵循「新增字段默认 private」：只有明确需要展示给访客的字段才是 public。
# `last_user_input_at` 保持 private：它等价于「用户最后一次操作设备的精确时刻」，
# 公开页只需要设备状态结论，不需要这个时间戳。
BUILTIN_FIELDS: tuple[tuple[str, str, str, str, int, int, str | None, str | None], ...] = (
    ("online", "在线", "boolean", "public", 180, 15, None, "plug"),
    ("cpu_percent", "CPU", "percentage", "public", 120, 15, "%", "cpu"),
    ("memory_percent", "内存", "percentage", "public", 120, 15, "%", "memory"),
    ("memory_used_mb", "已用内存", "integer", "private", 120, 30, "MB", "memory"),
    ("disk_percent", "磁盘", "percentage", "private", 300, 60, "%", "disk"),
    ("battery_percent", "电量", "percentage", "public", 300, 60, "%", "battery"),
    ("charging", "充电中", "boolean", "public", 300, 60, None, "battery"),
    ("power_mode", "电源模式", "enum", "public", 300, 60, None, "battery"),
    ("screen_locked", "屏幕锁定", "boolean", "public", 120, 15, None, "lock"),
    ("screen_on", "屏幕点亮", "boolean", "public", 120, 15, None, "screen"),
    ("foreground", "前台应用", "structured", "public", 120, 15, None, "app"),
    ("network_type", "网络类型", "enum", "public", 300, 60, None, "network"),
    ("last_user_input_at", "最近输入时间", "timestamp", "private", 120, 15, None, "clock"),
    ("uptime_seconds", "运行时长", "duration", "public", 300, 60, "s", "clock"),
    (
        "keyboard_total_in_window",
        "键盘计数（窗口内）",
        "integer",
        "private",
        120,
        30,
        None,
        "keyboard",
    ),
    ("keyboard_last_1m", "键盘（1 分钟）", "integer", "public", 120, 15, None, "keyboard"),
    ("keyboard_last_5m", "键盘（5 分钟）", "integer", "private", 120, 15, None, "keyboard"),
    ("keyboard_last_15m", "键盘（15 分钟）", "integer", "private", 120, 15, None, "keyboard"),
    (
        "keyboard_last_activity_at",
        "键盘最近活动",
        "timestamp",
        "private",
        120,
        15,
        None,
        "keyboard",
    ),
    # 键盘活动接入（docs/11 §2 方式 B）：客户端只读外部软件的**当日累计计数**，
    # 本地算出「窗口内是否活跃」与「每分钟速率」两个值上报。
    # 布尔值公开（粒度比次数更粗，与公开页只展示等级的设计一致）；
    # 速率按「新增字段默认 private」只存储、不对外展示。
    ("keyboard_active", "键盘活跃", "boolean", "public", 120, 15, None, "keyboard"),
    ("keyboard_rate_kpm", "键盘速率", "float", "private", 120, 15, "次/分", "keyboard"),
    # 平均敲击速度：客户端每 60 秒采样一次再计算（min_interval 与服务端节流一致）。
    ("keyboard_avg_kpm", "平均敲击速度", "float", "private", 120, 60, "次/分", "keyboard"),
)

FIELD_ENUMS: dict[str, list[str]] = {
    "network_type": ["wifi", "wired", "mobile", "none", "unknown"],
    # 与 power-profiles-daemon / Linux 客户端 power_mode 采集器对齐；
    # 「拿不到」用 null 表示，不要造一个 unknown 取值。
    "power_mode": ["performance", "balanced", "power-saver"],
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "profile": {
        "nickname": "森林",
        "avatar_url": None,
        "avatar_text": "森",
        "bio": "现在可能在忙，发消息我会尽快看",
    },
    "theme": {
        # 所有者 2026-12-12 决定：默认改成「蓝粉白」浅色；
        # 原深色仍可通过 mode=dark 或访客预设切回。
        "mode": "light",
        "accent": "#4f7cf7",
        "accent2": "#f48fb1",
        "background": "gradient",
        "background_value": (
            "linear-gradient(160deg, #f7faff 0%, #fdf3f8 55%, #eef3ff 100%)"
        ),
        "overlay": 0.08,
        "card_opacity": 0.92,
    },
    "status_labels": {
        "device.active": "正在使用",
        "device.recently_active": "最近使用过",
        "device.idle": "在线但无明显操作",
        "device.locked": "已锁定",
        "device.offline": "离线",
        "device.unknown": "无法判断",
        "presence.likely_active": "很可能正在使用设备",
        "presence.recently_active": "近期使用过设备",
        "presence.no_clear_activity": "目前没有明显活动",
        "presence.unknown": "暂时无法判断",
        "presence.private": "隐私模式：暂不展示详细状态",
        "contact.phone_active": "现在可能在用手机，可以尝试联系",
        "contact.computer_active": "电脑正在使用，可能会看到消息",
        "contact.recently_active": "最近有活动，但目前没有明显操作",
        "contact.no_clear_activity": "目前设备均没有活动",
        "contact.unknown": "状态暂时无法更新",
        "contact.manual_available": "可以联系",
        "contact.manual_busy": "暂时忙碌",
        "contact.manual_resting": "正在休息",
        "contact.manual_later": "稍后再联系",
        "contact.manual_do_not_disturb": "请勿打扰",
        "manual.available": "可以联系",
        "manual.busy": "暂时忙碌",
        "manual.resting": "正在休息",
        "manual.later": "稍后再联系",
        "manual.do_not_disturb": "请勿打扰",
    },
    "thresholds": {
        "offline_after_seconds": 180,
        "field_default_ttl_seconds": 120,
        "active_kb_1m": 5,
        "recent_kb_5m": 10,
        "active_input_window_seconds": 120,
        "recent_input_window_seconds": 900,
        "phone_active_window_seconds": 300,
        "phone_recent_window_seconds": 900,
        # 手机离线阈值（docs/07 §5 / engine.DEFAULT_THRESHOLDS）；桌面仍用 offline_after_seconds
        "phone_offline_after_seconds": 1800,
        "stale_multiplier": 3,
        "event_debounce_seconds": 60,
    },
    "retention": {"activity_hours": 24, "ingest_log_hours": 1},
    "keyboard": {"enabled": False, "window_seconds": 900},
    # 所有者 2026-12-11 决定：公开展示应用名与（已本地清洗的）窗口标题。
    # 想收回隐私面：PATCH /api/v1/admin/settings/public_options 把对应项置 false。
    "public_options": {
        "show_app_name": True,
        "show_window_title": True,
        "show_timeline": True,
        "show_keyboard_level": True,
    },
    "heartbeat": {"seconds": 30},
    # 公开页的刷新速度与数据去抖：管理台「界面」页在线可改，公开页据此轮询与平滑展示。
    "public_page": {
        # 轮询间隔（秒）。太小会打服务端限流，太大状态不跟手。
        "poll_seconds": 15,
        # 去抖动：数值必须稳定够久才上屏，避免 99%→98%→99% 这种来回跳。
        "debounce_enabled": True,
        "debounce_seconds": 8,
        # 变化小于该百分比时视为抖动，直接忽略（0 表示只要变化就上屏）。
        "debounce_threshold_percent": 3,
    },
    # 在线状态文案的条件替换（所有者 2026-12-12 决定）：
    # 按数组顺序匹配，**首个命中**生效；规则把设备卡片上的状态文字替换成自定义文案。
    # 只做「文案替换」，不改 activity engine 判出的 state（颜色/语义仍由 state 决定）。
    "status_rules": {
        "enabled": True,
        "rules": [
            {
                "field": "keyboard_avg_kpm",
                "op": ">=",
                "value": 120,
                "text": "奋笔疾书",
                "tone": "ok",
            },
            {
                "field": "keyboard_avg_kpm",
                "op": "<",
                "value": 10,
                "text": "干不动一点",
                "tone": "warn",
            },
        ],
    },    # 公开页外观与「可注入」配置（管理台「界面」页在线可改）。
    # 警告：custom_css / custom_js 会**原样发布到公开页**，只应放样式与展示脚本，
    # 绝不能放任何密钥或隐私数据 —— 它们对所有访客可见。
    "ui": {
        "glass": False,
        "background_image": "",
        "custom_css": "",
        "custom_js": "",
        "footer_text": "",
        "pskreport": {"enabled": False, "title": "PSK Reporter", "note": "", "link": ""},
        "visitor_card": {"enabled": True, "probe_url": ""},
    },
}


def field_definition_rows() -> list[FieldDefinition]:
    """构造内置字段定义（不写库）。"""
    rows: list[FieldDefinition] = []
    for key, label, value_type, privacy, ttl, min_interval, unit, icon in BUILTIN_FIELDS:
        rows.append(
            FieldDefinition(
                key=key,
                label=label,
                value_type=value_type,
                unit=unit,
                icon=icon,
                privacy=privacy,
                enum_values=FIELD_ENUMS.get(key),
                ttl_seconds=ttl,
                min_interval_seconds=min_interval,
                format_rule=None,
                builtin=True,
            )
        )
    return rows


def _prune_removed_builtin_fields(session: Session) -> list[str]:
    """删掉代码里已不存在、但库里还留着的**内置**字段。

    只在字段仍是 `builtin=True` 时动手：所有者通过管理台新增的自定义字段（builtin=False）
    永远不会被这里删掉。删除字段同时清掉它已有的取值，避免留下"永远收不到数据"的孤儿行。
    """
    current = {row[0] for row in BUILTIN_FIELDS}
    rows = {row.key: row for row in session.scalars(select(FieldDefinition)).all()}
    removed: list[str] = []
    for key in sorted(set(rows) - current):
        row = rows[key]
        if not row.builtin:
            continue
        session.execute(delete(DeviceField).where(DeviceField.field_key == key))
        session.delete(row)
        removed.append(key)
    return removed


def seed_defaults(session: Session) -> None:
    """写入缺失的内置字段与默认设置；已存在的不覆盖（不破坏所有者配置）。"""
    removed = _prune_removed_builtin_fields(session)
    if removed:
        session.flush()
    existing_fields = set(session.scalars(select(FieldDefinition.key)).all())
    for row in field_definition_rows():
        if row.key not in existing_fields:
            session.add(row)

    existing_settings = set(session.scalars(select(Setting.key)).all())
    now = int(time.time())
    for key, value in DEFAULT_SETTINGS.items():
        if key not in existing_settings:
            session.add(Setting(key=key, value=value, updated_at=now))

    session.commit()
