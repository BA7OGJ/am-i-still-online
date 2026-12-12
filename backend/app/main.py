"""FastAPI 应用装配。"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api import routes_admin, routes_health, routes_ingest, routes_public
from app.auth.ratelimit import SlidingWindowLimiter
from app.auth.replay import NonceCache
from app.config import Settings
from app.db.migrate import upgrade_to_head
from app.db.seed import seed_defaults
from app.db.session import create_all, make_engine, make_sessionmaker
from app.errors import ApiError, request_id_var
from app.logging_setup import configure_logging
from app.middleware import BodyLimitMiddleware, RequestContextMiddleware

logger = logging.getLogger("presence.app")


def _ensure_sqlite_dir(db_url: str) -> None:
    if not db_url.startswith("sqlite"):
        return
    path = db_url.split("///", 1)[-1]
    if path in {"", ":memory:"}:
        return
    parent = Path(path).expanduser().resolve().parent
    parent.mkdir(parents=True, exist_ok=True)


def _error_response(status_code: int, code: str, message: str, headers: Any = None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {"code": code, "message": message, "request_id": request_id_var.get()}
        },
        headers=headers,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        _ensure_sqlite_dir(settings.db_url)
        if settings.auto_migrate:
            upgrade_to_head(settings.db_url)
        engine = make_engine(settings.db_url)
        if not settings.auto_migrate:
            # 测试/临时环境：直接按模型建表。
            create_all(engine)
        session_factory = make_sessionmaker(engine)
        with session_factory() as session:
            seed_defaults(session)

        app.state.settings = settings
        app.state.engine = engine
        app.state.sessionmaker = session_factory
        app.state.limiter = SlidingWindowLimiter()
        app.state.nonce_cache = NonceCache()
        logger.info("presence server started db=%s", _mask_db_url(settings.db_url))
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(
        title="Personal Presence Dashboard",
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url=None,
        openapi_url="/openapi.json",
    )

    app.state.settings = settings
    app.state.limiter = SlidingWindowLimiter()
    app.state.nonce_cache = NonceCache()

    # 中间件：后添加的先执行（RequestContext 在最外层，保证 413 也有 request_id）。
    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(RequestContextMiddleware)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET"],
            allow_headers=["If-None-Match", "Content-Type", "Accept"],
            expose_headers=["ETag"],
            allow_credentials=False,
            max_age=600,
        )

    @app.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, exc.message, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # 只回传字段位置与原因，绝不回显请求值（可能含敏感内容）。
        errors = exc.errors()
        if errors:
            first = errors[0]
            location = ".".join(str(part) for part in first.get("loc", ()) if part != "body")
            message = f"字段 '{location}' 校验失败：{first.get('msg', 'invalid')}"
        else:  # pragma: no cover - 理论上不会发生
            message = "请求结构非法"
        return _error_response(422, "invalid_payload", message)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed", 413: "payload_too_large"}.get(
            exc.status_code, "http_error"
        )
        return _error_response(exc.status_code, code, str(exc.detail))

    @app.exception_handler(Exception)
    async def _unhandled(_request: Request, exc: Exception) -> JSONResponse:  # pragma: no cover
        logger.exception("unhandled error: %s", type(exc).__name__)
        return _error_response(500, "internal_error", "服务器内部错误")

    app.include_router(routes_health.router)
    app.include_router(routes_ingest.router)
    app.include_router(routes_public.router)
    app.include_router(routes_admin.router)
    return app


def _mask_db_url(db_url: str) -> str:
    """日志里不出现数据库密码。"""
    if "@" in db_url:
        head, tail = db_url.split("@", 1)
        return head.split("//", 1)[0] + "//***@" + tail
    return db_url


app = create_app()
