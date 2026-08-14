"""Patch instructions: register the customer wallet router (P5-07).

One-line addition to ``backend/app/api/v1/customer/router.py``.

This is the only backend wiring change for P5-07 — no migrations,
no model changes, no Celery work. The wallet endpoint is a thin
wrapper around the existing ``WalletService`` from the staff side.
"""

# In backend/app/api/v1/customer/router.py:
#
# 1. Add the import alongside the existing customer sub-routers:
#
#     from app.api.v1.customer.wallet import router as wallet_router  # ← P5-07
#
# 2. Register it after the existing includes (order doesn't matter for
#    behaviour, but grouping with the other "data-read" routers makes
#    the file read cleanly):
#
#     customer_router.include_router(wallet_router)                   # ← P5-07
#
# Resulting GET endpoint:
#   GET /api/v1/customer/wallet
#   Headers: Authorization: Bearer <customer_access_token>
#
# Response shape: CustomerWalletResponse (see wallet.py for fields).
#
# Test the wiring after applying:
#
#   curl -H "Authorization: Bearer <token>" \
#        http://localhost:8000/api/v1/customer/wallet | jq
#
# Expect:
#   {
#     "customer_id": "...",
#     "branches_searched": 0,
#     "packages": [],
#     "active_membership": null,
#     "gift_cards": [],
#     "total_gift_balance": "0"
#   }
#
# (Or the populated shape for a customer with active packages.)
