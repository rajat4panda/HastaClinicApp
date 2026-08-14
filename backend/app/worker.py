"""
HASTA — Celery application factory — Step 15 + P2-01.
payment_tasks module added for Razorpay webhook handling.
"""
from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery(
    "hasta",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.tasks.reminder_tasks",     # Steps 6, 8, 12
        "app.tasks.automation_tasks",   # Step 13
        "app.tasks.zoho_tasks",         # Step 15
        "app.tasks.payment_tasks",      # P2-01
        "app.tasks.callback_tasks",     # P2-08
        "app.tasks.pdf_tasks",          # P3-13 / P3-14
        "app.tasks.watermark_tasks",    # P3-02 Turn 2
        "app.tasks.gdpr_tasks",         # S2.4 — anonymization sweep
        "app.tasks.lead_sla_tasks",     # S5 — stale lead alerts
        "app.tasks.ad_sync_tasks",      # S6 — Meta/Google spend sync
        "app.tasks.quote_tasks",        # S7 — quote PDF, share, expiry
        "app.tasks.emi_tasks",          # S9-02 — daily Razorpay catalogue refresh
        "app.tasks.membership_tasks",   # S9-09 — expiry sweep + renewal reminders
        "app.tasks.progress_alert_tasks",  # S11 — nightly progress alert detection
        "app.tasks.lead_scoring_tasks",     # S12 — nightly lead-score decay sweep
        "app.tasks.recommendations_tasks",  # S15 — daily rec sweep + weekly CF rebuild
        "app.tasks.marketing_tasks",        # S16 — campaign engine ticks
        "app.tasks.allocation_tasks",       # S17-A — idle-lead reassignment sweep
        "app.tasks.whatsapp_tasks",         # S29 — inbound WhatsApp → lead
        # ── S34: modules that existed on disk but were never imported ───────
        # Celery only registers tasks in modules it imports. A task module
        # absent from this list fails SILENTLY: .delay() enqueues a message
        # no worker can resolve, and Beat entries never fire. These seven
        # were orphaned across earlier sprints.
        "app.tasks.event_tasks",            # S34 — event dispatcher (11 subsystems)
        "app.tasks.aftercare_tasks",        # S34 — post-treatment follow-ups
        "app.tasks.consent_tasks",          # S34 — consent PDF rendering
        "app.tasks.package_upsell_tasks",   # S34 — upsell delivery
        "app.tasks.po_draft_tasks",         # S34 — reorder PO drafting
        "app.tasks.refund_tasks",           # S34 — no-show forfeiture refunds
        "app.tasks.report_schedule_tasks",  # S34 — scheduled report delivery
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Kolkata",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_routes={
        "app.tasks.reminder_tasks.*":   {"queue": "reminders"},
        "app.tasks.automation_tasks.*": {"queue": "default"},
        "app.tasks.zoho_tasks.*":       {"queue": "zoho_sync"},
        "app.tasks.payment_tasks.*":    {"queue": "payments"},   # ← dedicated
        "app.tasks.callback_tasks.*":  {"queue": "default"},    # P2-08
        "app.tasks.watermark_tasks.watermark_photo":             {"queue": "pdf_gen"},  # P3-02 Turn 2
        "app.tasks.watermark_tasks.sweep_pending_watermarks":    {"queue": "default"},  # P3-02 Turn 2
        "app.tasks.watermark_tasks.retrofit_backfilled_photos":  {"queue": "default"},  # P3-02 Turn 2
        "app.tasks.gdpr_tasks.*":                                {"queue": "default"},  # S2.4
        "app.tasks.lead_sla_tasks.*":                            {"queue": "default"},  # S5
        "app.tasks.allocation_tasks.*":                          {"queue": "default"},  # S17-A
        # ── S34 routes ──────────────────────────────────────────────────────
        # event_tasks.run_dispatcher is a LONG-RUNNING task. It must not sit
        # on `default` or it will occupy a worker slot forever and starve
        # every other default-queue task. It gets its own queue with a
        # dedicated worker (see docker-compose celery_dispatcher).
        "app.tasks.event_tasks.run_dispatcher":            {"queue": "dispatcher"},
        "app.tasks.event_tasks.replay_unconsumed_events":  {"queue": "default"},
        "app.tasks.event_tasks.prune_old_events":          {"queue": "default"},
        "app.tasks.aftercare_tasks.*":                     {"queue": "reminders"},
        "app.tasks.package_upsell_tasks.*":                {"queue": "reminders"},
        "app.tasks.consent_tasks.*":                       {"queue": "pdf_gen"},
        "app.tasks.report_schedule_tasks.*":               {"queue": "pdf_gen"},
        "app.tasks.po_draft_tasks.*":                      {"queue": "default"},
        "app.tasks.refund_tasks.*":                        {"queue": "payments"},
    },
)

