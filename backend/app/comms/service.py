"""
app/comms/service.py — Step 12

CommsService:
  • Builds WABA / Twilio / SendGrid clients from settings
  • Selects channel based on priority (WABA → SMS → email)
  • Writes every send attempt to a Redis log (7-day TTL, 500-entry ring buffer per branch)
  • Exposes async send_* helpers used by Celery tasks and the REST router

Channel priority:
  Clinical (reminders, follow-ups)  → WABA first, SMS fallback
  Transactional (receipts, booking) → WABA first, email fallback
  Internal (stock alerts)           → email only
"""
from __future__ import annotations

import datetime
import json
import logging
from typing import Optional
from uuid import UUID

from app.comms.clients import SendGridClient, TwilioClient, WABAClient, SendResult
from app.comms.templates import (
    MessagePayload,
    appointment_confirmed,
    appointment_cancelled,
    appointment_reminder,
    follow_up_reminder,
    package_expiry_warning,
    package_80pct_used,
    payment_receipt,
    low_stock_alert,
)

logger = logging.getLogger(__name__)

_LOG_KEY_PREFIX = "comms:log"
_LOG_TTL        = 60 * 60 * 24 * 7   # 7 days
_LOG_MAX        = 500                  # ring-buffer entries per branch


def _build_clients():
    """Lazily import settings to avoid circular imports at module load time."""
    from app.core.config import settings
    waba   = WABAClient(settings.WABA_TOKEN, settings.WABA_PHONE_NUMBER_ID)
    twilio = TwilioClient(
        getattr(settings, "TWILIO_ACCOUNT_SID", ""),
        getattr(settings, "TWILIO_AUTH_TOKEN",  ""),
        getattr(settings, "TWILIO_FROM_NUMBER", ""),
    )
    sg = SendGridClient(
        getattr(settings, "SENDGRID_API_KEY",    ""),
        getattr(settings, "SENDGRID_FROM_EMAIL", ""),
    )
    return waba, twilio, sg


