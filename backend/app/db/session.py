"""引擎、会话与依赖注入。"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import Base


def make_engine(db_url: str) -> Engine:
    """创建引擎；SQLite 需要额外 pragma（外键、WAL、跨线程）。"""
    connect_args: dict[str, Any] = {}
    if db_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    engine = create_engine(db_url, connect_args=connect_args, future=True)

    if db_url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection: Any, _record: Any) -> None:  # pragma: no cover
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.close()

    return engine


def make_sessionmaker(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


def get_session(_request: Any = None) -> Iterator[Session]:
    """依赖占位；真实实现在 app.main 中通过 app.state 覆盖（见 `deps.py`）。"""
    raise RuntimeError("get_session 需由应用装配阶段注入")  # pragma: no cover


def create_all(engine: Engine) -> None:
    """测试用：直接用模型建表（生产走 Alembic）。"""
    Base.metadata.create_all(engine)
