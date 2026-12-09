"""In-memory structured log ring buffer and secret-redacted error cache for /debug."""

from __future__ import annotations

from collections import deque
import contextvars
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
import threading
import time
import traceback
from typing import Any
import uuid

from gateway.config import Settings, redact_text

_request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("gateway_request_id", default="")


def get_request_id() -> str:
    """Return the active request correlation ID for the current async context."""
    return _request_id_var.get()


def set_request_id(request_id: str) -> contextvars.Token[str]:
    """Bind a request correlation ID to the current async context."""
    return _request_id_var.set(request_id)


def reset_request_id(token: contextvars.Token[str]) -> None:
    """Restore the previous request correlation ID."""
    _request_id_var.reset(token)


@dataclass
class LogEntry:
    """Single secret-redacted log record stored in the ring buffer."""

    id: str
    timestamp: str
    level: str
    logger: str
    message: str
    request_id: str = ""


@dataclass
class ErrorEvent:
    """Cached error/exception diagnostic with deduplicated occurrence count."""

    id: str
    first_seen_at: str
    last_seen_at: str
    request_id: str
    method: str
    path: str
    status_code: int
    error_type: str
    message: str
    traceback: str = ""
    provider: str = ""
    model: str = ""
    count: int = 1
    _dedupe_key: tuple[str, str, int, str, str] = field(repr=False, default=("", "", 0, "", ""))


