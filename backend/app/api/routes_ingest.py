"""设备上报接口（需设备 Token + 防重放头）。"""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import (
    DeviceContext,
    device_context,
    get_config,
    get_session,
    remember_nonce,
)
from app.config import Settings
from app.errors import forbidden
from app.ingest import service as ingest_service
from app.ingest.schemas import FieldsRequest, HeartbeatRequest, KeyboardCount, OfflineRequest
from app.settings_store import get_group

router = APIRouter(prefix="/api/v1/devices", tags=["devices"])


def _heartbeat_seconds(session: Session) -> int:
    group = get_group(session, "heartbeat")
    value = group.get("seconds", 30)
    return int(value) if isinstance(value, (int, float)) else 30


@router.post("/{device_id}/heartbeat")
def heartbeat(
    payload: HeartbeatRequest,
    request: Request,
    ctx: DeviceContext = Depends(device_context),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    result = ingest_service.record_heartbeat(session, ctx.device, payload, ctx.nonce, ctx.now)
    remember_nonce(request, ctx.device.id, ctx.nonce, ctx.now)
    result["next_heartbeat_seconds"] = _heartbeat_seconds(session)
    return result


@router.post("/{device_id}/fields", status_code=201)
def update_fields(
    payload: FieldsRequest,
    request: Request,
    ctx: DeviceContext = Depends(device_context),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    definitions = ingest_service.get_definitions(session)
    result = ingest_service.record_fields(
        session, ctx.device, definitions, payload, ctx.nonce, ctx.now
    )
    remember_nonce(request, ctx.device.id, ctx.nonce, ctx.now)
    return result


@router.post("/{device_id}/offline")
def declare_offline(
    payload: OfflineRequest,
    request: Request,
    ctx: DeviceContext = Depends(device_context),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    result = ingest_service.record_offline(session, ctx.device, payload, ctx.nonce, ctx.now)
    remember_nonce(request, ctx.device.id, ctx.nonce, ctx.now)
    return result


@router.post("/{device_id}/keyboard", status_code=201)
def keyboard_counts(
    payload: KeyboardCount,
    request: Request,
    ctx: DeviceContext = Depends(device_context),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_config),
) -> dict[str, object]:
    # 键盘通道默认关闭，由 settings.keyboard.enabled 控制（docs/11 §8）。
    keyboard_settings = get_group(session, "keyboard")
    if not keyboard_settings.get("enabled", False):
        raise forbidden("keyboard_disabled", "键盘统计未启用")
    window = keyboard_settings.get("window_seconds", 900)
    if isinstance(window, int) and payload.window_seconds > window * 4:
        raise forbidden("keyboard_window_invalid", "键盘统计窗口与服务端配置不符")
    definitions = ingest_service.get_definitions(session)
    result = ingest_service.record_keyboard(
        session, ctx.device, definitions, payload, ctx.nonce, ctx.now
    )
    remember_nonce(request, ctx.device.id, ctx.nonce, ctx.now)
    return result


@router.get("/{device_id}/server-time")
def server_time(
    device_id: str,
    ctx: DeviceContext = Depends(device_context),
) -> dict[str, object]:
    """供客户端做时钟校正（docs/06 §7）。"""
    return {"ok": True, "device_id": ctx.device.id, "server_time": int(time.time())}