celery_app.conf.beat_schedule = {
    # ── Appointment reminders ─────────────────────────────────────────────────
    # Run every 10 min so no appointment falls outside the ±30-min detection
    # window. DB flags (reminder_24h_sent / reminder_2h_sent) prevent double-
    # sending if multiple runs overlap the same appointment's window.
    "send-24h-reminders": {
        "task":     "app.tasks.reminder_tasks.send_appointment_reminders",
        "schedule": crontab(minute="*/10"),
        "kwargs":   {"hours_ahead": 24},
    },
    "send-2h-reminders": {
        "task":     "app.tasks.reminder_tasks.send_appointment_reminders",
        "schedule": crontab(minute="*/10"),
        "kwargs":   {"hours_ahead": 2},
    },
    "expire-slot-locks": {
        "task":     "app.tasks.reminder_tasks.expire_slot_locks",
        "schedule": crontab(minute="*/5"),
    },

    # ── Clinical follow-ups ───────────────────────────────────────────────────
    "send-follow-up-reminders": {
        "task":     "app.tasks.reminder_tasks.send_follow_up_reminders",
        "schedule": crontab(hour=9, minute=0),
    },

    # ── Package notifications ─────────────────────────────────────────────────
    "send-package-expiry-warnings": {
        "task":     "app.tasks.reminder_tasks.send_package_expiry_warnings",
        "schedule": crontab(hour=10, minute=0),
    },
    "send-package-upsell-nudges": {
        "task":     "app.tasks.reminder_tasks.send_package_upsell_nudges",
        "schedule": crontab(hour=10, minute=30),
    },

    # ── Automation engine ─────────────────────────────────────────────────────
    "evaluate-automation-rules": {
        "task":     "app.tasks.automation_tasks.evaluate_automation_rules",
        "schedule": crontab(minute="*/5"),
    },

    # ── Zoho Books sync (Step 15) — every 15 minutes ──────────────────────────
    "zoho-sync-paid-invoices": {
        "task":     "app.tasks.zoho_tasks.sync_paid_invoices",
        "schedule": crontab(minute="*/15"),
    },
    "zoho-retry-failed-syncs": {
        "task":     "app.tasks.zoho_tasks.retry_failed_zoho_syncs",
        "schedule": crontab(minute="*/15"),
    },

    # ── Watermark catch-up (P3-02 Turn 2) ────────────────────────────────────
    # Re-enqueues any photo still in watermark_status=PENDING — covers the
    # case where upload_photo committed the ClinicalPhoto row but the
    # .delay() call failed (broker outage, worker crash). The watermark
    # task is idempotent on status so double-enqueues are safe.
    "sweep-pending-watermarks": {
        "task":     "app.tasks.watermark_tasks.sweep_pending_watermarks",
        "schedule": crontab(minute="*/15"),
    },

    # ── GDPR anonymization sweep (S2.4) ──────────────────────────────────────
    # Hourly at :05. Picks up GDPRDeletionRequest rows whose
    # scheduled_anonymization_at is in the past and dispatches anonymize_one
    # for each. Anonymization is idempotent, so a re-delivery is safe.
    "gdpr-anonymization-sweep": {
        "task":     "app.tasks.gdpr_tasks.sweep_due_deletions",
        "schedule": crontab(minute="5"),
    },

    # ── Lead SLA sweep (S5) ──────────────────────────────────────────────────
    # Every 2 hours during business hours (09:00–21:00 IST). Walks the leads
    # table for stale rows, alerts the owner / branch manager. Built-in
    # 24h throttle prevents alert storms.
    "lead-sla-sweep": {
        "task":     "app.tasks.lead_sla_tasks.sweep_stale_leads",
        "schedule": crontab(minute="0", hour="9-21/2"),
    },

    # ── Idle-lead reassignment sweep (S17-A) ─────────────────────────────────
    # Every 2 hours during business hours, offset :30 from the SLA sweep so
    # the two lead sweeps never contend. Only acts on rules that opted in
    # via reassign_idle_hours; default rules never rotate leads.
    "lead-idle-reassign-sweep": {
        "task":     "app.tasks.allocation_tasks.sweep_idle_leads",
        "schedule": crontab(minute="30", hour="9-21/2"),
    },

    # ── Ad spend sync (S6) ───────────────────────────────────────────────────
    # Daily at 02:30 IST. Pulls yesterday's spend for every ACTIVE / FIXTURE
    # account. 02:30 is late enough that Meta and Google have finalised
    # yesterday's numbers but early enough that the morning dashboard is
    # current.
    "ad-spend-sync-daily": {
        "task":     "app.tasks.ad_sync_tasks.sync_ad_spend_yesterday",
        "schedule": crontab(minute="30", hour="2"),
    },

    # ── Quote expiry sweep (S7) ──────────────────────────────────────────────
    # Daily at 03:00 IST. Walks SENT/VIEWED quotes whose valid_until has
    # passed and marks them EXPIRED. Idempotent. Runs after the ad sync
    # so the morning dashboard sees consistent state.
    "quote-expiry-sweep": {
        "task":     "app.tasks.quote_tasks.expire_quotes",
        "schedule": crontab(minute="0", hour="3"),
    },

    # ── EMI catalogue refresh (S9-02) ────────────────────────────────────────
    # Daily at 04:00 IST. Pulls the merchant's enabled EMI methods from
    # Razorpay and caches the catalogue in Redis. The customer-facing
    # /emi-options endpoint reads from this cache rather than calling
    # Razorpay per-request. Skipped silently in FIXTURE / DISABLED modes.
    "emi-catalogue-refresh": {
        "task":     "emi.refresh_catalogue",
        "schedule": crontab(minute="0", hour="4"),
    },

    # ── Memberships — expire sweep (S9-09) ───────────────────────────────────
    # Daily at 02:00 IST. Walks ACTIVE subscriptions whose end_date has
    # passed and flips them to EXPIRED. Idempotent. Runs early so the
    # morning dashboard reflects current state.
    "memberships-expire-sweep": {
        "task":     "memberships.sweep_expire",
        "schedule": crontab(minute="0", hour="2"),
    },

    # ── Memberships — renewal reminders (S9-09) ──────────────────────────────
    # Daily at 09:00 IST. Sends WhatsApp at T-7d and T-1d before end_date.
    # Each window only fires once per subscription thanks to the
    # renewal_reminder_t{7,1}_sent_at columns.
    "memberships-renewal-reminders": {
        "task":     "memberships.send_renewal_reminders",
        "schedule": crontab(minute="0", hour="9"),
    },

    # ── Clinical progress alert sweep (S11) ──────────────────────────────────
    # Nightly at 02:15 IST. Walks every patient who had a measurement in
    # the last 90 days; runs the pure detector (plateau / no-change /
    # adherence / rapid-loss) and persists OPEN alerts. Each new alert
    # publishes progress.alert_raised, which the automation handler then
    # routes through the rule engine.
    "progress-detect-nightly": {
        "task":     "tasks.detect_progress_alerts_all_branches",
        "schedule": crontab(minute="15", hour="2"),
    },

    # ── Lead score decay sweep (S12) ─────────────────────────────────────────
    # Nightly at 03:30 IST. Recomputes scores for every open lead — the
    # mutation-driven hooks already cover staff-action changes; this
    # catches *time-driven* score changes (recency decay, stuck-in-NEW
    # 7-day penalty kicking in, no-activity-30d penalty).
    # 03:30 staggers behind ad-sync (02:30), quote-expiry (03:00), and
    # progress-detect (02:15) so nightly load is spread across the
    # quiet hours rather than spiking at midnight.
    "lead-scoring-decay-sweep": {
        "task":     "tasks.lead_scoring_sweep_all_branches",
        "schedule": crontab(minute="30", hour="3"),
    },

    # ── Recommendation engine (S15) ─────────────────────────────────────────
    # 04:00 IST — daily sweep that walks every eligible patient per branch
    # and refreshes the rule + CF recs. Eligibility gate is strict by
    # default: ≥5 completed appointments + ≥1 progress measurement, but
    # configurable per branch via /branches/{bid}/recommendations/settings.
    # Sits at 04:00, comfortably behind the lead-scoring decay (03:30).
    "recommendations-sweep-daily": {
        "task":     "recommendations.sweep",
        "schedule": crontab(minute="0", hour="4"),
    },
    # Hourly: move SNOOZED → OPEN when snoozed_until has passed; mark
    # overdue recs EXPIRED. Cheap; runs in seconds.
    "recommendations-resurface-hourly": {
        "task":     "recommendations.resurface_snoozed",
        "schedule": crontab(minute="0"),
    },
    # Weekly Sunday 03:30 — rebuild the (patient × service) cosine matrix
    # per branch. Item-item neighbours are stable; daily would be wasteful.
    "recommendations-rebuild-cf": {
        "task":     "recommendations.rebuild_cf_matrix",
        "schedule": crontab(minute="30", hour="3", day_of_week="sun"),
    },

    # ── Marketing automation engine (S16) ───────────────────────────────────
    # Process IN_PROGRESS enrollments whose next_step_due_at has passed.
    # 5-min cadence is plenty for a marketing engine; no patient sees the
    # difference between a campaign step landing at 10:00 vs 10:04.
    "marketing-process-due-steps": {
        "task":     "marketing.process_due_steps",
        "schedule": crontab(minute="*/5"),
    },
    # Daily 08:00 IST — enrol patients whose birthday matches an active
    # CRON-with-cron_kind=birthday campaign's window. Sits comfortably
    # outside the nightly maintenance window (02:00-04:00) so a CRON
    # birthday campaign doesn't compete with the recommendation sweep.
    "marketing-scan-birthdays": {
        "task":     "marketing.scan_birthday_campaigns",
        "schedule": crontab(minute="0", hour="8"),
    },
    # Daily 06:00 IST — re-evaluate segment-driven CRON campaigns and
    # enrol newly-matching patients (e.g. "lapsed 90+ days" rolls forward
    # each night as more patients cross the threshold).
    "marketing-cron-segment-refresh": {
        "task":     "marketing.cron_segment_refresh",
        "schedule": crontab(minute="0", hour="6"),
    },

    # ═════════════════════════════════════════════════════════════════════════
    #  S34 — schedules for the previously-orphaned modules
    # ═════════════════════════════════════════════════════════════════════════

    # ── Event dispatcher safety net (P5-01) ─────────────────────────────────
    # The long-running run_dispatcher is started by the worker_ready signal.
    # This is the belt-and-braces net: if the dispatcher died and was not
    # restarted, this drains the domain_events backlog. Idempotent — each
    # event sets consumed_at, so a second pass sees nothing.
    "events-replay-unconsumed": {
        "task":     "app.tasks.event_tasks.replay_unconsumed_events",
        "schedule": crontab(minute="*/2"),
    },
    # Daily 03:45 IST — retention prune. Sits behind quote-expiry (03:00) and
    # lead-scoring (03:30).
    "events-prune-old": {
        "task":     "app.tasks.event_tasks.prune_old_events",
        "schedule": crontab(minute="45", hour="3"),
    },

    # ── Aftercare follow-ups ────────────────────────────────────────────────
    # Hourly on the half-hour. The task self-filters on due_at, so the
    # cadence only bounds delivery latency, not correctness.
    "aftercare-send-due": {
        "task":     "app.tasks.aftercare_tasks.send_due_followups",
        "schedule": crontab(minute="30"),
    },

    # ── Consent PDF catch-up ────────────────────────────────────────────────
    # generate_consent_pdf is enqueued inline on signature. This sweep catches
    # rows whose .delay() was lost (broker blip, worker restart) — same
    # pattern as sweep_pending_watermarks. Consent records are a compliance
    # artefact; they must not depend on a single enqueue succeeding.
    "consents-sweep-unrendered": {
        "task":     "app.tasks.consent_tasks.sweep_unrendered_consents",
        "schedule": crontab(minute="*/20"),
    },

    # ── Scheduled report delivery ───────────────────────────────────────────
    # Every minute: the model docstring specifies */1. dispatch_due_schedules
    # is a cheap indexed lookup that fans out to fire_scheduled_report.
    "reports-dispatch-due": {
        "task":     "app.tasks.report_schedule_tasks.dispatch_due_schedules",
        "schedule": crontab(minute="*"),
    },

    # ── Reorder PO drafting ─────────────────────────────────────────────────
    # Daily 07:00 IST — before the clinic day starts, so the inventory manager
    # finds drafts waiting rather than generating them mid-shift.
    "inventory-draft-reorder-pos": {
        "task":     "app.tasks.po_draft_tasks.draft_reorder_pos",
        "schedule": crontab(minute="0", hour="7"),
    },
}
