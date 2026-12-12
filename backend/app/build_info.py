"""构建信息（版本 / 提交 / 构建时间）。

设计：
- 语义版本只有一个真源：`app/__init__.py::__version__`；
- 提交与构建时间由镜像构建期注入（`PRESENCE_BUILD_COMMIT` / `PRESENCE_BUILD_TIME`），
  源码直跑时可能为空 —— 此时接口返回 `null`，前端隐藏那一行，而不是编一个值。
"""

from __future__ import annotations

import os
from typing import Any

from app import __version__

APP_NAME = "presence"
API_VERSION = "v1"


def _env(name: str, *, limit: int = 64) -> str | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    # 只保留可见字符，避免把奇怪的东西回显到公开接口。
    cleaned = "".join(ch for ch in raw if 32 <= ord(ch) < 127)
    return cleaned[:limit] or None


def version() -> str:
    return __version__


def commit() -> str | None:
    return _env("PRESENCE_BUILD_COMMIT", limit=40)


def built_at() -> str | None:
    return _env("PRESENCE_BUILD_TIME", limit=40)


def build_info() -> dict[str, Any]:
    """给 `/api/v1/public/version` 用：只含版本与构建标识，不含任何配置或密钥。"""
    return {
        "name": APP_NAME,
        "version": version(),
        "api": API_VERSION,
        "commit": commit(),
        "built_at": built_at(),
    }
