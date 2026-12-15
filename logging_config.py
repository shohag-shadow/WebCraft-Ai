"""Shared logging setup for the API, Celery workers, graphs and agents.

Every log line includes the service name and any bound tracing context
(request_id, user_id, task_id, job_id). Use ``log_context(...)`` to bind
context for a block of work so every log line inside it is easy to trace.
"""

from __future__ import annotations

import contextvars
import functools
import json
import logging
import os
import sys
import time
from contextlib import contextmanager
from typing import Any, Callable, Iterator

_LOGGERS = ("request_id", "user_id", "task_id", "job_id")
_VARS: dict[str, contextvars.ContextVar[str | None]] = {
    name: contextvars.ContextVar(name, default=None) for name in _LOGGERS
}

_service_name = "brandflow"
_configured_handlers: set[int] = set()
_factory_installed = False
_old_factory = None


def get_log_context() -> dict[str, str]:
    ctx: dict[str, str] = {}
    for name, var in _VARS.items():
        value = var.get()
        if value:
            ctx[name] = value
    return ctx


def bind_log_context(**kwargs: Any) -> list[tuple[contextvars.ContextVar[str | None], contextvars.Token]]:
    tokens: list[tuple[contextvars.ContextVar[str | None], contextvars.Token]] = []
    for key, value in kwargs.items():
        var = _VARS.get(key)
        if var is None or value is None or value == "":
            continue
        tokens.append((var, var.set(str(value))))
    return tokens


def reset_log_context(
    tokens: list[tuple[contextvars.ContextVar[str | None], contextvars.Token]],
) -> None:
    for var, token in reversed(tokens):
        var.reset(token)


@contextmanager
def log_context(**kwargs: Any) -> Iterator[None]:
    """Bind tracing fields for the duration of a block."""
    tokens = bind_log_context(**kwargs)
    try:
        yield
    finally:
        reset_log_context(tokens)


def _task_fields(record: logging.LogRecord) -> dict[str, str]:
    ctx = get_log_context()
    return {
        "request_id": ctx.get("request_id", "-"),
        "user_id": ctx.get("user_id", "-"),
        "task_id": ctx.get("task_id", "-"),
        "job_id": ctx.get("job_id", "-"),
    }


def _install_record_factory() -> None:
    global _factory_installed, _old_factory
    if _factory_installed:
        return
    _old_factory = logging.getLogRecordFactory()
    base_factory = _old_factory

    def record_factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
        record = base_factory(*args, **kwargs)
        fields = _task_fields(record)
        for key, value in fields.items():
            if not hasattr(record, key):
                setattr(record, key, value)
        if not hasattr(record, "service"):
            record.service = _service_name
        return record

    logging.setLogRecordFactory(record_factory)
    _factory_installed = True


class ServiceContextFilter(logging.Filter):
    """Attach service and tracing context to records from any logger."""

    def __init__(self, service: str) -> None:
        super().__init__()
        self.service = service

    def filter(self, record: logging.LogRecord) -> bool:
        fields = _task_fields(record)
        for key, value in fields.items():
            if not hasattr(record, key):
                setattr(record, key, value)
        if not hasattr(record, "service"):
            record.service = self.service
        return True


class ContextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        parts = []
        if record.request_id and record.request_id != "-":
            parts.append(f"req={record.request_id}")
        if record.user_id and record.user_id != "-":
            parts.append(f"user={record.user_id}")
        if record.task_id and record.task_id != "-":
            parts.append(f"task={record.task_id}")
        if record.job_id and record.job_id != "-":
            parts.append(f"job={record.job_id}")
        record.context = " ".join(parts) if parts else "-"
        return super().format(record)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "service": getattr(record, "service", _service_name),
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
            "user_id": getattr(record, "user_id", "-"),
            "task_id": getattr(record, "task_id", "-"),
            "job_id": getattr(record, "job_id", "-"),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)
        return json.dumps(payload, default=str)


def configure_logging(service: str | None = None) -> None:
    """Configure root logging once per process. Safe to call many times."""
    global _service_name
    if service:
        _service_name = service

    _install_record_factory()

    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    use_json = os.getenv("LOG_JSON", "").strip().lower() in {"1", "true", "yes", "on"}

    root = logging.getLogger()
    root.setLevel(level)

    handler_key = id(root)
    if handler_key not in _configured_handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setLevel(level)
        handler.addFilter(ServiceContextFilter(_service_name))
        if use_json:
            handler.setFormatter(JsonFormatter())
        else:
            handler.setFormatter(
                ContextFormatter(
                    "%(asctime)s | %(levelname)-8s | %(service)s | %(context)s | %(name)s | %(message)s",
                    datefmt="%Y-%m-%d %H:%M:%S",
                )
            )
        root.addHandler(handler)
        _configured_handlers.add(handler_key)

    # Make uvicorn use the root handler so its logs share the same format.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(name)
        uv_logger.handlers = []
        uv_logger.propagate = True
    # Reduce noisy third-party debug/info output.
    for name in ("httpx", "httpcore", "asyncio", "multipart", "langchain_openai"):
        logging.getLogger(name).setLevel(logging.WARNING)
    # SQLAlchemy engine logs errors only unless SQL_ECHO is enabled.
    logging.getLogger("sqlalchemy.engine").setLevel(
        logging.INFO if os.getenv("SQL_ECHO", "").lower() in {"1", "true"} else logging.WARNING
    )


def timer() -> float:
    """Return a monotonic start time for duration logging."""
    return time.perf_counter()


def elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def traced_node(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Log start, completion (with duration), and failures of a graph node."""
    node_logger = logging.getLogger(fn.__module__)

    @functools.wraps(fn)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        started = timer()
        node_logger.info("Node %s started", fn.__name__)
        try:
            result = await fn(*args, **kwargs)
        except Exception as exc:
            node_logger.exception(
                "Node %s failed after %dms", fn.__name__, elapsed_ms(started)
            )
            try:
                from langgraph.config import get_stream_writer

                get_stream_writer()(
                    {
                        "node": fn.__name__,
                        "status": "failed",
                        "message": str(exc) or f"{fn.__name__} failed.",
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
            except Exception:
                pass
            raise
        output_info = ""
        if isinstance(result, dict):
            output_info = f" output_keys={sorted(result.keys())}"
        node_logger.info(
            "Node %s completed in %dms%s",
            fn.__name__,
            elapsed_ms(started),
            output_info,
        )
        return result

    return wrapper
