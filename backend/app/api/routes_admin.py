"""管理接口（阶段 3 的最小集合）。

鉴权：阶段 3 使用环境变量中的高熵 `PRESENCE_ADMIN_TOKEN`（Bearer）。
阶段 4 会替换为管理员密码登录 + 会话（docs/05 §6.1），届时保留本路由结构即可。

注意：管理接口使用**独立**序列化逻辑，不复用公开序列化器的「放行版」。
"""

from __future__ import annotations

import json
import re
import secrets
import time
from typing import Any, Literal, cast

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import CursorResult, delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_config, get_session
from app.auth.tokens import (
    generate_device_token,
    hash_token,
    new_token_id,
    require_admin,
    token_prefix,
)
from app.db.models import (
    Device,
    DeviceField,
    DeviceToken,
    FieldDefinition,
    PresenceState,
    Setting,
)
from app.db.seed import DEFAULT_SETTINGS
from app.errors import bad_request, not_found, unprocessable
from app.presence.service import ensure_state_row
from app.settings_store import load_all

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{3,8}$")
_GRADIENT = re.compile(r"^(?:linear|radial|conic)-gradient\([0-9a-zA-Z#%.,()\s-]+\)$")
_SAFE_URL = re.compile(r"^https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+$")


def admin_guard(request: Request, authorization: str | None = Header(default=None)) -> None:
    require_admin(get_config(request).admin_token, authorization)


# 所有管理接口都挂在这里的守卫上，避免逐个路由遗漏。
router = APIRouter(
    prefix="/api/v1/admin", tags=["admin"], dependencies=[Depends(admin_guard)]
)


def _now() -> int:
    return int(time.time())


def _device_dict(session: Session, device: Device) -> dict[str, Any]:
    tokens = session.scalars(
        select(DeviceToken)
        .where(DeviceToken.device_id == device.id)
        .order_by(DeviceToken.created_at.desc())
    ).all()
    return {
        "id": device.id,
        "slug": device.slug,
        "display_name": device.display_name,
        "kind": device.kind,
        "platform": device.platform,
        "enabled": device.enabled,
        "visible_public": device.visible_public,
        "sort_order": device.sort_order,
        "created_at": device.created_at,
        "last_seen_at": device.last_seen_at,
        "tokens": [
            {
                "id": token.id,
                "prefix": token.prefix,
                "created_at": token.created_at,
                "revoked_at": token.revoked_at,
                "expires_at": token.expires_at,
                "last_used_at": token.last_used_at,
            }
            for token in tokens
        ],
    }


def _issue_token(session: Session, device_id: str, now: int) -> tuple[str, DeviceToken]:
    plaintext = generate_device_token()
    token = DeviceToken(
        id=new_token_id(),
        device_id=device_id,
        token_hash=hash_token(plaintext),
        prefix=token_prefix(plaintext),
        created_at=now,
        expires_at=None,
        revoked_at=None,
        last_used_at=None,
    )
    session.add(token)
    return plaintext, token


class DeviceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9-]*$")
    display_name: str = Field(min_length=1, max_length=80)
    kind: Literal["phone", "desktop", "laptop", "other", "watch"] = "other"
    platform: Literal["windows", "linux", "android", "ios", "macos", "legacy", "other"] = "other"
    sort_order: int = Field(default=0, ge=0, le=10_000)


class DevicePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    enabled: bool | None = None
    visible_public: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10_000)


class SettingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: Any


class PrivacyMode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class ManualStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["available", "busy", "resting", "later", "do_not_disturb"]
    note: str | None = Field(default=None, max_length=80)
    until: int | None = Field(default=None, ge=0)


def _clean_text(value: str, *, limit: int, multiline: bool = False) -> str:
    # 自定义 CSS/JS 允许换行与制表符；其它控制字符一律拒绝。
    text = value.replace("\r\n", "\n").replace("\r", "\n") if multiline else value
    text = text.strip()
    if len(text) > limit:
        raise unprocessable("文本过长")
    allowed = {9, 10} if multiline else set()
    if any(ord(ch) < 32 and ord(ch) not in allowed for ch in text):
        raise unprocessable("文本含控制字符")
    return text


