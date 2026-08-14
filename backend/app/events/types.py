"""Canonical event-name registry (P5-01).

Every event the platform publishes lives here. New events must:

1. Be added to the ``EventName`` enum below.
2. Have their payload shape documented in the docstring (this file is the
   contract — payload validators read it via ``EventName.expected_keys``).
3. Be registered by at least one publisher (see ``app.events.publisher``)
   AND have at least one test that asserts the publish call shape.

Naming convention: ``<entity>.<past_tense_verb>``. Past tense, because
events represent things that already happened. ``appointment.no_show``,
not ``appointment.notify_no_show``.

The string values are stable wire format — once an event name has been
published in production, **never rename it**. Add a new name and deprecate
the old one in code; the old name continues to exist for replay.
"""
from __future__ import annotations

from enum import Enum
from typing import FrozenSet


class EventName(str, Enum):
    # ── Appointment lifecycle ──────────────────────────────────────────────
    # payload: {appointment_id, patient_id, doctor_id, scheduled_at_iso,
    #           branch_id, channel}
    APPOINTMENT_BOOKED = "appointment.booked"
    # payload: {appointment_id, patient_id, branch_id, deposit_paid: bool}
    APPOINTMENT_CONFIRMED = "appointment.confirmed"
    # payload: {appointment_id, patient_id, branch_id, checked_in_at_iso,
    #           queue_token}
    APPOINTMENT_CHECKED_IN = "appointment.checked_in"
    # payload: {appointment_id, patient_id, branch_id, started_at_iso,
    #           doctor_id}
    APPOINTMENT_STARTED = "appointment.started"
    # payload: {appointment_id, patient_id, branch_id, completed_at_iso,
    #           doctor_id, treatment_type}
    APPOINTMENT_COMPLETED = "appointment.completed"
    # payload: {appointment_id, patient_id, branch_id, marked_at_iso,
    #           deposit_amount, deposit_paid: bool}
    APPOINTMENT_NO_SHOW = "appointment.no_show"
    # payload: {appointment_id, patient_id, branch_id, cancelled_at_iso,
    #           cancellation_reason}
    APPOINTMENT_CANCELLED = "appointment.cancelled"

    # ── Invoice & Payment ─────────────────────────────────────────────────
    # payload: {invoice_id, patient_id, branch_id, total, finalized_at_iso}
    INVOICE_FINALIZED = "invoice.finalized"
    # payload: {invoice_id, patient_id, branch_id, refunded_at_iso, payment_intent_id}
    # S14 — emitted by PaymentIntent.mark_refunded when the intent has an
    # ``invoice_id``. Subscribed by the staff-incentive engine to reverse
    # any accrued commission lines.
    INVOICE_REFUNDED = "invoice.refunded"
    # payload: {payment_id, invoice_id, patient_id, branch_id, amount,
    #           mode, captured_at_iso}
    PAYMENT_CAPTURED = "payment.captured"

    # ── Packages ──────────────────────────────────────────────────────────
    # payload: {patient_package_id, package_id, patient_id, branch_id,
    #           sessions_used, sessions_total}
    PACKAGE_SESSION_REDEEMED = "package.session_redeemed"
    # payload: {patient_package_id, package_id, patient_id, branch_id,
    #           sessions_used, sessions_total, percent_used}
    PACKAGE_80_USED = "package.80_used"

    # ── Inventory ─────────────────────────────────────────────────────────
    # payload: {item_id, branch_id, current_stock, reorder_level, item_name}
    STOCK_BELOW_PAR = "stock.below_par"
    # payload: {item_id, batch_id, branch_id, expiry_date_iso,
    #           qty_remaining, item_name}
    BATCH_EXPIRING_SOON = "batch.expiring_soon"

    # ── Clinical progress (S11-01) ────────────────────────────────────────
    # payload: {measurement_id, patient_id, branch_id, measured_on,
    #           source, weight_kg?, bmi?}
    PROGRESS_MEASUREMENT_CAPTURED = "progress.measurement_captured"
    # payload: {alert_id, patient_id, branch_id, alert_type,
    #           window_start, window_end, detail: {...}}
    PROGRESS_ALERT_RAISED         = "progress.alert_raised"
    # payload: {goal_id, patient_id, branch_id, target_date,
    #           target: {...}}
    PROGRESS_GOAL_ACHIEVED        = "progress.goal_achieved"

    # ── Lead scoring (S12-01) ─────────────────────────────────────────────
    # Fired only on UPWARD bucket transitions (COLD→WARM, WARM→HOT,
    # HOT→VERY_HOT). Downward transitions are intentionally silent to
    # avoid alert fatigue.
    # payload: {lead_id, branch_id, previous_bucket, new_bucket,
    #           score, factors: [...]}
    LEAD_SCORE_BUCKET_CROSSED     = "lead.score_bucket_crossed"

    # ── Recommendation engine ─────────────────────────────────────────────
    # S15. Emitted when the engine creates a NEW (not updated) HIGH-confidence
    # recommendation. No subscribers in v1 — published for future S15.5
    # WhatsApp upsell handlers to consume. The payload carries everything
    # needed without joining back to the recommendations table.
    # payload: {recommendation_id, patient_id, branch_id, recommendation_type}
    RECOMMENDATION_GENERATED      = "recommendation.generated"


