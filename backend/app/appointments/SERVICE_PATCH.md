"""Appointment service event publishes (P5-01) — patch instructions.

This file is documentation, not a module. It shows the exact diff to
apply to ``backend/app/appointments/service.py`` to wire event
publishes at the four state-mutation sites.

Why a patch file rather than a full rewrite
-------------------------------------------
``service.py`` is 18K and changes frequently across stories. Replacing
the whole file would create a merge mess. The four hunks below are
stable and additive — they don't touch existing logic, only add a
``publish_event`` call before the final ``commit()``.

Apply each hunk by hand, or use the literal patch format at the bottom
of this file with ``patch -p1``.
"""

# ── Hunk 1: imports ────────────────────────────────────────────────────────
# At the top of service.py, add:
#
#     from app.events import EventName, publish_event
#
# Place alongside the existing ``from app.db.models...`` imports.


# ── Hunk 2: book() ─────────────────────────────────────────────────────────
# In ``async def book(...)``, find the line that creates the appointment
# (currently around line 130 — the line that calls ``self._repo.create(...)``
# and assigns to ``appt``). Immediately after that assignment, before
# any ``await self._session.commit()`` call, insert:
#
#     await publish_event(
#         self._session,
#         EventName.APPOINTMENT_BOOKED,
#         branch_id   = appt.branch_id,
#         entity_type = "Appointment",
#         entity_id   = appt.id,
#         payload     = {
#             "appointment_id":   str(appt.id),
#             "patient_id":       str(appt.patient_id),
#             "doctor_id":        str(appt.doctor_id) if appt.doctor_id else None,
#             "scheduled_at_iso": f"{appt.appointment_date}T{appt.start_time}",
#             "branch_id":        str(appt.branch_id),
#             "channel":          appt.channel,
#         },
#     )


# ── Hunk 3: check_in() ─────────────────────────────────────────────────────
# In ``async def check_in(...)``, between ``updated = await self._repo.check_in(...)``
# and ``await self._session.commit()`` (currently lines 282–283), insert:
#
#     await publish_event(
#         self._session,
#         EventName.APPOINTMENT_CHECKED_IN,
#         branch_id   = updated.branch_id,
#         entity_type = "Appointment",
#         entity_id   = updated.id,
#         payload     = {
#             "appointment_id":     str(updated.id),
#             "patient_id":         str(updated.patient_id),
#             "branch_id":          str(updated.branch_id),
#             "checked_in_at_iso":  updated.checked_in_at.isoformat() if updated.checked_in_at else None,
#             "queue_token":        updated.queue_token,
#         },
#     )


# ── Hunk 4: start_consultation() ──────────────────────────────────────────
# In ``async def start_consultation(...)``, between
# ``updated = await self._repo.start_consultation(...)`` and the
# ``await self._session.commit()``, insert:
#
#     await publish_event(
#         self._session,
#         EventName.APPOINTMENT_STARTED,
#         branch_id   = updated.branch_id,
#         entity_type = "Appointment",
#         entity_id   = updated.id,
#         payload     = {
#             "appointment_id":  str(updated.id),
#             "patient_id":      str(updated.patient_id),
#             "branch_id":       str(updated.branch_id),
#             "started_at_iso":  updated.consultation_started_at.isoformat() if updated.consultation_started_at else None,
#             "doctor_id":       str(updated.doctor_id) if updated.doctor_id else None,
#         },
#     )


# ── Hunk 5: transition_status() ───────────────────────────────────────────
# This is the critical one — it's the path for COMPLETED, NO_SHOW,
# CANCELLED. In ``async def transition_status(...)``, between
# ``updated = await self._repo.transition_status(...)`` and
# ``await self._session.commit()``, insert:
#
#     # Map terminal status transitions to domain events. Non-terminal
#     # transitions (BOOKED → CONFIRMED for example) currently have no
#     # event consumer, so we don't publish.
#     _terminal_event_map = {
#         "COMPLETED": EventName.APPOINTMENT_COMPLETED,
#         "NO_SHOW":   EventName.APPOINTMENT_NO_SHOW,
#         "CANCELLED": EventName.APPOINTMENT_CANCELLED,
#     }
#     _ev = _terminal_event_map.get(data.status)
#     if _ev is not None:
#         from datetime import datetime, timezone as _tz
#         _now_iso = datetime.now(_tz.utc).isoformat()
#         _payload = {
#             "appointment_id": str(updated.id),
#             "patient_id":     str(updated.patient_id),
#             "branch_id":      str(updated.branch_id),
#         }
#         if data.status == "COMPLETED":
#             _payload.update({
#                 "completed_at_iso": _now_iso,
#                 "doctor_id":        str(updated.doctor_id) if updated.doctor_id else None,
#                 "treatment_type":   updated.treatment_type,
#             })
#         elif data.status == "NO_SHOW":
#             _payload.update({
#                 "marked_at_iso":  _now_iso,
#                 "deposit_amount": float(updated.deposit_amount or 0),
#                 "deposit_paid":   bool(getattr(updated, "deposit_paid", False)),
#             })
#         elif data.status == "CANCELLED":
#             _payload.update({
#                 "cancelled_at_iso":    _now_iso,
#                 "cancellation_reason": data.cancellation_reason,
#             })
#         await publish_event(
#             self._session,
#             _ev,
#             branch_id   = updated.branch_id,
#             entity_type = "Appointment",
#             entity_id   = updated.id,
#             payload     = _payload,
#         )


# ── Hunk 6: payment_tasks.py — appointment.confirmed ──────────────────────
# Wire APPOINTMENT_CONFIRMED at the place where the Razorpay webhook
# promotes a BOOKED appointment to CONFIRMED. In
# ``backend/app/tasks/payment_tasks.py`` around line 235:
#
#     if appt.status == AppointmentStatus.BOOKED:
#         appt.status = AppointmentStatus.CONFIRMED
#         appt.deposit_paid = True
# +       await publish_event(
# +           session,
# +           EventName.APPOINTMENT_CONFIRMED,
# +           branch_id   = appt.branch_id,
# +           entity_type = "Appointment",
# +           entity_id   = appt.id,
# +           payload     = {
# +               "appointment_id": str(appt.id),
# +               "patient_id":     str(appt.patient_id),
# +               "branch_id":      str(appt.branch_id),
# +               "deposit_paid":   True,
# +           },
# +       )
#
# Add the matching import at the top of payment_tasks.py:
#     from app.events import EventName, publish_event


# ── Hunk 7: customer/appointments.py — patient-side cancel ────────────────
# In ``backend/app/api/v1/customer/appointments.py`` around line 272 where
# a customer self-cancels, add a publish_event(EventName.APPOINTMENT_CANCELLED, ...)
# directly before the existing ``await db.commit()``. See Hunk 5 for the
# payload shape.


# ── Hunk 8: customer/booking.py — confirmation path ───────────────────────
# In ``backend/app/api/v1/customer/booking.py`` around line 551 where
# ``appointment.status = AppointmentStatus.CONFIRMED`` runs, publish
# APPOINTMENT_CONFIRMED with ``deposit_paid=False`` (this path is the
# zero-deposit auto-confirm).
