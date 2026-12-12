"""公开查询接口（无需鉴权，只输出白名单字段）。"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.orm import Session

from app.api.deps import enforce_public_limit, get_session
from app.presence.service import compute_presence
from app.privacy.serializer import build_public_payload
from app.settings_store import get_group, get_public_options, get_status_labels, get_thresholds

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