class CommsService:
    def __init__(self) -> None:
        self._waba, self._twilio, self._sg = _build_clients()

    # ── Public channel-send helpers ───────────────────────────────────────────

    async def send_whatsapp(self, to_phone: str, body: str) -> SendResult:
        return await self._waba.send_text(to_phone, body)

    async def send_sms(self, to_phone: str, body: str) -> SendResult:
        return await self._twilio.send_sms(to_phone, body)

    async def send_email(
        self, to_email: str, to_name: str, subject: str, html_body: str
    ) -> SendResult:
        return await self._sg.send_email(to_email, to_name, subject, html_body)

    # ── High-level event dispatchers ──────────────────────────────────────────

    async def dispatch(
        self,
        payload:    MessagePayload,
        to_phone:   Optional[str] = None,
        to_email:   Optional[str] = None,
        to_name:    str = "",
        branch_id:  Optional[str] = None,
        prefer_email: bool = False,
    ) -> SendResult:
        """
        Send a message via the best available channel.
        Logs every attempt to Redis.
        """
        result: Optional[SendResult] = None

        if prefer_email:
            # Transactional (receipts) — email first
            if to_email:
                result = await self._sg.send_email(
                    to_email, to_name, payload.email_subject, payload.email_html
                )
            if not result or not result.success:
                if to_phone:
                    result = await self._waba.send_text(to_phone, payload.whatsapp_text)
            if not result or not result.success:
                if to_phone:
                    result = await self._twilio.send_sms(to_phone, payload.sms_text)
        else:
            # Clinical (reminders) — WABA first, then SMS, then email
            if to_phone:
                result = await self._waba.send_text(to_phone, payload.whatsapp_text)
            if not result or not result.success:
                if to_phone:
                    result = await self._twilio.send_sms(to_phone, payload.sms_text)
            if not result or not result.success:
                if to_email:
                    result = await self._sg.send_email(
                        to_email, to_name, payload.email_subject, payload.email_html
                    )

        if result is None:
            result = SendResult(
                channel="none", success=False,
                error="No phone or email available for this contact",
            )

        await self._log(branch_id, payload.event, to_phone, to_email, result)
        return result

    # ── Specific event methods (called from tasks and router) ─────────────────

    async def send_appointment_reminder(
        self,
        patient_name: str,
        patient_phone: Optional[str],
        patient_email: Optional[str],
        clinic_name:  str,
        date_str:     str,
        time_str:     str,
        doctor_name:  Optional[str],
        hours_ahead:  int,
        branch_id:    Optional[str] = None,
    ) -> SendResult:
        payload = appointment_reminder(
            patient_name=patient_name, clinic_name=clinic_name,
            date_str=date_str, time_str=time_str,
            doctor_name=doctor_name, hours_ahead=hours_ahead,
        )
        return await self.dispatch(
            payload, to_phone=patient_phone, to_email=patient_email,
            to_name=patient_name, branch_id=branch_id,
        )

    async def send_booking_confirmation(
        self,
        patient_name:     str,
        patient_phone:    Optional[str],
        patient_email:    Optional[str],
        clinic_name:      str,
        date_str:         str,
        time_str:         str,
        doctor_name:      Optional[str],
        queue_token:      Optional[int],
        prep_instructions: Optional[str] = None,  # P2-12
        branch_id:        Optional[str] = None,
    ) -> SendResult:
        payload = appointment_confirmed(
            patient_name=patient_name, clinic_name=clinic_name,
            date_str=date_str, time_str=time_str,
            doctor_name=doctor_name, queue_token=queue_token,
            prep_instructions=prep_instructions,
        )
        return await self.dispatch(
            payload, to_phone=patient_phone, to_email=patient_email,
            to_name=patient_name, branch_id=branch_id,
        )

    async def send_cancellation_notice(
        self,
        patient_name:  str,
        patient_phone: Optional[str],
        patient_email: Optional[str],
        clinic_name:   str,
        date_str:      str,
        time_str:      str,
        reason:        Optional[str],
        branch_id:     Optional[str] = None,
    ) -> SendResult:
        payload = appointment_cancelled(
            patient_name=patient_name, clinic_name=clinic_name,
            date_str=date_str, time_str=time_str, reason=reason,
        )
        return await self.dispatch(
            payload, to_phone=patient_phone, to_email=patient_email,
            to_name=patient_name, branch_id=branch_id,
        )

    async def send_follow_up_reminder(
        self,
        patient_name:  str,
        patient_phone: Optional[str],
        patient_email: Optional[str],
        clinic_name:   str,
        doctor_name:   Optional[str],
        days_since:    int,
        branch_id:     Optional[str] = None,
    ) -> SendResult:
        payload = follow_up_reminder(
            patient_name=patient_name, clinic_name=clinic_name,
            doctor_name=doctor_name, days_since=days_since,
        )
        return await self.dispatch(
            payload, to_phone=patient_phone, to_email=patient_email,
            to_name=patient_name, branch_id=branch_id,
        )

    async def send_package_expiry_warning(
        self,
        patient_name:   str,
        patient_phone:  Optional[str],
        patient_email:  Optional[str],
        clinic_name:    str,
        package_name:   str,
        sessions_left:  int,
        days_to_expiry: int,
        branch_id:      Optional[str] = None,
    ) -> SendResult:
        payload = package_expiry_warning(
            patient_name=patient_name, clinic_name=clinic_name,
            package_name=package_name, sessions_left=sessions_left,
            days_to_expiry=days_to_expiry,
        )
        return await self.dispatch(
            payload, to_phone=patient_phone, to_email=patient_email,
            to_name=patient_name, branch_id=branch_id,
        )

    async def send_package_upsell(
        self,
        patient_name:  str,
        patient_phone: Optional[str],
        patient_email: Optional[str],
        clinic_name:   str,
        package_name:  str,
        sessions_left: int,
        branch_id:     Optional[str] = None,
    ) -> SendResult:
        payload = package_80pct_used(
            patient_name=patient_name, clinic_name=clinic_name,
            package_name=package_name, sessions_left=sessions_left,
        )
        return await self.dispatch(
            payload, to_phone=patient_phone, to_email=patient_email,
            to_name=patient_name, branch_id=branch_id,
        )

    async def send_payment_receipt(
        self,
        patient_name:   str,
        patient_phone:  Optional[str],
        patient_email:  Optional[str],
        clinic_name:    str,
        invoice_number: str,
        amount:         str,
        receipt_number: Optional[str],
        date_str:       str,
        branch_id:      Optional[str] = None,
    ) -> SendResult:
        payload = payment_receipt(
            patient_name=patient_name, clinic_name=clinic_name,
            invoice_number=invoice_number, amount=amount,
            receipt_number=receipt_number, date_str=date_str,
        )
        return await self.dispatch(
            payload, to_phone=patient_phone, to_email=patient_email,
            to_name=patient_name, branch_id=branch_id,
            prefer_email=True,
        )

    async def send_low_stock_alert(
        self,
        manager_name:  str,
        manager_email: Optional[str],
        branch_name:   str,
        items:         list[dict],
        branch_id:     Optional[str] = None,
    ) -> SendResult:
        payload = low_stock_alert(
            manager_name=manager_name, branch_name=branch_name, items=items
        )
        result: Optional[SendResult] = None
        if manager_email:
            result = await self._sg.send_email(
                manager_email, manager_name, payload.email_subject, payload.email_html
            )
        if not result or not result.success:
            result = SendResult(channel="none", success=False,
                                error="No manager email configured")
        await self._log(branch_id, payload.event, None, manager_email, result)
        return result

    # ── Channel health check ──────────────────────────────────────────────────

    def channel_status(self) -> dict:
        from app.core.config import settings
        return {
            "whatsapp": {
                "configured": self._waba._ready,
                "phone_number_id": settings.WABA_PHONE_NUMBER_ID[:6] + "…"
                                   if settings.WABA_PHONE_NUMBER_ID else None,
            },
            "sms": {
                "configured": self._twilio._ready,
                "from_number": getattr(settings, "TWILIO_FROM_NUMBER", None),
            },
            "email": {
                "configured": self._sg._ready,
                "from_email": getattr(settings, "SENDGRID_FROM_EMAIL", None),
            },
        }

    # ── Redis log ─────────────────────────────────────────────────────────────

    async def _log(
        self,
        branch_id:  Optional[str],
        event:      str,
        to_phone:   Optional[str],
        to_email:   Optional[str],
        result:     SendResult,
    ) -> None:
        try:
            from app.core.redis_client import get_redis
            redis = await get_redis()
            key   = f"{_LOG_KEY_PREFIX}:{branch_id or 'global'}"
            entry = json.dumps({
                "ts":      datetime.datetime.utcnow().isoformat(),
                "event":   event,
                "channel": result.channel,
                "success": result.success,
                "to":      to_phone or to_email,
                "msg_id":  result.message_id,
                "error":   result.error,
            })
            pipe = redis.pipeline()
            pipe.lpush(key, entry)
            pipe.ltrim(key, 0, _LOG_MAX - 1)
            pipe.expire(key, _LOG_TTL)
            await pipe.execute()
        except Exception:
            logger.warning("Could not write comms log to Redis", exc_info=True)

    async def get_log(
        self, branch_id: Optional[str], limit: int = 50
    ) -> list[dict]:
        try:
            from app.core.redis_client import get_redis
            redis   = await get_redis()
            key     = f"{_LOG_KEY_PREFIX}:{branch_id or 'global'}"
            entries = await redis.lrange(key, 0, limit - 1)
            return [json.loads(e) for e in entries]
        except Exception:
            return []
