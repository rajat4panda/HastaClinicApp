"""
HASTA — Prometheus metrics definitions.
All application metrics are registered here; endpoints import what they need.
"""
from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram, Info

# Build info (set once on startup)
build_info = Info("hasta_build", "HASTA build information")

# HTTP metrics
http_requests_total = Counter(
    "hasta_api_requests_total",
    "Total HTTP requests",
    ["method", "path", "status_code"],
)
http_request_duration = Histogram(
    "hasta_api_request_duration_seconds",
    "HTTP request duration",
    ["method", "path"],
    buckets=[0.1, 0.25, 0.5, 1.0, 2.0, 5.0],
)

# Business metrics
bookings_created = Counter(
    "hasta_bookings_created_total",
    "Total bookings created",
    ["branch_id", "channel"],
)
invoices_generated = Counter(
    "hasta_invoices_generated_total",
    "Total invoices generated",
    ["branch_id"],
)
payments_captured = Counter(
    "hasta_payments_captured_total",
    "Total payments captured",
    ["branch_id", "mode"],
)

# Integration metrics
zoho_sync_failures = Counter(
    "hasta_zoho_sync_failures_total",
    "Failed Zoho Books sync attempts",
    ["entity_type"],
)
whatsapp_failures = Counter(
    "hasta_whatsapp_delivery_failures_total",
    "Failed WhatsApp message deliveries",
    ["template"],
)

# Inventory
low_stock_alerts = Gauge(
    "hasta_inventory_low_stock_alerts",
    "SKUs currently below par level",
    ["branch_id"],
)


def set_build_info() -> None:
    from app.core.config import settings
    build_info.info({"version": settings.APP_VERSION, "env": settings.APP_ENV})
