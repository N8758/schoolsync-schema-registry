"""Structured JSON logging with request and tenant context."""

from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

request_id_context: ContextVar[str | None] = ContextVar("request_id", default=None)
tenant_id_context: ContextVar[str | None] = ContextVar("tenant_id", default=None)

_SENSITIVE_KEY = re.compile(r"(password|passwd|api[_-]?key|secret|token|credential)", re.I)
_SENSITIVE_TEXT = re.compile(
    r"\b[a-zA-Z0-9_-]+_live_[a-zA-Z0-9_-]+\b|"
    r"(://)[^:/\s@]+:[^@\s]+@|"
    r"(x-api-key\s*[:=]\s*)[^\s,;]+",
    re.IGNORECASE,
)
_STANDARD_RECORD_FIELDS = frozenset(
    logging.LogRecord("", 0, "", 0, "", (), None).__dict__
)


def _safe_value(value: Any, key: str = "") -> Any:
    if _SENSITIVE_KEY.search(key):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {str(k): _safe_value(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe_value(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


class JsonFormatter(logging.Formatter):
    """Format each record as one JSON object, excluding sensitive fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = getattr(record, "request_id", None) or request_id_context.get()
        tenant_id = getattr(record, "tenant_id", None) or tenant_id_context.get()
        if request_id:
            payload["request_id"] = request_id
        if tenant_id:
            payload["tenant_id"] = tenant_id
        for key, value in record.__dict__.items():
            if key not in _STANDARD_RECORD_FIELDS and not key.startswith("_"):
                payload[key] = _safe_value(value, key)
        payload["message"] = _redact_text(str(payload["message"]))
        if "exception" in payload:
            payload["exception"] = _redact_text(str(payload["exception"]))
        if record.exc_info:
            # Keep exception details in server logs only; clients use the exception handler.
            payload["exception"] = _redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


def _redact_text(value: str) -> str:
    """Remove common credential forms from free-form messages and exceptions."""
    value = _SENSITIVE_TEXT.sub(lambda match: (match.group(1) or "") + "[REDACTED]", value)
    return value


def configure_logging(level: int | str = logging.INFO) -> None:
    """Install a single JSON stream handler on the root logger."""
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(level)
