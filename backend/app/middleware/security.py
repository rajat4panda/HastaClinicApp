"""
HASTA — Security middleware stack.
RequestIDMiddleware · SecurityHeadersMiddleware · AccessLogMiddleware
Mirrors Crest middleware/security.py pattern.

AccessLogMiddleware also records Prometheus HTTP metrics so P1-05 is
satisfied via a single instrumentation site — no separate metrics
middleware needed.
"""
from __future__ import annotations

import time
from uuid import uuid4

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.metrics import http_request_duration, http_requests_total

logger = structlog.get_logger(__name__)

_SECURITY_HEADERS = {
    "X-Content-Type-Options":    "nosniff",
    "X-Frame-Options":           "DENY",
    "X-XSS-Protection":         "1; mode=block",
    "Referrer-Policy":           "strict-origin-when-cross-origin",
    "Permissions-Policy":        "camera=(), microphone=(), geolocation=()",
}
_HSTS = "max-age=31536000; includeSubDomains"

# Paths we do NOT want to record in Prometheus — they would inflate cardinality
# (every scrape hits /metrics, every health check hits /health).
_METRICS_SKIP_PATHS = {"/health", "/metrics"}


def _route_label(request: Request) -> str:
    """Use the matched Starlette route template as the label when available,
    so `/api/v1/patients/{id}` doesn't explode into one series per UUID.
    Falls back to the raw URL path if the route didn't match (e.g. 404s).
    """
    route = request.scope.get("route")
    # Starlette routes expose `.path`; Mount/Router don't.
    return getattr(route, "path", None) or request.url.path


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Attaches X-Request-ID (UUID4) to every request and response."""

    async def dispatch(self, request: Request, call_next) -> Response:
        rid = request.headers.get("X-Request-ID") or str(uuid4())
        request.state.request_id = rid
        structlog.contextvars.bind_contextvars(request_id=rid)
        try:
            response = await call_next(request)
        finally:
            structlog.contextvars.unbind_contextvars("request_id")
        response.headers["X-Request-ID"] = rid
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Adds OWASP-recommended security headers to every response."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers.update(_SECURITY_HEADERS)
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = _HSTS
        return response


class AccessLogMiddleware(BaseHTTPMiddleware):
    """Structured JSON access log on every request + Prometheus metrics.

    Instruments ``hasta_api_requests_total`` (counter) and
    ``hasta_api_request_duration_seconds`` (histogram), defined in
    ``app/core/metrics.py``. Uses the matched route template as the label so
    URL-parameterised paths do not explode cardinality.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        t0 = time.monotonic()
        response = await call_next(request)
        duration_s = time.monotonic() - t0

        path_label = _route_label(request)

        if path_label not in _METRICS_SKIP_PATHS:
            http_requests_total.labels(
                method=request.method,
                path=path_label,
                status_code=str(response.status_code),
            ).inc()
            http_request_duration.labels(
                method=request.method,
                path=path_label,
            ).observe(duration_s)

            logger.info(
                "request",
                method=request.method,
                path=request.url.path,
                route=path_label,
                status=response.status_code,
                duration_ms=round(duration_s * 1000, 2),
                request_id=getattr(request.state, "request_id", "-"),
                ip=request.client.host if request.client else "-",
            )
        return response