def _require_http_url(value: str, label: str) -> None:
    if not _SAFE_URL.match(value):
        raise unprocessable(f"{label} 必须是 http(s) URL")


def _validate_nested_setting(
    field: str, default: dict[str, Any], raw: Any
) -> dict[str, Any]:
    """`ui.pskreport` / `ui.visitor_card` 这类嵌套对象：只允许默认值里有的子键。"""
    if not isinstance(raw, dict):
        raise unprocessable(f"设置项 {field} 必须是对象")
    unknown = set(raw) - set(default)
    if unknown:
        raise unprocessable(f"设置项 {field} 含未允许的子键")
    merged = dict(default)
    for sub, sub_default in default.items():
        if sub not in raw:
            continue
        value = raw[sub]
        if isinstance(sub_default, bool):
            if not isinstance(value, bool):
                raise unprocessable(f"设置项 {field}.{sub} 必须是布尔值")
            merged[sub] = value
        elif isinstance(sub_default, str):
            if not isinstance(value, str):
                raise unprocessable(f"设置项 {field}.{sub} 必须是字符串")
            text = _clean_text(value, limit=400)
            if sub in {"link", "probe_url"} and text:
                _require_http_url(text, f"{field}.{sub}")
            merged[sub] = text
        else:
            raise unprocessable(f"设置项 {field}.{sub} 不支持")
    return merged


# 状态文案规则：字段白名单与比较符必须与服务端判定逻辑（privacy/serializer.py）一致。
_RULE_FIELDS = frozenset(
    {
        "keyboard_avg_kpm",
        "keyboard_rate_kpm",
        "keyboard_last_1m",
        "cpu_percent",
        "memory_percent",
        "battery_percent",
        "disk_percent",
        "uptime_seconds",
    }
)
_RULE_OPS = frozenset({">", ">=", "<", "<=", "==", "!="})
_RULE_TONES = frozenset({"ok", "warn", "busy", "none"})
_RULE_KEYS = frozenset({"field", "op", "value", "text", "tone"})
MAX_STATUS_RULES = 10


def _validate_status_rules(value: dict[str, Any]) -> dict[str, Any]:
    """校验「条件 → 文案」规则组：有序、首个命中生效、最多 10 条。"""
    unknown = set(value) - {"enabled", "rules"}
    if unknown:
        raise unprocessable("status_rules 含未允许的键")
    enabled = value.get("enabled", True)
    if not isinstance(enabled, bool):
        raise unprocessable("status_rules.enabled 必须是布尔值")
    rules = value.get("rules", [])
    if not isinstance(rules, list):
        raise unprocessable("status_rules.rules 必须是数组")
    if len(rules) > MAX_STATUS_RULES:
        raise unprocessable(f"状态规则最多 {MAX_STATUS_RULES} 条")
    cleaned: list[dict[str, Any]] = []
    for index, item in enumerate(rules, start=1):
        if not isinstance(item, dict):
            raise unprocessable(f"第 {index} 条规则必须是对象")
        extra = set(item) - _RULE_KEYS
        if extra:
            raise unprocessable(f"第 {index} 条规则含未允许的键")
        field_name = item.get("field")
        if field_name not in _RULE_FIELDS:
            raise unprocessable(f"第 {index} 条规则的字段不在允许列表内")
        op = item.get("op")
        if op not in _RULE_OPS:
            raise unprocessable(f"第 {index} 条规则的条件非法")
        number = item.get("value")
        if isinstance(number, bool) or not isinstance(number, (int, float)):
            raise unprocessable(f"第 {index} 条规则的阈值必须是数字")
        if not 0 <= float(number) <= 10_000_000:
            raise unprocessable(f"第 {index} 条规则的阈值超出范围")
        text = item.get("text")
        if not isinstance(text, str):
            raise unprocessable(f"第 {index} 条规则的文案必须是字符串")
        cleaned_text = _clean_text(text, limit=40)
        if not cleaned_text:
            raise unprocessable(f"第 {index} 条规则的文案不能为空")
        tone = item.get("tone", "none")
        if tone not in _RULE_TONES:
            raise unprocessable(f"第 {index} 条规则的色调非法")
        cleaned.append(
            {
                "field": str(field_name),
                "op": str(op),
                "value": float(number),
                "text": cleaned_text,
                "tone": str(tone),
            }
        )
    return {"enabled": enabled, "rules": cleaned}


