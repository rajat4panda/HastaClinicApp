"""
Customer API router — Step C6: invoices router added.
Aggregates all /api/v1/customer/* sub-routers.
"""
from fastapi import APIRouter

from app.api.v1.customer.auth import router as auth_router
from app.api.v1.customer.services import router as services_router
from app.api.v1.customer.profile import router as profile_router         # ← Step C3
from app.api.v1.customer.booking import router as booking_router         # ← Step C4
from app.api.v1.customer.appointments import router as appointments_router  # ← Step C5
from app.api.v1.customer.invoices import router as invoices_router       # ← Step C6
from app.api.v1.customer.gdpr import router as gdpr_router               # ← S2.3 / S2.4
from app.api.v1.customer.s9_wallet import router as s9_wallet_router     # ← S10-07

customer_router = APIRouter(prefix="/customer")

customer_router.include_router(auth_router)
customer_router.include_router(services_router)
customer_router.include_router(profile_router)
customer_router.include_router(booking_router)
customer_router.include_router(appointments_router)
customer_router.include_router(invoices_router)  # ← Step C6
customer_router.include_router(gdpr_router)      # ← S2 (mounts /me/export, /me/delete, /me/delete/cancel, /me/delete/status)
customer_router.include_router(s9_wallet_router) # ← S10-07 (S9 wallet + referral code)
