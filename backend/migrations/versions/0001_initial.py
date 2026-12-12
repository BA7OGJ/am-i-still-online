"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-11

按 docs/04-data-model.md 建立核心表。
本文件一旦发布（阶段 3 之后）**不得修改**，结构变更请新增 revision。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "devices",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("slug", sa.String(length=64), nullable=False, unique=True),
        sa.Column("display_name", sa.String(length=80), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("visible_public", sa.Boolean(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("last_seen_at", sa.Integer(), nullable=True),
        sa.Column("offline_declared_at", sa.Integer(), nullable=True),
    )

    op.create_table(
        "device_tokens",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column(
            "device_id",
            sa.String(length=32),
            sa.ForeignKey("devices.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("prefix", sa.String(length=8), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.Integer(), nullable=True),
        sa.Column("revoked_at", sa.Integer(), nullable=True),
        sa.Column("last_used_at", sa.Integer(), nullable=True),
    )
    op.create_index("ix_device_tokens_device", "device_tokens", ["device_id"])

    op.create_table(
        "field_definitions",
        sa.Column("key", sa.String(length=48), primary_key=True),
        sa.Column("label", sa.String(length=64), nullable=False),
        sa.Column("value_type", sa.String(length=16), nullable=False),
        sa.Column("unit", sa.String(length=16), nullable=True),
        sa.Column("icon", sa.String(length=32), nullable=True),
        sa.Column("privacy", sa.String(length=8), nullable=False),
        sa.Column("enum_values", sa.JSON(), nullable=True),
        sa.Column("ttl_seconds", sa.Integer(), nullable=False),
        sa.Column("min_interval_seconds", sa.Integer(), nullable=False),
        sa.Column("format_rule", sa.String(length=32), nullable=True),
        sa.Column("builtin", sa.Boolean(), nullable=False),
    )

    op.create_table(
        "device_fields",
        sa.Column(
            "device_id",
            sa.String(length=32),
            sa.ForeignKey("devices.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("field_key", sa.String(length=48), primary_key=True),
        sa.Column("value_text", sa.Text(), nullable=True),
        sa.Column("value_num", sa.Float(), nullable=True),
        sa.Column("observed_at", sa.Integer(), nullable=False),
        sa.Column("received_at", sa.Integer(), nullable=False),
        sa.Column("quality", sa.String(length=16), nullable=False),
    )
    op.create_index("ix_device_fields_key", "device_fields", ["field_key"])

    op.create_table(
        "presence_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("manual_status", sa.String(length=24), nullable=True),
        sa.Column("manual_note", sa.String(length=80), nullable=True),
        sa.Column("manual_until", sa.Integer(), nullable=True),
        sa.Column("auto_status", sa.String(length=24), nullable=False),
        sa.Column("auto_computed_at", sa.Integer(), nullable=False),
        sa.Column("privacy_mode", sa.Boolean(), nullable=False),
    )

    op.create_table(
        "activity_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("device_id", sa.String(length=32), nullable=True),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("category", sa.String(length=24), nullable=True),
        sa.Column("label", sa.String(length=120), nullable=True),
        sa.Column("occurred_at", sa.Integer(), nullable=False),
    )
    op.create_index("ix_activity_events_occurred", "activity_events", ["occurred_at"])
    op.create_index(
        "ix_activity_events_device_occurred", "activity_events", ["device_id", "occurred_at"]
    )

    op.create_table(
        "ingest_log",
        sa.Column("device_id", sa.String(length=32), primary_key=True),
        sa.Column("seq", sa.BigInteger(), primary_key=True),
        sa.Column("nonce", sa.String(length=48), nullable=False),
        sa.Column("received_at", sa.Integer(), nullable=False),
    )
    op.create_index("ix_ingest_log_nonce", "ingest_log", ["nonce"])
    op.create_index("ix_ingest_log_received", "ingest_log", ["received_at"])

    op.create_table(
        "settings",
        sa.Column("key", sa.String(length=48), primary_key=True),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("settings")
    op.drop_index("ix_ingest_log_received", table_name="ingest_log")
    op.drop_index("ix_ingest_log_nonce", table_name="ingest_log")
    op.drop_table("ingest_log")
    op.drop_index("ix_activity_events_device_occurred", table_name="activity_events")
    op.drop_index("ix_activity_events_occurred", table_name="activity_events")
    op.drop_table("activity_events")
    op.drop_table("presence_state")
    op.drop_index("ix_device_fields_key", table_name="device_fields")
    op.drop_table("device_fields")
    op.drop_table("field_definitions")
    op.drop_index("ix_device_tokens_device", table_name="device_tokens")
    op.drop_table("device_tokens")
    op.drop_table("devices")
