"""日志：按级别输出，并对可能出现的 Token 做兜底脱敏。"""

from __future__ import annotations

import logging
import re

_TOKEN_PATTERN = re.compile(r"(pst_[A-Za-z0-9]{6,}|Bearer\s+[A-Za-z0-9._-]+)")


class RedactFilter(logging.Filter):
    """即使某处误打了 Token，也给替换掉。"""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        redacted = _TOKEN_PATTERN.sub("***", message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def configure_logging(level: str = "info", logger_name: str = "presence") -> logging.Logger:
    numeric = {
        "debug": logging.DEBUG,
        "info": logging.INFO,
        "warning": logging.WARNING,
        "warn": logging.WARNING,
        "error": logging.ERROR,
    }.get(level.lower(), logging.INFO)

    logger = logging.getLogger(logger_name)
    logger.setLevel(numeric)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s", "%H:%M:%S")
        )
        handler.addFilter(RedactFilter())
        logger.addHandler(handler)
    logger.propagate = False
    return logger
