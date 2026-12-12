"""公开查询接口（无需鉴权，只输出白名单字段）。"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import time
from typing import Any

from fastapi import APIRouter, Depends, Header, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import client_ip, enforce_public_limit, get_session
from app.build_info import build_info
from app.presence.service import compute_presence
from app.privacy.serializer import build_public_payload, public_ui
from app.settings_store import get_group, get_public_options, get_status_labels, get_thresholds
from app.ua import parse_user_agent

router = APIRouter(
    prefix="/api/v1/public",
    tags=["public"],
    dependencies=[Depends(enforce_public_limit)],
)

CACHE_CONTROL = "public, max-age=5"


def _payload(session: Session, now: int) -> dict[str, Any]:
    snapshot = compute_presence(session, now)
    return build_public_payload(
        snapshot,
        profile=get_group(session, "profile"),
        labels=get_status_labels(session),
        options=get_public_options(session),
        now=now,
        thresholds=get_thresholds(session),
        theme=get_group(session, "theme"),
        page=get_group(session, "public_page"),
        rules=get_group(session, "status_rules"),
        ui=get_group(session, "ui"),
    )


def _json_response(body: str, etag: str) -> Response:
    return Response(
        content=body,
        media_type="application/json; charset=utf-8",
        headers={"Cache-Control": CACHE_CONTROL, "ETag": etag},
    )


@router.get("/presence")
def public_presence(
    session: Session = Depends(get_session),
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
) -> Response:
    now = int(time.time())
    body = json.dumps(_payload(session, now), ensure_ascii=False, separators=(",", ":"))
    etag = 'W/"' + hashlib.sha256(body.encode("utf-8")).hexdigest()[:32] + '"'
    if if_none_match is not None and if_none_match.strip() == etag:
        return Response(
            status_code=304, headers={"Cache-Control": CACHE_CONTROL, "ETag": etag}
        )
    return _json_response(body, etag)


@router.get("/devices")
def public_devices(
    session: Session = Depends(get_session),
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
) -> Response:
    now = int(time.time())
    payload = _payload(session, now)
    body = json.dumps(
        {
            "devices": payload.get("devices", []),
            "privacy_mode": payload.get("privacy_mode", False),
            "updated_at": payload.get("updated_at", now),
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    etag = 'W/"' + hashlib.sha256(body.encode("utf-8")).hexdigest()[:32] + '"'
    if if_none_match is not None and if_none_match.strip() == etag:
        return Response(
            status_code=304, headers={"Cache-Control": CACHE_CONTROL, "ETag": etag}
        )
    return _json_response(body, etag)

@router.get("/version")
def public_version() -> dict[str, Any]:
    """版本回报：部署后一眼确认线上跑的是哪一版 / 哪个提交。

    只含语义版本与构建标识，不含任何配置或密钥；源码直跑时 ``commit`` / ``built_at`` 可能为 null。
    """
    return {"ok": True, **build_info()}


def _resolved_client_ip(request: Request) -> str | None:
    """访客真实 IP：CF 头 → X-Forwarded-For 首段 → 直连地址；解析失败返回 None。"""
    candidates: list[str] = []
    cf = request.headers.get("cf-connecting-ip")
    if cf:
        candidates.append(cf.strip())
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        candidates.append(forwarded.split(",")[0].strip())
    candidates.append(client_ip(request))
    for candidate in candidates:
        if not candidate:
            continue
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            continue
    return None


@router.get("/whoami")
def public_whoami(request: Request, session: Session = Depends(get_session)) -> dict[str, Any]:
    """访客自己的连入信息（公开页「访客 IP 卡」用）。

    隐私边界：只返回**请求者自己**的 IP 与粗粒度 UA 分类；不做地理/运营商解析，
    不落库、不写日志、不缓存。``probe_url`` 是所有者可选配置的外部回显服务，
    由前端自行请求（后端不替访客访问第三方）。
    """
    ui = public_ui(get_group(session, "ui"))
    return {
        "ok": True,
        "ip": _resolved_client_ip(request),
        "device": parse_user_agent(request.headers.get("user-agent")),
        "probe_url": ui["visitor_card"]["probe_url"],
    }
