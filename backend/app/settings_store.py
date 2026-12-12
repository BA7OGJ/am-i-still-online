"""设置读取：数据库 `settings` 表 + 代码内置默认值合并。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Setting
from app.db.seed import DEFAULT_SETTINGS


def _merge(default: dict[str, Any], override: Any) -> dict[str, Any]:
    if not isinstance(override, dict):
        return dict(default)
    merged = dict(default)
    merged.update(override)
    return merged


def load_all(session: Session) -> dict[str, Any]:
    """返回合并后的完整设置（未知键原样返回）。"""
    merged: dict[str, Any] = dict(DEFAULT_SETTINGS)
    for row in session.scalars(select(Setting)).all():
        default = DEFAULT_SETTINGS.get(row.key)
        merged[row.key] = (
            _merge(default, row.value) if isinstance(default, dict) else row.value
        )
    return merged


def get_group(session: Session, key: str) -> dict[str, Any]:
    default = DEFAULT_SETTINGS.get(key, {})
    row = session.get(Setting, key)
    value = row.value if row is not None else default
    return _merge(default, value) if isinstance(default, dict) else {}


def get_status_labels(session: Session) -> dict[str, str]:
    return {str(k): str(v) for k, v in get_group(session, "status_labels").items()}


def get_thresholds(session: Session) -> dict[str, int]:
    raw = get_group(session, "thresholds")
    result: dict[str, int] = {}
    for key, value in raw.items():
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            result[key] = int(value)
    return result


def get_public_options(session: Session) -> dict[str, bool]:
    raw = get_group(session, "public_options")
    return {str(k): bool(v) for k, v in raw.items()}
