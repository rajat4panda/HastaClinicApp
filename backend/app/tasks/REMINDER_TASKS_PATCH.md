"""Patch instructions: add ``send_no_show_rebook_message`` task (P5-03).

Append the function below to ``backend/app/tasks/reminder_tasks.py``.
Pattern mirrors ``send_booking_confirmation_task`` — load the
appointment + relations, build the message payload, dispatch via
``CommsService``.

The task lives in ``reminder_tasks.py`` alongside the other patient-
facing message tasks rather than in a new file because:

* It shares the same Celery queue (``reminders``).
* It uses the same DB session pattern, the same ``CommsService``
  client, and the same logging tags.
* Splitting one task into its own module would create a bookkeeping
  burden without a clear payoff.

Required imports at top of reminder_tasks.py (most are likely already
imported — check before adding):

    from app.db.models.appointment_deposit_forfeiture import (
        AppointmentDepositForfeiture,
    )
    from app.comms.templates import no_show_rebook
"""

# Append to backend/app/tasks/reminder_tasks.py:
"""
# ── No-show rebook nudge (P5-03) ──────────────────────────────────────────────

@celery_app.task(
    name=\"app.tasks.reminder_tasks.send_no_show_rebook_message\",
    bind=True,
    max_retries=3,
    default_retry_delay=120,
)
def send_no_show_rebook_message(self, appointment_id: str):
    '''Send a WhatsApp/SMS rebook nudge after an appointment is marked NO_SHOW.

    Triggered by P5-03 handler. Does not retry on missing appointment
    (clearly a logic error — the handler should not have enqueued); does
    retry on transient comms errors per Celery defaults.
    '''
    return _run_async(_send_no_show_rebook_async(appointment_id))


async def _send_no_show_rebook_async(appointment_id: str):
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.core.config import settings
    from app.db.models.appointment import Appointment
    from app.db.models.appointment_deposit_forfeiture import (
        AppointmentDepositForfeiture,
    )
    from app.comms.service import CommsService
    from app.comms.templates import no_show_rebook

    async with async_session_factory() as session:
        result = await session.execute(
            select(Appointment)
            .options(
                selectinload(Appointment.patient),
                selectinload(Appointment.branch),
            )
            .where(Appointment.id == appointment_id)
        )
        appt = result.scalars().first()
        if not appt:
            logger.warning(
                'send_no_show_rebook: appointment %s not found', appointment_id,
            )
            return {'status': 'not_found'}

        patient = appt.patient
        if not patient or not patient.phone:
            logger.warning(
                'send_no_show_rebook: no patient/phone for %s', appointment_id,
            )
            return {'status': 'no_patient'}

        branch_name = appt.branch.name if appt.branch else 'HASTA Clinic'
        date_str    = appt.appointment_date.strftime('%A, %-d %B %Y')
        time_str    = appt.start_time.strftime('%-I:%M %p')

        # Forfeiture record (if any) supplies the deposit-policy paragraph
        # in the message. Loaded separately because the relationship FK
        # is on the forfeiture table, not the appointment.
        forfeiture_row = await session.execute(
            select(AppointmentDepositForfeiture).where(
                AppointmentDepositForfeiture.appointment_id == appointment_id,
            )
        )
        forfeiture = forfeiture_row.scalars().first()

        forfeit_amount = None
        refund_amount  = None
        if forfeiture is not None and forfeiture.deposit_amount > 0:
            forfeit_amount = forfeiture.forfeited_amount
            refund_amount  = forfeiture.refundable_amount

        # Deep-link to the customer rebook flow. The booking page reads
        # ?service_id=&doctor_id= URL params and pre-fills the wizard.
        # PUBLIC_BASE_URL is the customer-facing domain (e.g.
        # https://my.hasta.in).
        rebook_url = (
            f'{getattr(settings, \"PUBLIC_BASE_URL\", \"https://my.hasta.in\")}'
            f'/customer/book?prefill_appointment_id={appointment_id}'
        )

        msg = no_show_rebook(
            patient_name   = patient.full_name,
            clinic_name    = branch_name,
            date_str       = date_str,
            time_str       = time_str,
            rebook_url     = rebook_url,
            forfeit_amount = forfeit_amount,
            refund_amount  = refund_amount,
        )

        comms = CommsService()
        result = await comms.dispatch(
            patient_phone = patient.phone,
            patient_email = patient.email,
            message       = msg,
        )
        logger.info(
            'send_no_show_rebook: dispatched for appointment %s — channel=%s success=%s',
            appointment_id, getattr(result, 'channel', 'unknown'),
            getattr(result, 'success', False),
        )
        return {
            'status':  'dispatched',
            'channel': getattr(result, 'channel', 'unknown'),
            'success': getattr(result, 'success', False),
        }
"""
