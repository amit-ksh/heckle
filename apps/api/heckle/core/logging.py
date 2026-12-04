"""Structured JSON logging with request-local context."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from importlib import import_module
from time import monotonic
from typing import Any

import structlog

log = structlog.get_logger(__name__)


def configure_logging(sentry_dsn: str = "") -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        logger_factory=structlog.WriteLoggerFactory(),
    )
    if sentry_dsn:
        try:
            sentry = import_module("sentry_sdk")
        except ModuleNotFoundError as exc:
            if exc.name != "sentry_sdk":
                raise
            log.warning("sentry_sdk_unavailable")
        else:
            sentry.init(dsn=sentry_dsn, send_default_pii=False)


@contextmanager
def timing(operation: str, **fields: Any) -> Iterator[dict[str, Any]]:
    start = monotonic()
    try:
        yield fields
    except BaseException as exc:
        fields["error_type"] = type(exc).__name__
        raise
    finally:
        log.info(operation, duration_ms=round((monotonic() - start) * 1000, 2), **fields)