def _validate_setting(key: str, value: Any) -> dict[str, Any]:
    """严格校验热更新设置：不允许注入任意 HTML、也不允许塞入未知字段。

    例外 1：`ui.custom_css` / `ui.custom_js` 是所有者**有意**注入到公开页的样式与脚本，
    按约定原样保存（有长度上限），文档里明确警告不能放任何密钥。
    例外 2：`status_rules` 是「条件 → 文案」的有序规则列表，单独校验。
    """
    if key not in DEFAULT_SETTINGS:
        raise not_found("未知设置项")
    if not isinstance(value, dict):
        raise unprocessable("设置值必须是对象")
    if key == "status_rules":
        return _validate_status_rules(value)
    defaults = DEFAULT_SETTINGS[key]
    unknown = set(value) - set(defaults)
    if unknown:
        raise unprocessable("设置值含未允许的键")
    max_bytes = 32_768 if key == "ui" else 8192
    if len(json.dumps(value)) > max_bytes:
        raise unprocessable("设置值过大")

    cleaned: dict[str, Any] = {}
    for field, raw in value.items():
        default = defaults[field]
        if isinstance(default, bool):
            if not isinstance(raw, bool):
                raise unprocessable(f"设置项 {field} 必须是布尔值")
            cleaned[field] = raw
        elif isinstance(default, int):
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise unprocessable(f"设置项 {field} 必须是数字")
            number = int(raw)
            if number < 0 or number > 10_000_000:
                raise unprocessable(f"设置项 {field} 超出范围")
            cleaned[field] = number
        elif isinstance(default, float):
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise unprocessable(f"设置项 {field} 必须是数字")
            if not 0 <= float(raw) <= 1:
                raise unprocessable(f"设置项 {field} 超出范围")
            cleaned[field] = float(raw)
        elif default is None:
            if raw is None:
                cleaned[field] = None
            elif isinstance(raw, str):
                cleaned[field] = _clean_text(raw, limit=200)
            else:
                raise unprocessable(f"设置项 {field} 类型错误")
        elif isinstance(default, dict):
            cleaned[field] = _validate_nested_setting(field, default, raw)
        elif isinstance(default, str):
            if not isinstance(raw, str):
                raise unprocessable(f"设置项 {field} 必须是字符串")
            cleaned[field] = _validate_setting_string(key, field, raw)
        else:
            raise unprocessable(f"设置项 {field} 不支持")

    if key == "public_page":
        poll = cleaned.get("poll_seconds")
        if poll is not None and not 3 <= poll <= 300:
            raise unprocessable("public_page.poll_seconds 必须在 3–300 秒之间")
        hold = cleaned.get("debounce_seconds")
        if hold is not None and not 0 <= hold <= 120:
            raise unprocessable("public_page.debounce_seconds 必须在 0–120 秒之间")
        threshold = cleaned.get("debounce_threshold_percent")
        if threshold is not None and not 0 <= threshold <= 50:
            raise unprocessable("public_page.debounce_threshold_percent 必须在 0–50 之间")

    if key == "theme":
        mode = cleaned.get("mode")
        if mode is not None and mode not in {"light", "dark"}:
            raise unprocessable("theme.mode 只能是 light 或 dark")
        accent = cleaned.get("accent")
        if accent is not None and not _HEX_COLOR.match(accent):
            raise unprocessable("theme.accent 必须是十六进制颜色")
        accent2 = cleaned.get("accent2")
        if accent2 is not None and not _HEX_COLOR.match(accent2):
            raise unprocessable("theme.accent2 必须是十六进制颜色")
        background = cleaned.get("background")
        if background is not None and background not in {"gradient", "color", "image", "none"}:
            raise unprocessable("theme.background 取值非法")
        background_value = cleaned.get("background_value")
        if background_value is not None:
            _validate_background(background_value)
    return cleaned