class DebugLogStore:
    """Thread-safe ring buffer for structured logs and cached error diagnostics."""

    def __init__(self, settings: Settings, max_logs: int = 500, max_errors: int = 200) -> None:
        self._settings = settings
        self._lock = threading.Lock()
        self._logs: deque[LogEntry] = deque(maxlen=max_logs)
        self._errors: deque[ErrorEvent] = deque(maxlen=max_errors)
        self._started_at = time.monotonic()

    def _redact(self, text: str) -> str:
        return redact_text(text, self._settings)

    @property
    def uptime_seconds(self) -> float:
        return round(time.monotonic() - self._started_at, 1)

    def add_log(
        self,
        *,
        level: str,
        logger_name: str,
        message: str,
        request_id: str | None = None,
    ) -> LogEntry:
        """Append a secret-redacted log entry to the ring buffer.

        Args:
            level: Log severity name (e.g., `INFO`, `WARNING`, `ERROR`).
            logger_name: Name of the emitting Python logger.
            message: Raw log message before secret redaction.
            request_id: Optional request correlation ID; defaults to active context.

        Returns:
            The stored `LogEntry` instance.
        """
        entry = LogEntry(
            id=f"log_{uuid.uuid4().hex[:10]}",
            timestamp=datetime.now(timezone.utc).isoformat(),
            level=level.upper(),
            logger=logger_name,
            message=self._redact(message),
            request_id=request_id if request_id is not None else get_request_id(),
        )
        with self._lock:
            self._logs.append(entry)
        return entry

    def record_error(
        self,
        *,
        method: str = "",
        path: str = "",
        status_code: int = 500,
        error_type: str,
        message: str,
        exc: BaseException | None = None,
        request_id: str | None = None,
        provider: str = "",
        model: str = "",
    ) -> ErrorEvent:
        """Record an error or exception into the deduplicated error cache.

        Repeated occurrences sharing `(method, path, status_code, error_type, message[:200])`
        increment `count` and refresh `last_seen_at` rather than creating duplicates.

        Args:
            method: HTTP method of the failing request.
            path: URL path of the failing request.
            status_code: HTTP status code associated with the error.
            error_type: Exception class or error category name.
            message: Raw error message (redacted before storage).
            exc: Optional exception instance used to format a redacted traceback.
            request_id: Optional request correlation ID; defaults to active context.
            provider: Optional upstream LLM provider name.
            model: Optional upstream LLM model name.

        Returns:
            The created or updated `ErrorEvent`.
        """
        now = datetime.now(timezone.utc).isoformat()
        redacted_msg = self._redact(message)
        tb_text = ""
        if exc is not None:
            raw_tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
            tb_text = self._redact(raw_tb)

        rid = request_id if request_id is not None else get_request_id()
        dedupe_key = (method.upper(), path, status_code, error_type, redacted_msg[:200])

        with self._lock:
            for existing in reversed(self._errors):
                if existing._dedupe_key == dedupe_key:
                    existing.count += 1
                    existing.last_seen_at = now
                    existing.request_id = rid or existing.request_id
                    if tb_text:
                        existing.traceback = tb_text
                    if provider:
                        existing.provider = provider
                    if model:
                        existing.model = model
                    return existing

            event = ErrorEvent(
                id=f"err_{uuid.uuid4().hex[:10]}",
                first_seen_at=now,
                last_seen_at=now,
                request_id=rid,
                method=method.upper(),
                path=path,
                status_code=status_code,
                error_type=error_type,
                message=redacted_msg,
                traceback=tb_text,
                provider=provider,
                model=model,
                count=1,
                _dedupe_key=dedupe_key,
            )
            self._errors.append(event)
            return event

    def get_logs(
        self,
        *,
        level: str | None = None,
        search: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Return newest-first filtered log entries.

        Args:
            level: Optional severity filter (`INFO`, `WARNING`, `ERROR`, or `ALL`).
            search: Optional case-insensitive substring matched against logger,
                message, or `request_id`.
            limit: Maximum number of log dictionaries to return.

        Returns:
            List of serialized `LogEntry` dictionaries ordered newest-first.
        """
        level_filter = level.strip().upper() if level else ""
        search_filter = search.strip().lower() if search else ""
        with self._lock:
            items = list(reversed(self._logs))

        result: list[dict[str, Any]] = []
        for entry in items:
            if level_filter and level_filter != "ALL" and entry.level != level_filter:
                continue
            if search_filter:
                haystack = f"{entry.logger} {entry.message} {entry.request_id}".lower()
                if search_filter not in haystack:
                    continue
            result.append(
                {
                    "id": entry.id,
                    "timestamp": entry.timestamp,
                    "level": entry.level,
                    "logger": entry.logger,
                    "message": entry.message,
                    "request_id": entry.request_id,
                }
            )
            if len(result) >= limit:
                break
        return result

    def get_errors(self, *, limit: int = 50) -> list[dict[str, Any]]:
        """Return newest-first cached error events."""
        with self._lock:
            items = list(reversed(self._errors))[:limit]
        return [
            {
                "id": err.id,
                "first_seen_at": err.first_seen_at,
                "last_seen_at": err.last_seen_at,
                "request_id": err.request_id,
                "method": err.method,
                "path": err.path,
                "status_code": err.status_code,
                "error_type": err.error_type,
                "message": err.message,
                "traceback": err.traceback,
                "provider": err.provider,
                "model": err.model,
                "count": err.count,
            }
            for err in items
        ]

    def summary(self) -> dict[str, Any]:
        """Return buffer counts and uptime."""
        with self._lock:
            log_count = len(self._logs)
            error_count = len(self._errors)
            total_error_occurrences = sum(e.count for e in self._errors)
        return {
            "uptime_seconds": self.uptime_seconds,
            "log_count": log_count,
            "error_count": error_count,
            "total_error_occurrences": total_error_occurrences,
        }

    def clear(self) -> None:
        """Clear all buffered logs and cached errors."""
        with self._lock:
            self._logs.clear()
            self._errors.clear()


class DebugLogHandler(logging.Handler):
    """Logging handler that forwards gateway logger records into DebugLogStore."""

    def __init__(self, store: DebugLogStore) -> None:
        super().__init__()
        self._store = store

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record) if self.formatter else record.getMessage()
            self._store.add_log(
                level=record.levelname,
                logger_name=record.name,
                message=msg,
            )
        except Exception:
            self.handleError(record)
