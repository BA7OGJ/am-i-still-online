"""总体状态装配：从数据库读快照，交给 analysis 引擎计算。

读路径不做任何写入；写路径（上报成功后）用 `store_auto_status` 记录自动结论，
供阶段 4 管理后台展示。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis import engine
from app.db.models import Device, DeviceField, FieldDefinition, PresenceState
from app.ingest.values import decode_value
from app.settings_store import get_status_labels, get_thresholds


@dataclass
class PresenceSnapshot:
    """一次公开读取所需的全部信息。"""

    devices: list[engine.DeviceSnapshot]
    states: dict[str, str]
    level: str
    auto_level: str
    contact_hint: str
    contact_tone: str
    manual: dict[str, Any] | None
    computed_at: int
    updated_at: int
    privacy_mode: bool
    definitions: dict[str, FieldDefinition] = field(default_factory=dict)


def ensure_state_row(session: Session, now: int) -> PresenceState:
    state = session.get(PresenceState, 1)
    if state is None:
        state = PresenceState(
            id=1,
            manual_status=None,
            manual_note=None,
            manual_until=None,
            auto_status="unknown",
            auto_computed_at=now,
            privacy_mode=False,
        )
        session.add(state)
        session.flush()
    return state


def load_definitions(session: Session) -> dict[str, FieldDefinition]:
    return {row.key: row for row in session.scalars(select(FieldDefinition)).all()}


def load_snapshots(
    session: Session,
    now: int,
    thresholds: dict[str, int],
    definitions: dict[str, FieldDefinition] | None = None,
) -> list[engine.DeviceSnapshot]:
    """装载设备与其字段（含私有字段：判定需要，序列化阶段再过滤）。"""
    definitions = definitions if definitions is not None else load_definitions(session)
    default_ttl = thresholds.get("field_default_ttl_seconds", 120)
    devices = session.scalars(select(Device).order_by(Device.sort_order, Device.id)).all()
    fields_by_device: dict[str, dict[str, engine.FieldState]] = {}
    if devices:
        rows = session.scalars(
            select(DeviceField).where(DeviceField.device_id.in_([d.id for d in devices]))
        ).all()
        for row in rows:
            definition = definitions.get(row.field_key)
            if definition is None:
                continue
            fields_by_device.setdefault(row.device_id, {})[row.field_key] = engine.FieldState(
                key=row.field_key,
                value=decode_value(definition, row.value_text, row.value_num),
                observed_at=row.observed_at,
                quality=row.quality,
                ttl=definition.ttl_seconds or default_ttl,
            )
    snapshots: list[engine.DeviceSnapshot] = []
    for device in devices:
        snapshots.append(
            engine.DeviceSnapshot(
                id=device.id,
                display_name=device.display_name,
                kind=device.kind,
                platform=device.platform,
                sort_order=device.sort_order,
                last_seen_at=device.last_seen_at,
                offline_declared_at=device.offline_declared_at,
                fields=fields_by_device.get(device.id, {}),
                visible_public=device.visible_public,
                enabled=device.enabled,
            )
        )
    return snapshots


def compute_presence(session: Session, now: int | None = None) -> PresenceSnapshot:
    now = int(time.time()) if now is None else now
    thresholds = get_thresholds(session)
    labels = get_status_labels(session)
    definitions = load_definitions(session)
    devices = load_snapshots(session, now, thresholds, definitions)
    state_row = session.get(PresenceState, 1)
    privacy_mode = bool(state_row.privacy_mode) if state_row is not None else False

    # 公开页只显示 visible_public 的设备；enabled=false 的设备仍可展示（但无上报会自然过期）。
    public_devices = [d for d in devices if d.visible_public]
    states = {d.id: engine.device_state(d, now, thresholds) for d in public_devices}
    kinds = {d.id: d.kind for d in public_devices}
    auto_level = engine.overall_level(states, kinds)

    manual: dict[str, Any] | None = None
    level = auto_level
    tone = "none"
    hint = ""
    if state_row is not None and engine.manual_is_active(
        state_row.manual_status, state_row.manual_until, now
    ):
        status = state_row.manual_status or ""
        manual = {
            "status": status,
            "label": labels.get(f"manual.{status}", status),
            "note": state_row.manual_note,
            "until": state_row.manual_until,
        }
        level = engine.MANUAL_LEVELS.get(status, "no_clear_activity")
        tone = engine.MANUAL_TONES.get(status, "none")
        note = state_row.manual_note.strip() if state_row.manual_note else ""
        hint = note or labels.get(f"contact.manual_{status}", "状态已更新")
    else:
        hint, tone = engine.contact_hint(auto_level, states, kinds, labels)

    updated_candidates = [d.last_seen_at for d in public_devices if d.last_seen_at is not None]
    computed_at = state_row.auto_computed_at if state_row is not None else 0
    updated_at = max([now if not updated_candidates else max(updated_candidates), computed_at])

    return PresenceSnapshot(
        devices=public_devices,
        states=states,
        level=level,
        auto_level=auto_level,
        contact_hint=hint,
        contact_tone=tone,
        manual=manual,
        computed_at=computed_at,
        updated_at=updated_at,
        privacy_mode=privacy_mode,
        definitions=definitions,
    )


def store_auto_status(session: Session, now: int | None = None) -> str:
    """写路径：记录自动结论，供后台查看（不影响公开读取的实时计算）。"""
    now = int(time.time()) if now is None else now
    snapshot = compute_presence(session, now)
    state_row = ensure_state_row(session, now)
    state_row.auto_status = snapshot.auto_level
    state_row.auto_computed_at = now
    return snapshot.auto_level
