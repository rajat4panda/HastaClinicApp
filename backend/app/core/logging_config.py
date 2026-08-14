"""
HASTA — structlog configuration.

Called once at application startup to install a JSON processor chain so every
log line emitted via `structlog.get_logger(...)` or via the stdlib `logging`
module is rendered as a single JSON object to stdout. In development this
falls back to a human-readable console renderer.

Usage:
    from app.core.logging_config import configure_logging
    configure_logging()
"""

from __future__ import annotations

import logging
import sys

import structlog


def configure_logging() -> None:
    """Install the HASTA structlog processor chain.

    In production (APP_ENV != "development") output is JSON; in development it
    renders human-readable lines with colors. Request IDs bound via
    ``structlog.contextvars.bind_contextvars`` (see ``RequestIDMiddleware``)
    are automatically included in every log line for the duration of the
    request.
    """
    # Import inside the function so this module is safe to import before
    # settings are fully resolved (it's called from main.py lifespan).
    from app.core.config import settings

    timestamper = structlog.processors.TimeStamper(fmt="iso", utc=True)

    shared_processors: list = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.stdlib.add_logger_name,
        timestamper,
    ]

    if settings.is_development:
        renderer = structlog.dev.ConsoleRenderer(colors=True)
    else:
        renderer = structlog.processors.JSONRenderer()

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    # Route stdlib logging through a single stream handler so libraries
    # (uvicorn, sqlalchemy, celery) emit through the same formatter.
    handler = logging.StreamHandler(stream=sys.stdout)
    root = logging.getLogger()
    # Avoid double-installing handlers when reload picks us up again.
    if not any(isinstance(h, logging.StreamHandler) for h in root.handlers):
        root.addHandler(handler)
    root.setLevel(logging.INFO)
