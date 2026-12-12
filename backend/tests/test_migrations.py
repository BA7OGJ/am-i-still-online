"""Alembic 迁移测试：迁移结果必须与 ORM 模型一致。"""

from __future__ import annotations

import uuid
from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.migrate import upgrade_to_head
from app.db.seed import seed_defaults

DATA_DIR = Path(__file__).resolve().parents[1] / ".pytest_data"


def _db_url() -> str:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / f"migrate-{uuid.uuid4().hex}.db"
    return f"sqlite+pysqlite:///{path.as_posix()}"


def test_upgrade_creates_all_tables() -> None:
    url = _db_url()
    upgrade_to_head(url)

    engine = create_engine(url)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names()) - {"alembic_version"}
    assert tables == set(Base.metadata.tables)
    engine.dispose()


def test_upgrade_is_idempotent() -> None:
    url = _db_url()
    upgrade_to_head(url)
    upgrade_to_head(url)  # 重复执行应无副作用

    engine = create_engine(url)
    with Session(engine) as session:
        seed_defaults(session)
        seed_defaults(session)
    engine.dispose()


def test_seeded_fields_include_privacy_defaults() -> None:
    from sqlalchemy import select

    from app.db.models import FieldDefinition

    url = _db_url()
    upgrade_to_head(url)
    engine = create_engine(url)
    with Session(engine) as session:
        seed_defaults(session)
        rows = session.scalars(select(FieldDefinition)).all()
        keys = {row.key for row in rows}
        assert "foreground" in keys
        assert "keyboard_last_1m" in keys
        by_key = {row.key: row for row in rows}
        assert by_key["keyboard_last_1m"].privacy == "public"
        assert by_key["keyboard_last_5m"].privacy == "private"
        assert by_key["last_user_input_at"].privacy == "private"
        assert all(row.builtin for row in rows)
    engine.dispose()
