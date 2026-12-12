"""FastAPI 依赖：会话、配置、限流、设备鉴权。"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.auth.ratelimit import SlidingWindowLimiter
from app.auth.replay import NonceCache, check_replay
from app.auth.tokens import authenticate_device
from app.config import Settings
from app.db.models import Device, DeviceToken
from app.errors import too_many_requests


def get_session(request: Request) -> Iterator[Session]:
    session_factory = request.app.state.sessionmaker
    session: Session = session_factory()
    try:
        yield session
    finally:
        session.close()


def get_config(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_limiter(request: Request) -> SlidingWindowLimiter:
    limiter: SlidingWindowLimiter = request.app.state.limiter
    return limiter


def get_nonce_cache(request: Request) -> NonceCache:
    cache: NonceCache = request.app.state.nonce_cache
    return cache


def client_ip(request: Request) -> str:
    return request.client.host if request.client is not None else "unknown"


def enforce_public_limit(request: Request) -> None:
    settings = get_config(request)
    limiter = get_limiter(request)
    allowed, retry_after = limiter.hit(f"public:{client_ip(request)}", settings.public_limit)
    if not allowed:
        raise too_many_requests(retry_after=retry_after)


@dataclass(slots=True)
class DeviceContext:
    device: Device
    token: DeviceToken
    now: int
    nonce: str


def device_context(
    device_id: str,
    request: Request,
    session: Session = Depends(get_session),
    authorization: str | None = Header(default=None),
    x_timestamp: str | None = Header(default=None, alias="X-Timestamp"),
    x_nonce: str | None = Header(default=None, alias="X-Nonce"),
) -> DeviceContext:
    """设备上报的统一前置校验：限流 → Token → 时间戳/nonce。"""
    settings = get_config(request)
    limiter = get_limiter(request)
    allowed, retry_after = limiter.hit(f"ingest:{device_id}", settings.ingest_limit)
    if not allowed:
        raise too_many_requests(retry_after=retry_after)

    import time

    now = int(time.time())
    device, token = authenticate_device(session, authorization, device_id, now=now)
    nonce = check_replay(
        session,
        device_id=device.id,
        timestamp_header=x_timestamp,
        nonce_header=x_nonce,
        cache=get_nonce_cache(request),
        clock_skew_seconds=settings.clock_skew_seconds,
        nonce_ttl_seconds=settings.nonce_ttl_seconds,
        now=now,
    )
    return DeviceContext(device=device, token=token, now=now, nonce=nonce)


def remember_nonce(request: Request, device_id: str, nonce: str, now: int) -> None:
    """上报成功后登记 nonce，防止同 nonce 的再次请求通过。"""
    get_nonce_cache(request).remember(device_id, nonce, float(now))
