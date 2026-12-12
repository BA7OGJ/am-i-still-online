"""采集结果与采集器协议。

约定（docs/06 §3）：
- `value is None` 表示「无法获取」，由调用方决定是显式上报 unknown 还是跳过；
- **禁止**在失败时返回上一次的值冒充新值。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable

Quality = Literal["ok", "unavailable", "permission_denied", "error"]


@dataclass(frozen=True, slots=True)
class CollectResult:
    value: Any | None = None
    quality: Quality = "ok"
    reason: str | None = None

    @classmethod
    def ok(cls, value: Any) -> CollectResult:
        return cls(value=value, quality="ok")

    @classmethod
    def unavailable(cls, reason: str) -> CollectResult:
        return cls(value=None, quality="unavailable", reason=reason)

    @classmethod
    def permission_denied(cls, reason: str) -> CollectResult:
        return cls(value=None, quality="permission_denied", reason=reason)

    @classmethod
    def error(cls, reason: str) -> CollectResult:
        return cls(value=None, quality="error", reason=reason)

    @property
    def is_ok(self) -> bool:
        return self.quality == "ok" and self.value is not None


@runtime_checkable
class Collector(Protocol):
    """平台采集适配器统一接口。

    - `key`：上报到服务端的字段键（如 `cpu_percent`）；
    - `module`：配置里的开关名（如 `cpu`），决定是否启用；
    - `interval_seconds`：采集间隔（服务端还会按 min_interval 再校验）。
    """

    key: str
    module: str
    interval_seconds: int

    def collect(self) -> CollectResult: ...