# `ui` 分组的字符串上限：注入内容可以长，但必须有界（发布到公开页的东西）。
_UI_TEXT_LIMITS: dict[str, int] = {
    "custom_css": 8000,
    "custom_js": 8000,
    "footer_text": 120,
    "background_image": 400,
}


def _validate_setting_string(key: str, field: str, raw: str) -> str:
    if key == "ui" and field in {"custom_css", "custom_js"}:
        return _clean_text(raw, limit=_UI_TEXT_LIMITS[field], multiline=True)
    limit = _UI_TEXT_LIMITS.get(field, 400) if key == "ui" else 400
    text = _clean_text(raw, limit=limit)
    if key == "ui" and field == "background_image" and text:
        _require_http_url(text, "ui.background_image")
    if key == "theme" and field == "background_value":
        _validate_background(text)
    if key == "profile" and field == "avatar_url" and text and not _SAFE_URL.match(text):
        raise unprocessable("profile.avatar_url 必须是 http(s) URL")
    return text


def _validate_background(value: str) -> None:
    """背景只允许：受控渐变、十六进制/rgb 颜色、http(s) 图片地址。"""
    if not value:
        return
    if _GRADIENT.match(value):
        return
    if _HEX_COLOR.match(value):
        return
    if value.startswith(("rgb(", "hsl(")) and re.match(r"^[a-z]+\([0-9a-zA-Z%.,\s]+\)$", value):
        return
    if _SAFE_URL.match(value):
        return
    raise unprocessable("背景取值不合法（只支持渐变、颜色或 http(s) 图片地址）")


@router.get("/devices")
def list_devices(session: Session = Depends(get_session)) -> dict[str, Any]:
    devices = session.scalars(select(Device).order_by(Device.sort_order, Device.id)).all()
    return {"devices": [_device_dict(session, device) for device in devices]}


@router.get("/session")
def admin_session(session: Session = Depends(get_session)) -> dict[str, Any]:
    """管理端的「我是谁 / 你能干什么」探针。

    前端用它做两件事：① 校验 Token 是否有效；② 探测服务端能力，
    这样管理界面可以独立发布，不必和某一版后端强绑（缺哪个能力就隐藏对应面板）。
    """
    devices = session.scalars(select(Device)).all()
    state = session.get(PresenceState, 1)
    return {
        "ok": True,
        "stage": 3,
        "server_time": _now(),
        "device_count": len(devices),
        "privacy_mode": bool(state.privacy_mode) if state is not None else False,
        "capabilities": [
            "devices",
            "tokens",
            "settings",
            "presence",
            "controls",
            "manual",
            "public_options",
        ],
    }


@router.post("/devices", status_code=201)
def create_device(payload: DeviceCreate, session: Session = Depends(get_session)) -> dict[str, Any]:
    if session.scalars(select(Device).where(Device.slug == payload.slug)).first() is not None:
        raise bad_request("slug 已存在")
    now = _now()
    device = Device(
        id="dev_" + secrets.token_hex(4),
        slug=payload.slug,
        display_name=payload.display_name,
        kind=payload.kind,
        platform=payload.platform,
        enabled=True,
        visible_public=True,
        sort_order=payload.sort_order,
        created_at=now,
    )
    session.add(device)
    session.flush()
    plaintext, _token = _issue_token(session, device.id, now)
    session.commit()
    return {"device": _device_dict(session, device), "token": plaintext}


