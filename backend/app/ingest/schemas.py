"""上报接口的严格 schema（`extra=forbid`：任何多余字段都 422）。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

_STRICT = ConfigDict(extra="forbid")


class HeartbeatRequest(BaseModel):
    model_config = _STRICT

    seq: int = Field(ge=0, le=2**62)
    observed_at: int | None = Field(default=None, ge=0)
    client_version: str | None = Field(default=None, max_length=32)


class OfflineRequest(BaseModel):
    model_config = _STRICT

    seq: int = Field(ge=0, le=2**62)
    reason: Literal["shutdown", "suspend", "logout", "network", "manual"] = "shutdown"


class FieldsRequest(BaseModel):
    model_config = _STRICT

    seq: int = Field(ge=0, le=2**62)
    observed_at: int | None = Field(default=None, ge=0)
    fields: dict[str, Any] = Field(default_factory=dict, max_length=64)


class KeyboardCount(BaseModel):
    """键盘子通道：schema 中**不存在**任何可承载字符的字段。"""

    model_config = _STRICT

    seq: int = Field(ge=0, le=2**62)
    window_seconds: int = Field(ge=60, le=3600)
    total_in_window: int = Field(ge=0, le=10_000_000)
    last_1m: int = Field(ge=0, le=100_000)
    last_5m: int = Field(ge=0, le=500_000)
    last_15m: int = Field(ge=0, le=1_500_000)
    last_activity_at: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _check_ordering(self) -> KeyboardCount:
        if not (self.last_1m <= self.last_5m <= self.last_15m):
            raise ValueError("键盘计数必须满足 last_1m <= last_5m <= last_15m")
        if self.last_15m > self.total_in_window:
            raise ValueError("键盘计数必须满足 last_15m <= total_in_window")
        return self

    def as_field_values(self) -> dict[str, int | None]:
        return {
            "keyboard_total_in_window": self.total_in_window,
            "keyboard_last_1m": self.last_1m,
            "keyboard_last_5m": self.last_5m,
            "keyboard_last_15m": self.last_15m,
            "keyboard_last_activity_at": self.last_activity_at,
        }
