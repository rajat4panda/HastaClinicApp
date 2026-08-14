"""
HASTA FastAPI application.

Middleware ordering (outer → inner, meaning first added runs last on the way
IN and first on the way OUT):

    Request  →  CORS  →  SecurityHeaders  →  AccessLog  →  RequestID  →  route
    Response ←  CORS  ←  SecurityHeaders  ←  AccessLog  ←  RequestID  ←  route

We add them in reverse so the outermost layer (CORS) is added LAST. This means:

  - RequestID wraps the route first — every log line inside the route, every
    downstream middleware, and the response headers all see the request ID.
  - AccessLog wraps RequestID — it sees the ID in ``request.state`` and logs
    the full request/response with Prometheus metrics.
  - SecurityHeaders wraps everything to ensure OWASP headers are on every
    response, including errors from inner middleware.
  - CORS is outermost so preflight OPTIONS responses get the right headers
    before any other middleware can interfere.
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.core.config import settings
from app.core.limiter import limiter
from app.core.logging_config import configure_logging
from app.core.metrics import set_build_info
from app.core.redis_client import close_redis, get_redis
from app.middleware.security import (
    AccessLogMiddleware,
    RequestIDMiddleware,
    SecurityHeadersMiddleware,
)

from app.api.v1.auth import router as auth_router
from app.api.v1.patients import router as patients_router
from app.appointments import appointments_router
from app.appointments.waitlist import router as waitlist_router          # P3-07
from app.clinical import clinical_router
from app.billing import billing_router
from app.dental import dental_router
from app.packages import packages_router
from app.packages.wallet_router import router as wallet_router
from app.staff import staff_router
from app.inventory import inventory_router
from app.comms import comms_router
from app.automation import automation_router
from app.accounting import accounting_router
from app.zoho import zoho_router
from app.analytics import analytics_router
from app.api.v1.customer.router import customer_router
from app.api.v1.admin_services import router as admin_services_router
from app.api.v1.admin_users import router as admin_users_router
from app.api.v1.admin_branches import router as admin_branches_router       # P-Branch-01
from app.api.v1.admin_ad_accounts import router as admin_ad_accounts_router  # S6
from app.api.v1.admin_emi import router as admin_emi_router                  # S9-02b
from app.api.v1.memberships import (                                         # S9-07
    admin_router  as memberships_admin_router,
    member_router as memberships_router,
)
from app.api.v1.referrals import (                                           # S9-11
    router       as referrals_router,
    admin_router as referrals_admin_router,
)
from app.api.v1.storage_serve import router as storage_serve_router        # P3-02 Turn 2
from app.api.v1.webhooks.razorpay import router as razorpay_webhook_router  # P2-03
from app.api.v1.public.callback import (                                    # P2-08
    public_callback_router,
    staff_callback_router,
)
from app.api.v1.leads import (                                              # S4
    public_leads_router,
    staff_leads_router,
)
from app.api.v1.quotes import (                                             # S7
    public_quotes_router,
    staff_quotes_router,
)
from app.api.v1.progress import router as progress_router                   # S11
from app.api.v1.customer.progress import router as customer_progress_router  # S11
from app.api.v1.incentives import router as incentives_router               # S14
from app.api.v1.hgpp import router as hgpp_router                           # S31
from app.api.v1.recommendations import router as recommendations_router     # S15
from app.api.v1.lead_scoring import router as lead_scoring_router            # S12
from app.api.v1.marketing import (                                           # S16
    router as marketing_router,
    branch_router as marketing_branch_router,
)
from app.api.v1.allocation import router as allocation_router                # S17-A
from app.reports import reports_router, schedules_router                     # P4  (was defined but never mounted)
from app.consents import consents_router                                     # P3-16 (was defined but never mounted)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    set_build_info()
    await get_redis()
    yield
    await close_redis()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    docs_url="/api/docs"            if settings.DEBUG else None,
    redoc_url="/api/redoc"          if settings.DEBUG else None,
    openapi_url="/api/openapi.json" if settings.DEBUG else None,
    lifespan=lifespan,
)

# ── Rate limiter wiring (P1-04) ────────────────────────────────────────────
# Attach the shared Limiter instance to app state and register the 429 handler
# so ``@limiter.limit(...)`` decorators on routes take effect.
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ── Middleware stack (P1-03) ───────────────────────────────────────────────
# Added in reverse of execution order. See module docstring.
app.add_middleware(RequestIDMiddleware)
app.add_middleware(AccessLogMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    # S34/OBS-01: MUST be the parsed list, not the raw comma-separated string.
    # Starlette does containment checks against allow_origins; handing it a str
    # makes those substring matches, so the allow-list fails OPEN.
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ────────────────────────────────────────────────────────────────
app.include_router(auth_router,             prefix="/api/v1")
app.include_router(patients_router,         prefix="/api/v1")
app.include_router(appointments_router,     prefix="/api/v1")
app.include_router(waitlist_router,         prefix="/api/v1")             # P3-07
app.include_router(clinical_router,         prefix="/api/v1")
app.include_router(dental_router,           prefix="/api/v1")
app.include_router(packages_router,         prefix="/api/v1")
app.include_router(wallet_router,           prefix="/api/v1")
app.include_router(billing_router,          prefix="/api/v1")
app.include_router(staff_router,            prefix="/api/v1")
app.include_router(inventory_router,        prefix="/api/v1")
app.include_router(comms_router,            prefix="/api/v1")
app.include_router(automation_router,       prefix="/api/v1")
app.include_router(accounting_router,       prefix="/api/v1")
app.include_router(zoho_router,             prefix="/api/v1")
app.include_router(analytics_router,        prefix="/api/v1")
app.include_router(customer_router,         prefix="/api/v1")
app.include_router(admin_services_router,   prefix="/api/v1")
app.include_router(admin_users_router,      prefix="/api/v1")
app.include_router(admin_branches_router,   prefix="/api/v1")              # P-Branch-01
app.include_router(admin_ad_accounts_router, prefix="/api/v1")              # S6
app.include_router(admin_emi_router,         prefix="/api/v1")              # S9-02b
app.include_router(memberships_admin_router, prefix="/api/v1")              # S9-07
app.include_router(memberships_router,       prefix="/api/v1")              # S9-07
app.include_router(referrals_router,         prefix="/api/v1")              # S9-11
app.include_router(referrals_admin_router,   prefix="/api/v1")              # S9-11
app.include_router(storage_serve_router,    prefix="/api/v1")             # P3-02 Turn 2
app.include_router(razorpay_webhook_router, prefix="/api/v1")   # P2-03
app.include_router(public_callback_router,  prefix="/api/v1")   # P2-08 public
app.include_router(staff_callback_router,   prefix="/api/v1")   # P2-08 staff
app.include_router(public_leads_router,     prefix="/api/v1")   # S4 public lead intake
app.include_router(staff_leads_router,      prefix="/api/v1")   # S4 staff CRM
app.include_router(public_quotes_router,    prefix="/api/v1")   # S7 public quote (token-based)
app.include_router(staff_quotes_router,     prefix="/api/v1")   # S7 staff quote engine
app.include_router(progress_router,          prefix="/api/v1")  # S11 staff progress
app.include_router(customer_progress_router, prefix="/api/v1")  # S11 customer progress
app.include_router(incentives_router,         prefix="/api/v1")  # S14 staff incentives
app.include_router(hgpp_router,               prefix="/api/v1")  # S31 HGPP doctor pay
app.include_router(recommendations_router,    prefix="/api/v1")  # S15 recommendation engine
app.include_router(lead_scoring_router,      prefix="/api/v1")  # S12 lead scoring
app.include_router(marketing_router,          prefix="/api/v1")  # S16 marketing automation
app.include_router(marketing_branch_router,   prefix="/api/v1")  # S16 marketing (branch-scoped)
app.include_router(allocation_router,         prefix="/api/v1")  # S17-A lead allocation
app.include_router(reports_router,            prefix="/api/v1")  # P4  reports catalogue + export  (wiring fix)
app.include_router(schedules_router,          prefix="/api/v1")  # P4  scheduled report delivery     (wiring fix)
app.include_router(consents_router,           prefix="/api/v1")  # P3-16 per-treatment consents      (wiring fix)

# ── Prometheus metrics endpoint (P1-05) ────────────────────────────────────
# Mount the real prometheus_client ASGI app at /metrics. The counters and
# histograms are populated by AccessLogMiddleware + business-metric call sites.
app.mount("/metrics", make_asgi_app())


@app.get("/health", include_in_schema=False)
async def health() -> dict:
    return {"status": "ok", "version": settings.APP_VERSION}
