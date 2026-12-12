"""数据库模型（对齐 docs/04-data-model.md）。

约定：
- 时间统一 Unix 秒（整数）。
- 不存任何原始敏感数据（窗口标题、路径、URL、SSID）。
- `device_fields` 只保留每设备每字段的最新值。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="other")
    platform: Mapped[str] = mapped_column(String(16), nullable=False, default="other")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    visible_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[int] = mapped_column(Integer, nullable=False)
    last_seen_at: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 客户端主动声明离线时写入；收到心跳后清空。
    offline_declared_at: Mapped[int | None] = mapped_column(Integer, nullable=True)


class DeviceToken(Base):
    __tablename__ = "device_tokens"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    device_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )
    # 只存 SHA-256 十六进制摘要，明文只在创建时返回一次。
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    prefix: Mapped[str] = mapped_column(String(8), nullable=False)
    created_at: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[int | None] = mapped_column(Integer, nullable=True)
    revoked_at: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_used_at: Mapped[int | None] = mapped_column(Integer, nullable=True)

    __table_args__ = (Index("ix_device_tokens_device", "device_id"),)


class FieldDefinition(Base):
    __tablename__ = "field_definitions"

    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    label: Mapped[str] = mapped_column(String(64), nullable=False)
    value_type: Mapped[str] = mapped_column(String(16), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(16), nullable=True)
    icon: Mapped[str | None] = mapped_column(String(32), nullable=True)
    privacy: Mapped[str] = mapped_column(String(8), nullable=False, default="private")
    enum_values: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    ttl_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    min_interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    format_rule: Mapped[str | None] = mapped_column(String(32), nullable=True)
    builtin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class DeviceField(Base):
    __tablename__ = "device_fields"

    device_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True
    )
    field_key: Mapped[str] = mapped_column(String(48), primary_key=True)
    value_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    value_num: Mapped[float | None] = mapped_column(Float, nullable=True)
    observed_at: Mapped[int] = mapped_column(Integer, nullable=False)
    received_at: Mapped[int] = mapped_column(Integer, nullable=False)
    quality: Mapped[str] = mapped_column(String(16), nullable=False, default="ok")

    __table_args__ = (Index("ix_device_fields_key", "field_key"),)


class PresenceState(Base):
    __tablename__ = "presence_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    manual_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    manual_note: Mapped[str | None] = mapped_column(String(80), nullable=True)
    manual_until: Mapped[int | None] = mapped_column(Integer, nullable=True)
    auto_status: Mapped[str] = mapped_column(String(24), nullable=False, default="unknown")
    auto_computed_at: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    privacy_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class ActivityEvent(Base):
    __tablename__ = "activity_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    category: Mapped[str | None] = mapped_column(String(24), nullable=True)
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    occurred_at: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        Index("ix_activity_events_occurred", "occurred_at"),
        Index("ix_activity_events_device_occurred", "device_id", "occurred_at"),
    )


class IngestLog(Base):
    __tablename__ = "ingest_log"

    device_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    # seq 由客户端持久化递增，服务端按 (device_id, seq) 去重。
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    nonce: Mapped[str] = mapped_column(String(48), nullable=False)
    received_at: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        Index("ix_ingest_log_nonce", "nonce"),
        Index("ix_ingest_log_received", "received_at"),
    )


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[int] = mapped_column(Integer, nullable=False)