@router.patch("/devices/{device_id}")
def patch_device(
    device_id: str, payload: DevicePatch, session: Session = Depends(get_session)
) -> dict[str, Any]:
    device = session.get(Device, device_id)
    if device is None:
        raise not_found("设备不存在")
    if payload.display_name is not None:
        device.display_name = payload.display_name.strip()
    if payload.enabled is not None:
        device.enabled = payload.enabled
    if payload.visible_public is not None:
        device.visible_public = payload.visible_public
    if payload.sort_order is not None:
        device.sort_order = payload.sort_order
    session.commit()
    return {"device": _device_dict(session, device)}


@router.get("/devices/{device_id}/tokens")
def list_tokens(device_id: str, session: Session = Depends(get_session)) -> dict[str, Any]:
    device = session.get(Device, device_id)
    if device is None:
        raise not_found("设备不存在")
    return {"tokens": _device_dict(session, device)["tokens"]}


@router.post("/devices/{device_id}/tokens", status_code=201)
def create_token(device_id: str, session: Session = Depends(get_session)) -> dict[str, Any]:
    device = session.get(Device, device_id)
    if device is None:
        raise not_found("设备不存在")
    now = _now()
    plaintext, token = _issue_token(session, device.id, now)
    session.commit()
    return {
        "token": plaintext,
        "token_id": token.id,
        "prefix": token.prefix,
        "created_at": token.created_at,
    }


@router.post("/tokens/{token_id}/revoke")
def revoke_token(token_id: str, session: Session = Depends(get_session)) -> dict[str, Any]:
    token = session.get(DeviceToken, token_id)
    if token is None:
        raise not_found("Token 不存在")
    if token.revoked_at is None:
        token.revoked_at = _now()
        session.commit()
    return {"ok": True, "token_id": token.id, "revoked_at": token.revoked_at}


# ----------------------------------------------------------------- 键值/字段管理
class FieldUpdate(BaseModel):
    """字段定义的可改项。

    刻意不允许改 `key` / `value_type` / `enum_values`：改类型会让已有取值与校验规则错位，
    比"停用再新建"危险得多。需要换类型时请停用旧字段、再走自定义字段流程。
    """

    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, min_length=1, max_length=64)
    privacy: Literal["public", "private", "hidden"] | None = None
    ttl_seconds: int | None = Field(default=None, ge=5, le=86400)
    min_interval_seconds: int | None = Field(default=None, ge=1, le=3600)


def _field_dict(row: FieldDefinition) -> dict[str, Any]:
    return {
        "key": row.key,
        "label": row.label,
        "value_type": row.value_type,
        "unit": row.unit,
        "icon": row.icon,
        "privacy": row.privacy,
        "enum_values": row.enum_values,
        "ttl_seconds": row.ttl_seconds,
        "min_interval_seconds": row.min_interval_seconds,
        "builtin": row.builtin,
    }


def _field_or_404(session: Session, key: str) -> FieldDefinition:
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,47}", key):
        raise bad_request("字段名非法")
    row = session.get(FieldDefinition, key)
    if row is None:
        raise not_found("字段不存在")
    return row


@router.get("/fields")
def list_fields(session: Session = Depends(get_session)) -> dict[str, Any]:
    """列出所有可接收的键及其类型/隐私/新鲜度配置（含已停用的 hidden 字段）。"""
    rows = session.scalars(select(FieldDefinition).order_by(FieldDefinition.key)).all()
    return {"fields": [_field_dict(row) for row in rows]}