# Subset that the legacy scheduled sweep also detects. The consumer logs
# (but does not double-fire) when both paths claim the same event — see
# ``app.events.dispatcher`` for the dedup rule.
LEGACY_SWEEP_DUPLICATES: FrozenSet[EventName] = frozenset({
    EventName.APPOINTMENT_NO_SHOW,
    EventName.APPOINTMENT_COMPLETED,
    EventName.STOCK_BELOW_PAR,
})


# The minimum set of payload keys the dispatcher refuses to enqueue
# without. Each event has a documented superset (see docstrings above);
# this is the *guaranteed* subset every consumer can rely on.
REQUIRED_PAYLOAD_KEYS: dict[EventName, FrozenSet[str]] = {
    EventName.APPOINTMENT_BOOKED:        frozenset({"appointment_id", "patient_id", "branch_id"}),
    EventName.APPOINTMENT_CONFIRMED:     frozenset({"appointment_id", "patient_id", "branch_id"}),
    EventName.APPOINTMENT_CHECKED_IN:    frozenset({"appointment_id", "patient_id", "branch_id"}),
    EventName.APPOINTMENT_STARTED:       frozenset({"appointment_id", "patient_id", "branch_id"}),
    EventName.APPOINTMENT_COMPLETED:     frozenset({"appointment_id", "patient_id", "branch_id"}),
    EventName.APPOINTMENT_NO_SHOW:       frozenset({"appointment_id", "patient_id", "branch_id"}),
    EventName.APPOINTMENT_CANCELLED:     frozenset({"appointment_id", "patient_id", "branch_id"}),
    EventName.INVOICE_FINALIZED:         frozenset({"invoice_id", "patient_id", "branch_id"}),
    EventName.INVOICE_REFUNDED:          frozenset({"invoice_id", "patient_id", "branch_id"}),
    EventName.PAYMENT_CAPTURED:          frozenset({"payment_id", "invoice_id", "branch_id"}),
    EventName.PACKAGE_SESSION_REDEEMED:  frozenset({"patient_package_id", "patient_id", "branch_id"}),
    EventName.PACKAGE_80_USED:           frozenset({"patient_package_id", "patient_id", "branch_id"}),
    EventName.STOCK_BELOW_PAR:           frozenset({"item_id", "branch_id"}),
    EventName.BATCH_EXPIRING_SOON:       frozenset({"item_id", "batch_id", "branch_id"}),
    EventName.PROGRESS_MEASUREMENT_CAPTURED: frozenset({
        "measurement_id", "patient_id", "branch_id",
    }),
    EventName.PROGRESS_ALERT_RAISED:         frozenset({
        "alert_id", "patient_id", "branch_id", "alert_type",
    }),
    EventName.PROGRESS_GOAL_ACHIEVED:        frozenset({
        "goal_id", "patient_id", "branch_id",
    }),
    EventName.LEAD_SCORE_BUCKET_CROSSED:     frozenset({
        "lead_id", "branch_id", "previous_bucket", "new_bucket", "score",
    }),
    EventName.RECOMMENDATION_GENERATED:      frozenset({
        "recommendation_id", "patient_id", "branch_id", "recommendation_type",
    }),
}
