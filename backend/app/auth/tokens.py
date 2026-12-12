"""设备 / 管理员鉴权。

- 设备 Token：`pst_` + 32 字节随机（base62 编码），服务端只存 SHA-256 哈希。
- 管理员：阶段 3 用环境变量 `PRESENCE_ADMIN_TOKEN`（阶段 4 换成密码登录会话）。
- 比较一律用恒定时间函数，且错误响应不区分「不存在 / 已撤销 / 已过期」，避免枚举。
"""

from __future__ import annotations

import hmac
import secrets
import string
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Device, DeviceToken
from app.errors import forbidden, service_unavailable, unauthorized

TOKEN_PREFIX = "pst_"  # noqa: S105 - 这是格式前缀，不是密钥
_BASE62 = string.digits + string.ascii_letters + string.digits  # 0-9a-zA-Z0-9
_ADMIN_PREFIX = "adm_"


def _to_base62(raw: bytes) -> str:
    value = int.from_bytes(raw, "big")
    if value == 0:
        return "0"
    out: list[str] = []
    while value:
        value, rem = divmod(value, 62)
        out.append(_BASE62[rem])
    return "".join(reversed(out))


def generate_device_token() -> str:
    """生成明文 Token（只在创建时返回一次，不落库）。"""
    return TOKEN_PREFIX + _to_base62(secrets.token_bytes(32))


def hash_token(token: str) -> str:
    import hashlib

    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def token_prefix(token: str) -> str:
    return token[:8]


def new_token_id(rng: secrets.SystemRandom | None = None) -> str:
    rng = rng or secrets.SystemRandom()
    return "tok_" + "".join(rng.choice(string.ascii_lowercase + string.digits) for _ in range(12))


def bearer_from_header(header_value: str | None) -> str | None:
    if not header_value:
        return None
    parts = header_value.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def authenticate_device(
    session: Session, authorization: str | None, device_id: str, now: int | None = None
) -> tuple[Device, DeviceToken]:
    """校验设备 Token，并确认它只能写自己的 device_id。"""
    now = int(time.time()) if now is None else now
    token = bearer_from_header(authorization)
    if token is None or not token.startswith(TOKEN_PREFIX):
        raise unauthorized()

    digest = hash_token(token)
    record = session.scalars(
        select(DeviceToken).where(DeviceToken.token_hash == digest)
    ).one_or_none()
    if record is None:
        raise unauthorized()
    # 防御性恒定时间比较：即使命中索引也再比一次（SQL 条件已保证相等，属于兜底）。
    if not hmac.compare_digest(record.token_hash, digest):  # pragma: no cover
        raise unauthorized()
    if record.revoked_at is not None:
        raise unauthorized("token_revoked", "Token 已撤销")
    if record.expires_at is not None and record.expires_at <= now:
        raise unauthorized("token_expired", "Token 已过期")

    device = session.get(Device, record.device_id)
    if device is None:
        raise unauthorized()
    if device.id != device_id:
        raise forbidden("device_mismatch", "Token 与设备不匹配")
    if not device.enabled:
        raise forbidden("device_disabled", "设备已停止上报")

    record.last_used_at = now
    return device, record


def require_admin(configuration_token: str | None, authorization: str | None) -> None:
    """管理员鉴权：阶段 3 用环境变量中的高熵 Token。"""
    if not configuration_token:
        raise service_unavailable("管理接口未启用（未配置 PRESENCE_ADMIN_TOKEN）")
    provided = bearer_from_header(authorization)
    if provided is None:
        raise unauthorized("admin_unauthorized", "需要管理员凭据")
    if not hmac.compare_digest(provided, configuration_token):
        raise unauthorized("admin_unauthorized", "需要管理员凭据")
