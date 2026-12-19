"""Structured logging with a redaction filter.

Every log record passes through :class:`RedactionFilter` before it is rendered.
The filter masks values whose field name looks sensitive and scrubs
credential-shaped substrings from free text, so a stray ``logger.info(f"...")``
cannot leak a token, a password, a session id or resume text.

Logs are JSON lines on stdout so they are parseable by the platform and by the
worker container without extra configuration.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

from app.core.config import Settings

REDACTED: str = "***REDACTED***"

# Field names whose values are never written to a log record.
_SENSITIVE_FIELD_PATTERN = re.compile(
    r"(pass(word|wd|phrase)?|secret|token|api[_-]?key|authorization|cookie|"
    r"credential|session[_-]?id|private[_-]?key|resume[_-]?(text|content)|"
    r"answer|email|phone|signature)",
    re.IGNORECASE,
)

# Credential-shaped substrings inside otherwise innocuous text.
_SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}"),
    re.compile(r"\bAKIA[0-9A-Z]{12,}"),
    re.compile(r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key)\b\s*[=:]\s*\S+"),
    re.compile(r"-----BEGIN [A-Z ]+-----"),
    re.compile(r"(?i)\b(postgresql(\+\w+)?|postgres)://[^\s\"']+"),
)

# Attributes that belong to logging itself and must not be treated as extra data.
_RESERVED_RECORD_ATTRS: frozenset[str] = frozenset(
    {
        *logging.LogRecord("", logging.INFO, "", 0, "", (), None).__dict__.keys(),
        "message",
        "asctime",
        "taskName",
    }
)

_MAX_FIELD_CHARS = 512
_MAX_EXCEPTION_CHARS = 4000


def redact_text(value: str) -> str:
    """Mask credential-shaped substrings in free text."""
    redacted = value
    for pattern in _SECRET_VALUE_PATTERNS:
        redacted = pattern.sub(REDACTED, redacted)
    return redacted


def _redact_value(key: str, value: Any) -> Any:
    """Redact one extra field, by key name and by content."""
    if _SENSITIVE_FIELD_PATTERN.search(key):
        return REDACTED
    if isinstance(value, str):
        cleaned = redact_text(value)
        if len(cleaned) <= _MAX_FIELD_CHARS:
            return cleaned
        return cleaned[:_MAX_FIELD_CHARS] + "...[truncated]"
    if isinstance(value, int | float | bool) or value is None:
        return value
    if isinstance(value, list | tuple | set):
        return [_redact_value(key, item) for item in list(value)[:50]]
    if isinstance(value, dict):
        return {str(k): _redact_value(str(k), v) for k, v in list(value.items())[:50]}
    return redact_text(str(value))[:_MAX_FIELD_CHARS]


class RedactionFilter(logging.Filter):
    """Scrub a :class:`logging.LogRecord` in place before it is emitted."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        record.msg = redact_text(message)
        record.args = None

        for key, value in list(record.__dict__.items()):
            if key in _RESERVED_RECORD_ATTRS:
                continue
            record.__dict__[key] = _redact_value(key, value)
        return True


class JsonFormatter(logging.Formatter):
    """Render a log record as a single JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
        }
        for key, value in record.__dict__.items():
            if key in _RESERVED_RECORD_ATTRS or key.startswith("_"):
                continue
            payload[key] = value

        if record.exc_info and record.exc_info[0] is not None:
            formatted = self.formatException(record.exc_info)
            payload["exception"] = redact_text(formatted)[:_MAX_EXCEPTION_CHARS]

        return json.dumps(payload, ensure_ascii=True, default=str)


def configure_logging(settings: Settings) -> None:
    """Install the JSON handler, redaction filter and level on the root logger.

    Idempotent: calling it twice does not duplicate handlers. Chatty third-party
    loggers are raised to WARNING because they can echo request payloads.
    """
    root = logging.getLogger()
    root.setLevel(settings.log_level)

    for existing in list(root.handlers):
        root.removeHandler(existing)

    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RedactionFilter())
    root.addHandler(handler)

    for noisy in ("httpx", "httpcore", "urllib3", "sqlalchemy.engine", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Return a module logger. Configuration is applied by `configure_logging`."""
    return logging.getLogger(name)
