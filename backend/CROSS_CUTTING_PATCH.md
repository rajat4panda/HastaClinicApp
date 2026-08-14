"""Cross-cutting registrations for P5-06.

Three small wiring changes outside the new modules.
"""

# ───────────────────────────────────────────────────────────────────────────
# 1. backend/app/db/models/__init__.py
# ───────────────────────────────────────────────────────────────────────────
# After the AppointmentFollowup import (added in P5-04):
#     from .appointment_followup import (             # P5-04
#         AppointmentFollowup, FollowupKind, FollowupStatus, LEAD_TIME_HOURS,
#     )
# add:
#     from .package_upsell_touch import (             # P5-06
#         PackageUpsellTouch, UpsellDeliveryStatus,
#         DEFAULT_OFFER_CODE, DEFAULT_OFFER_DISCOUNT_PCT,
#         DEFAULT_OFFER_VALIDITY_DAYS,
#     )
#
# In the ``__all__`` list, append:
#     "PackageUpsellTouch",
#     "UpsellDeliveryStatus",
#     "DEFAULT_OFFER_CODE",
#     "DEFAULT_OFFER_DISCOUNT_PCT",
#     "DEFAULT_OFFER_VALIDITY_DAYS",


# ───────────────────────────────────────────────────────────────────────────
# 2. backend/app/worker.py
# ───────────────────────────────────────────────────────────────────────────
# In the ``include=[...]`` list, add:
#     "app.tasks.package_upsell_tasks",      # P5-06
#
# In the ``task_routes`` dict, add:
#     "app.tasks.package_upsell_tasks.*":    {"queue": "reminders"},   # P5-06
#
# No new Beat schedule — the task is enqueued by the event handler,
# not on a periodic timer.


# ───────────────────────────────────────────────────────────────────────────
# 3. backend/app/tasks/event_tasks.py — register the upsell handler
# ───────────────────────────────────────────────────────────────────────────
# In the ``_run_dispatcher_inner()`` function, after the
# treatment_completed handler (added in P5-04):
#
#     from app.automation import treatment_completed
#     treatment_completed.register(dispatcher)         # P5-04
#
# add:
#
#     from app.automation import package_upsell
#     package_upsell.register(dispatcher)              # P5-06
#
# Same change in ``_replay_inner()``:
#
#     treatment_completed.register(d)                  # P5-04
#     from app.automation import package_upsell        # P5-06
#     package_upsell.register(d)
#
# The legacy bridge from P5-01 still fires user-configured rules on
# ``package.80_used`` (e.g. "tag patient as 'about-to-renew' for the
# CRM segment"). The P5-06 handler is a *coded* automation — fixed
# behaviour. Both run in parallel.


# ───────────────────────────────────────────────────────────────────────────
# 4. event_handlers.py — should we drop PACKAGE_80_USED from EVENT_TO_TRIGGER?
# ───────────────────────────────────────────────────────────────────────────
# DO NOT remove PACKAGE_80_USED from EVENT_TO_TRIGGER.
#
# Same reasoning as P5-03 / P5-04: the legacy bridge fires
# user-configurable rules; this PR is the coded automation. They have
# different audiences and different actions on the same event. They
# coexist.


# ───────────────────────────────────────────────────────────────────────────
# 5. PUBLIC_BASE_URL note
# ───────────────────────────────────────────────────────────────────────────
# The renew URL falls back to ``https://my.hasta.in`` via getattr if
# ``settings.PUBLIC_BASE_URL`` isn't set. Same convention as P5-03 +
# P5-04 — set it explicitly in production env to your real domain.
