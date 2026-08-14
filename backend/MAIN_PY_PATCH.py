# ─── ADD THIS to your existing app/main.py ────────────────────────────────────
#
# 1.  Import the public booking router:
#
#       from app.api.v1.public import booking_router
#
# 2.  Register it WITHOUT the /api/v1 auth middleware:
#
#       app.include_router(booking_router, prefix="/api/v1")
#
# The full block should look like this (alongside your existing include_router calls):
#
#   # ── Authenticated routes (require JWT) ──────────────────────────────────
#   app.include_router(appointments_router, prefix="/api/v1", dependencies=[Depends(get_current_user)])
#   app.include_router(patients_router,     prefix="/api/v1", dependencies=[Depends(get_current_user)])
#   # … other protected routers …
#
#   # ── Public routes (no auth) ─────────────────────────────────────────────
#   from app.api.v1.public import booking_router
#   app.include_router(booking_router, prefix="/api/v1")
#
# That's it — no other changes to main.py are required.
#
# NOTE: If you attach a global auth dependency to the entire app (e.g. via
# app = FastAPI(dependencies=[Depends(get_current_user)])), move the public
# router inclusion before that or use router-level `dependencies=[]` override.
