"""
app/comms/clients.py — Step 12

Three channel clients, all built on httpx (already in requirements).
Each client degrades gracefully: if credentials are empty it logs a
warning and returns a no-op result instead of crashing.

WABAClient   — Meta WhatsApp Business Cloud API (v19.0)
TwilioClient — Twilio Messaging REST API
SendGridClient — SendGrid Mail Send v3 API
"""
from __future__ import annotations

import base64
import logging
from dataclasses import dataclass, field
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)


@dataclass
class SendResult:
    channel:  str
    success:  bool
    message_id: Optional[str] = None
    error:    Optional[str]   = None
    raw:      dict            = field(default_factory=dict)


# ── WhatsApp Business Cloud API ───────────────────────────────────────────────

class WABAClient:
    """
    Meta WhatsApp Business Cloud API.
    Docs: https://developers.facebook.com/docs/whatsapp/cloud-api/messages

    Handles two message types:
      • text  — free-form text (allowed within 24h reply window)
      • template — pre-approved template with named variables

    Normalises Indian phone numbers to E.164 (91XXXXXXXXXX → +91XXXXXXXXXX).
    """

    BASE_URL = "https://graph.facebook.com/v19.0"

    def __init__(self, token: str, phone_number_id: str) -> None:
        self._token   = token
        self._phone_id = phone_number_id
        self._ready   = bool(token and phone_number_id and
                             token != "REPLACE_WITH_WABA_ACCESS_TOKEN")

    @staticmethod
    def _e164(phone: str) -> str:
        digits = "".join(c for c in phone if c.isdigit())
        if len(digits) == 10:          # Indian mobile without country code
            digits = "91" + digits
        return "+" + digits

    async def send_text(self, to: str, body: str) -> SendResult:
        if not self._ready:
            logger.warning("WABA not configured — skipping WhatsApp text to %s", to)
            return SendResult(channel="whatsapp", success=False,
                              error="WABA credentials not configured")
        to_e164 = self._e164(to)
        payload = {
            "messaging_product": "whatsapp",
            "to": to_e164,
            "type": "text",
            "text": {"preview_url": False, "body": body},
        }
        return await self._post(payload, to_e164)

    async def send_template(
        self,
        to: str,
        template_name: str,
        language_code: str = "en",
        components: Optional[list[dict]] = None,
    ) -> SendResult:
        """
        Send a pre-approved template message.
        components example for body parameter substitution:
          [{"type": "body", "parameters": [{"type": "text", "text": "10:00 AM"}]}]
        """
        if not self._ready:
            logger.warning("WABA not configured — skipping template %s to %s",
                           template_name, to)
            return SendResult(channel="whatsapp", success=False,
                              error="WABA credentials not configured")
        to_e164 = self._e164(to)
        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "to": to_e164,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code},
            },
        }
        if components:
            payload["template"]["components"] = components
        return await self._post(payload, to_e164)

    async def _post(self, payload: dict, to: str) -> SendResult:
        url = f"{self.BASE_URL}/{self._phone_id}/messages"
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(
                    url,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {self._token}",
                        "Content-Type":  "application/json",
                    },
                )
            data = resp.json()
            if resp.status_code == 200:
                msg_id = (data.get("messages") or [{}])[0].get("id")
                logger.info("WABA sent to %s — id=%s", to, msg_id)
                return SendResult(channel="whatsapp", success=True,
                                  message_id=msg_id, raw=data)
            else:
                err = data.get("error", {}).get("message", resp.text)
                logger.error("WABA error %s → %s: %s", resp.status_code, to, err)
                return SendResult(channel="whatsapp", success=False,
                                  error=err, raw=data)
        except Exception as exc:
            logger.exception("WABA exception for %s", to)
            return SendResult(channel="whatsapp", success=False, error=str(exc))


# ── Twilio SMS ────────────────────────────────────────────────────────────────

class TwilioClient:
    """
    Twilio Messaging REST API.
    Uses HTTP Basic auth (account_sid : auth_token).
    """

    BASE_URL = "https://api.twilio.com/2010-04-01"

    def __init__(self, account_sid: str, auth_token: str, from_number: str) -> None:
        self._sid   = account_sid
        self._token = auth_token
        self._from  = from_number
        self._ready = bool(account_sid and auth_token and from_number
                           and account_sid != "")

    def _auth_header(self) -> str:
        creds = base64.b64encode(f"{self._sid}:{self._token}".encode()).decode()
        return f"Basic {creds}"

    async def send_sms(self, to: str, body: str) -> SendResult:
        if not self._ready:
            logger.warning("Twilio not configured — skipping SMS to %s", to)
            return SendResult(channel="sms", success=False,
                              error="Twilio credentials not configured")
        url = f"{self.BASE_URL}/Accounts/{self._sid}/Messages.json"
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(
                    url,
                    data={"To": to, "From": self._from, "Body": body},
                    headers={"Authorization": self._auth_header()},
                )
            data = resp.json()
            if resp.status_code in (200, 201):
                logger.info("Twilio SMS sent to %s — sid=%s", to, data.get("sid"))
                return SendResult(channel="sms", success=True,
                                  message_id=data.get("sid"), raw=data)
            else:
                err = data.get("message", resp.text)
                logger.error("Twilio error %s → %s: %s", resp.status_code, to, err)
                return SendResult(channel="sms", success=False, error=err, raw=data)
        except Exception as exc:
            logger.exception("Twilio exception for %s", to)
            return SendResult(channel="sms", success=False, error=str(exc))


# ── SendGrid email ─────────────────────────────────────────────────────────────

class SendGridClient:
    """
    SendGrid Mail Send API v3.
    """

    BASE_URL = "https://api.sendgrid.com/v3/mail/send"

    def __init__(self, api_key: str, from_email: str, from_name: str = "HASTA Clinic") -> None:
        self._key       = api_key
        self._from      = from_email
        self._from_name = from_name
        self._ready     = bool(api_key and from_email and api_key != "")

    async def send_email(
        self,
        to_email: str,
        to_name:  str,
        subject:  str,
        html_body: str,
        text_body: Optional[str] = None,
    ) -> SendResult:
        if not self._ready:
            logger.warning("SendGrid not configured — skipping email to %s", to_email)
            return SendResult(channel="email", success=False,
                              error="SendGrid credentials not configured")
        payload = {
            "personalizations": [{
                "to": [{"email": to_email, "name": to_name}],
            }],
            "from": {"email": self._from, "name": self._from_name},
            "subject": subject,
            "content": [
                {"type": "text/html",  "value": html_body},
            ],
        }
        if text_body:
            payload["content"].append({"type": "text/plain", "value": text_body})

        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.post(
                    self.BASE_URL,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {self._key}",
                        "Content-Type":  "application/json",
                    },
                )
            if resp.status_code in (200, 202):
                logger.info("SendGrid email sent to %s — subject='%s'", to_email, subject)
                return SendResult(channel="email", success=True,
                                  message_id=resp.headers.get("X-Message-Id"))
            else:
                logger.error("SendGrid error %s → %s: %s",
                             resp.status_code, to_email, resp.text[:200])
                return SendResult(channel="email", success=False,
                                  error=resp.text[:200])
        except Exception as exc:
            logger.exception("SendGrid exception for %s", to_email)
            return SendResult(channel="email", success=False, error=str(exc))
