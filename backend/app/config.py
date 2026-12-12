"""运行配置。

原则：
- 只从环境变量读取，任何密钥（设备 Token、管理员 Token）都不落盘、不写日志。
- 所有阈值、文案等可热更新配置走数据库 `settings` 表，不在这里。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:  # pragma: no cover - 启动期配置错误
        raise ValueError(f"环境变量 {name} 必须是整数") from exc


def _env_list(name: str) -> tuple[str, ...]:
    raw = os.environ.get(name, "")
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@dataclass(frozen=True, slots=True)
class RateLimit:
    """滑动窗口限流参数：`seconds` 秒内最多 `times` 次。"""

    times: int
    seconds: int


@dataclass(frozen=True, slots=True)
class Settings:
    """应用级设置（进程启动时确定，不支持运行期热改）。"""

    db_url: str = "sqlite+pysqlite:///./data/presence.db"
    auto_migrate: bool = True
    admin_token: str | None = None
    cors_origins: tuple[str, ...] = ()
    max_body_bytes: int = 16 * 1024
    clock_skew_seconds: int = 120
    nonce_ttl_seconds: int = 60
    log_level: str = "info"
    ingest_limit: RateLimit = RateLimit(times=60, seconds=60)
    public_limit: RateLimit = RateLimit(times=120, seconds=60)

    @classmethod
    def from_env(cls) -> Settings:
        data_dir = Path(os.environ.get("PRESENCE_DATA_DIR", "./data")).expanduser()
        db_url = os.environ.get("PRESENCE_DB_URL")
        if db_url is None:
            db_url = f"sqlite+pysqlite:///{(data_dir / 'presence.db').as_posix()}"
        return cls(
            db_url=db_url,
            auto_migrate=_env_bool("PRESENCE_AUTO_MIGRATE", True),
            admin_token=os.environ.get("PRESENCE_ADMIN_TOKEN") or None,
            cors_origins=_env_list("PRESENCE_CORS_ORIGINS"),
            max_body_bytes=_env_int("PRESENCE_MAX_BODY_BYTES", 16 * 1024),
            clock_skew_seconds=_env_int("PRESENCE_CLOCK_SKEW_SECONDS", 120),
            nonce_ttl_seconds=_env_int("PRESENCE_NONCE_TTL_SECONDS", 60),
            log_level=os.environ.get("PRESENCE_LOG_LEVEL", "info").lower(),
            ingest_limit=RateLimit(
                times=_env_int("PRESENCE_INGEST_RATE_TIMES", 60),
                seconds=_env_int("PRESENCE_INGEST_RATE_SECONDS", 60),
            ),
            public_limit=RateLimit(
                times=_env_int("PRESENCE_PUBLIC_RATE_TIMES", 120),
                seconds=_env_int("PRESENCE_PUBLIC_RATE_SECONDS", 60),
            ),
        )
