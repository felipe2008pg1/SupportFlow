"""Logging setup: request-ID correlation and an optional one-line-JSON format."""

import contextvars
import json
import logging
import sys

# Set per request by RequestIdMiddleware; "-" outside a request (startup, CLI).
request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")


def log_safe(value: object) -> str:
    """Neutralise CR/LF before a value enters a log message (CWE-117 log injection).

    Use it for every value that originates from a request, even validated enums, so the
    text log format cannot be forged with fake lines.
    """
    return str(value).replace("\r", " ").replace("\n", " ")


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line. json.dumps escapes control characters, so user-controlled
    values cannot forge extra log lines (CWE-117). Stack traces go to logs only, never to clients."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


_TEXT_FORMAT = "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"


def configure_logging(level: str = "INFO", fmt: str = "text") -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.addFilter(RequestIdFilter())
    handler.setFormatter(JsonFormatter() if fmt == "json" else logging.Formatter(_TEXT_FORMAT))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)