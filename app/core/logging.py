"""Structured (JSON) logging with request IDs and PII redaction.

Every log line is one JSON object, e.g.
  {"ts": "...", "level": "INFO", "logger": "app.request", "msg": "request",
   "request_id": "3f2c...", "method": "POST", "path": "/tickets", "status": 201, "duration_ms": 12}
Log platforms (Datadog, Grafana Loki, CloudWatch...) can then filter and aggregate fields.
"""

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime

# The current request's ID, readable from anywhere in the same request (like a
# per-request global). FastAPI runs each request in its own context.
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

# The ticket currently being worked on (set by services), so AI usage records and
# log lines can be linked to it without passing IDs through every function.
ticket_id_var: ContextVar[str | None] = ContextVar("ticket_id", default=None)

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_API_KEY = re.compile(r"sk-[A-Za-z0-9_-]{8,}")

_STANDARD_ATTRS = set(vars(logging.LogRecord("", 0, "", 0, "", (), None))) | {"message", "asctime"}


def redact(text: str) -> str:
    """Defence in depth: even if someone logs customer text by mistake, emails and
    API keys never reach the log output."""
    return _API_KEY.sub("[REDACTED_KEY]", _EMAIL.sub("[REDACTED_EMAIL]", text))


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": redact(record.getMessage()),
        }
        if (request_id := request_id_var.get()) is not None:
            payload["request_id"] = request_id
        if (ticket_id := ticket_id_var.get()) is not None:
            payload["ticket_id"] = ticket_id
        # Fields passed with logger.info("...", extra={...})
        for key, value in vars(record).items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = redact(value) if isinstance(value, str) else value
        if record.exc_info:
            payload["exception"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO", json_logs: bool = True) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        JsonFormatter() if json_logs else logging.Formatter("%(levelname)s %(name)s: %(message)s")
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    # Our request middleware logs every request; uvicorn's access log would duplicate it.
    logging.getLogger("uvicorn.access").disabled = True
    # The OpenAI/HTTP client libraries are chatty at INFO.
    for noisy in ("httpx", "httpx2", "openai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