@router.patch("/fields/{key}")
def patch_field(
    key: str, payload: FieldUpdate, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """改标签 / 隐私（public / private / hidden=停用）/ 新鲜度阈值。

    停用（`privacy="hidden"`）是可逆的：上报会被服务端拒收，但历史取值保留。
    """
    row = _field_or_404(session, key)
    if payload.label is not None:
        row.label = payload.label.strip()
    if payload.privacy is not None:
        row.privacy = payload.privacy
    if payload.ttl_seconds is not None:
        row.ttl_seconds = payload.ttl_seconds
    if payload.min_interval_seconds is not None:
        row.min_interval_seconds = payload.min_interval_seconds
    session.commit()
    return {"ok": True, "field": _field_dict(row)}


@router.delete("/fields/{key}")
def delete_field(key: str, session: Session = Depends(get_session)) -> dict[str, Any]:
    """物理删除一个**自定义**字段（含已上报的取值）。

    内置字段不允许删除：它由代码内置表维护，删了下一次启动会被重新种回来，
    只会造成"删了又回来"的困惑——请改用停用。
    """
    row = _field_or_404(session, key)
    if row.builtin:
        raise bad_request("内置字段不支持删除，请改为停用（privacy=hidden）")
    # DML 的 execute() 运行时返回 CursorResult（有 rowcount），但 Session.execute 的
    # 签名声明为 Result[Any]，mypy 看不到 rowcount。这里按实参类型收窄，行为不变：
    # rowcount 仍是本次 DELETE 命中的行数。
    removed = cast(
        "CursorResult[Any]",
        session.execute(delete(DeviceField).where(DeviceField.field_key == key)),
    ).rowcount
    session.delete(row)
    session.commit()
    return {"ok": True, "key": key, "removed_values": removed or 0}


@router.get("/settings")
def get_settings(session: Session = Depends(get_session)) -> dict[str, Any]:
    return {"settings": load_all(session)}


@router.put("/settings/{key}")
def put_setting(
    key: str, payload: SettingUpdate, session: Session = Depends(get_session)
) -> dict[str, Any]:
    cleaned = _validate_setting(key, payload.value)
    row = session.get(Setting, key)
    now = _now()
    if row is None:
        session.add(Setting(key=key, value=cleaned, updated_at=now))
    else:
        row.value = cleaned
        row.updated_at = now
    session.commit()
    return {"ok": True, "key": key, "value": cleaned}


@router.get("/presence")
def admin_presence(session: Session = Depends(get_session)) -> dict[str, Any]:
    state = session.get(PresenceState, 1)
    if state is None:
        return {
            "manual": None,
            "auto_status": "unknown",
            "auto_computed_at": 0,
            "privacy_mode": False,
        }
    return {
        "manual": {
            "status": state.manual_status,
            "note": state.manual_note,
            "until": state.manual_until,
        }
        if state.manual_status
        else None,
        "auto_status": state.auto_status,
        "auto_computed_at": state.auto_computed_at,
        "privacy_mode": state.privacy_mode,
    }


@router.put("/presence/manual")
def set_manual(payload: ManualStatus, session: Session = Depends(get_session)) -> dict[str, Any]:
    now = _now()
    state = ensure_state_row(session, now)
    state.manual_status = payload.status
    state.manual_note = _clean_text(payload.note, limit=80) if payload.note else None
    state.manual_until = payload.until
    session.commit()
    return {"ok": True}


@router.delete("/presence/manual")
def clear_manual(session: Session = Depends(get_session)) -> dict[str, Any]:
    state = ensure_state_row(session, _now())
    state.manual_status = None
    state.manual_note = None
    state.manual_until = None
    session.commit()
    return {"ok": True}


@router.post("/controls/privacy-mode")
def set_privacy_mode(
    payload: PrivacyMode, session: Session = Depends(get_session)
) -> dict[str, Any]:
    state = ensure_state_row(session, _now())
    state.privacy_mode = payload.enabled
    session.commit()
    return {"ok": True, "privacy_mode": state.privacy_mode}


@router.post("/controls/pause-reporting")
def pause_reporting(
    payload: PrivacyMode, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """一键停止 / 恢复所有上报（设备 enabled=false 时上报返回 403）。"""
    devices = session.scalars(select(Device)).all()
    for device in devices:
        device.enabled = not payload.enabled
    session.commit()
    return {"ok": True, "paused": payload.enabled, "devices": len(devices)}
