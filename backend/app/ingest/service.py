"""上报写入逻辑：去重、字段校验、落库。"""

from __future__ import annotations

import time  # noqa: F401  (保留时间工具入口，供上层导入使用)
from collections.abc import Mapping
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.replay import record_ingest
from app.db.models import Device, DeviceField, FieldDefinition
from app.errors import conflict, unprocessable
from app.ingest.schemas import FieldsRequest, HeartbeatRequest, KeyboardCount, OfflineRequest
from app.ingest.values import FieldValueError, parse_value
from app.presence.service import store_auto_status

MAX_KEY_LEN = 48


def _claim_seq(session: Session, device_id: str, seq: int, nonce: str, now: int) -> None:
    """占用 (device_id, seq)；重复上报返回 409（客户端视为幂等成功）。"""
    record_ingest(session, device_id=device_id, seq=seq, nonce=nonce, now=now)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise conflict("duplicate_seq", "seq 已处理（幂等成功）") from exc


def _upsert_field(
    session: Session,
    device_id: str,
    key: str,
    *,
    value_text: str | None,
    value_num: float | None,
    quality: str,
    observed_at: int,
    now: int,
) -> None:
    row = session.get(DeviceField, (device_id, key))
    if row is None:
        row = DeviceField(
            device_id=device_id,
            field_key=key,
            value_text=value_text,
            value_num=value_num,
            observed_at=observed_at,
            received_at=now,
            quality=quality,
        )
        session.add(row)
        return
    row.value_text = value_text
    row.value_num = value_num
    row.observed_at = observed_at
    row.received_at = now
    row.quality = quality


def _commit(session: Session) -> None:
    try:
        session.commit()
    except IntegrityError as exc:  # pragma: no cover - 并发同 seq 的兜底
        session.rollback()
        raise conflict("duplicate_seq", "seq 已处理（幂等成功）") from exc


def _valid_key(key: str) -> bool:
    if not key or len(key) > MAX_KEY_LEN:
        return False
    return all(ch.isalnum() or ch == "_" for ch in key) and key[0].isalpha()


def record_heartbeat(
    session: Session, device: Device, payload: HeartbeatRequest, nonce: str, now: int
) -> dict[str, Any]:
    _claim_seq(session, device.id, payload.seq, nonce, now)
    device.last_seen_at = now
    device.offline_declared_at = None
    store_auto_status(session, now)
    _commit(session)
    return {"ok": True, "device_id": device.id, "server_time": now}


def record_fields(
    session: Session,
    device: Device,
    definitions: Mapping[str, FieldDefinition],
    payload: FieldsRequest,
    nonce: str,
    now: int,
) -> dict[str, Any]:
    observed_at = payload.observed_at or now
    if observed_at > now + 300:
        # 客户端时钟超前过多时不接受，避免「未来时间」污染新鲜度。
        observed_at = now

    accepted: list[str] = []
    rejected: list[str] = []
    parsed: list[tuple[str, FieldDefinition, Any]] = []

    # 先整包校验，任何类型/范围错误都拒绝整个请求（事务原子性）。
    for key, raw in payload.fields.items():
        if not _valid_key(key):
            rejected.append(key)
            continue
        definition = definitions.get(key)
        if definition is None or definition.privacy == "hidden":
            rejected.append(key)
            continue
        try:
            parsed.append((key, definition, parse_value(key, raw, definition, now=now)))
        except FieldValueError as exc:
            raise unprocessable(str(exc)) from exc

    _claim_seq(session, device.id, payload.seq, nonce, now)

    for key, _definition, value in parsed:
        _upsert_field(
            session,
            device.id,
            key,
            value_text=value.value_text,
            value_num=value.value_num,
            quality=value.quality,
            observed_at=observed_at,
            now=now,
        )
        accepted.append(key)

    device.last_seen_at = now
    device.offline_declared_at = None
    store_auto_status(session, now)
    _commit(session)
    return {
        "ok": True,
        "accepted_fields": accepted,
        "rejected_fields": rejected,
        "received_at": now,
    }


def record_offline(
    session: Session, device: Device, payload: OfflineRequest, nonce: str, now: int
) -> dict[str, Any]:
    _claim_seq(session, device.id, payload.seq, nonce, now)
    device.offline_declared_at = now
    store_auto_status(session, now)
    _commit(session)
    return {"ok": True, "device_id": device.id, "status": "offline"}


def record_keyboard(
    session: Session,
    device: Device,
    definitions: Mapping[str, FieldDefinition],
    payload: KeyboardCount,
    nonce: str,
    now: int,
) -> dict[str, Any]:
    _claim_seq(session, device.id, payload.seq, nonce, now)
    observed_at = now
    for key, value in payload.as_field_values().items():
        definition = definitions.get(key)
        if definition is None:  # pragma: no cover - 内置字段缺失属于部署错误
            continue
        parsed = parse_value(key, value, definition, now=now)
        _upsert_field(
            session,
            device.id,
            key,
            value_text=parsed.value_text,
            value_num=parsed.value_num,
            quality=parsed.quality,
            observed_at=observed_at,
            now=now,
        )
    device.last_seen_at = now
    device.offline_declared_at = None
    store_auto_status(session, now)
    _commit(session)
    return {"ok": True, "accepted_fields": sorted(payload.as_field_values()), "received_at": now}


def get_definitions(session: Session) -> dict[str, FieldDefinition]:
    return {row.key: row for row in session.scalars(select(FieldDefinition)).all()}
