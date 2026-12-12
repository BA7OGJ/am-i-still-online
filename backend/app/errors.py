"""统一错误结构。

响应体形如：{"error": {"code": "...", "message": "...", "request_id": "..."}}
错误消息中**不得**出现 Token、密码或字段原值，只允许出现字段键与原因。
"""

from __future__ import annotations

import contextvars

# 请求级 request_id，供日志与错误响应共享。
request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")


class ApiError(Exception):
    """业务错误，由全局处理器转换为统一 JSON 结构。"""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers or {}


def bad_request(message: str) -> ApiError:
    return ApiError(400, "invalid_request", message)


def unauthorized(code: str = "invalid_token", message: str = "Token 缺失或无效") -> ApiError:
    return ApiError(401, code, message)


def forbidden(code: str = "forbidden", message: str = "无权执行该操作") -> ApiError:
    return ApiError(403, code, message)


def not_found(message: str = "资源不存在") -> ApiError:
    return ApiError(404, "not_found", message)


def conflict(code: str = "conflict", message: str = "资源冲突") -> ApiError:
    return ApiError(409, code, message)


def payload_too_large(message: str = "请求体超过上限") -> ApiError:
    return ApiError(413, "payload_too_large", message)


def unprocessable(message: str) -> ApiError:
    return ApiError(422, "invalid_payload", message)


def too_many_requests(message: str = "请求过于频繁", retry_after: int = 1) -> ApiError:
    return ApiError(429, "rate_limited", message, {"Retry-After": str(retry_after)})


def service_unavailable(message: str = "服务暂不可用") -> ApiError:
    return ApiError(503, "unavailable", message)
