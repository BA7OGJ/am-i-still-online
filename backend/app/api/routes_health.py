"""健康检查。`/healthz` 只证明进程存活，`/readyz` 检查数据库可用。

两者都带上语义版本：容器健康检查与运维探活时能顺便确认「跑的是哪一版」。
`commit` 这类构建标识只在 `/api/v1/public/version` 暴露，健康检查保持最小。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.build_info import version

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": version()}


@router.get("/readyz")
def readyz(response: Response, session: Session = Depends(get_session)) -> dict[str, str]:
    try:
        session.execute(text("SELECT 1"))
    except Exception:
        response.status_code = 503
        return {"status": "unavailable", "db": "error", "version": version()}
    return {"status": "ok", "db": "ok", "version": version()}
