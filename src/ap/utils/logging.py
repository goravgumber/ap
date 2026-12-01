"""Secret-safe logging setup for AP."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

_SECRET_PATTERNS = [
    re.compile(r'(Bearer\s+)[A-Za-z0-9._\-+/=]+', re.IGNORECASE),
    re.compile(r'("(?:access_token|refresh_token|id_token|client_secret)"\s*:\s*")[^"]+(")', re.IGNORECASE),
    re.compile(r'(GOCSPX-[A-Za-z0-9_-]{10,})'),
    re.compile(r'(ya29\.[A-Za-z0-9._\-]+)'),
    re.compile(r'(1//[A-Za-z0-9._\-]+)'),
]


def redact_secrets(text: str) -> str:
    """Redact OAuth tokens, client secrets, and bearer headers from text."""
    result = text
    for pat in _SECRET_PATTERNS:
        if pat.groups >= 2:
            result = pat.sub(r"\1[REDACTED]\2", result)
        elif pat.groups == 1:
            result = pat.sub("[REDACTED]", result)
        else:
            result = pat.sub("[REDACTED]", result)
    return result


class _SecretRedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_secrets(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_secrets(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


def configure_logging(log_file: Path, level: int = logging.INFO) -> logging.Logger:
    """Configure the `ap` logger with secret redaction and rotation."""
    logger = logging.getLogger("ap")
    logger.setLevel(level)
    if logger.handlers:
        return logger

    log_file.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        log_file,
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)
    handler.addFilter(_SecretRedactingFilter())
    logger.addHandler(handler)
    return logger


def get_logger(name: str = "ap") -> logging.Logger:
    """Return a child logger under `ap`."""
    return logging.getLogger(name if name.startswith("ap") else f"ap.{name}")
