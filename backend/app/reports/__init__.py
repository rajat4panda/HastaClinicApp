"""
HASTA Reports module — P4.

Exposes two routers, both mounted at /api/v1/reports:
  • reports_router   — exports (PDF/CSV/XLSX) for all report types
  • schedules_router — CRUD for scheduled email delivery

Follows the app.<module> / app.<module>.router convention used across
hasta-platform (accounting, inventory, analytics, etc.).
"""
from app.reports.router    import router as reports_router    # noqa: F401
from app.reports.schedules import router as schedules_router  # noqa: F401

__all__ = ["reports_router", "schedules_router"]
