"""
Automation module Pydantic v2 schemas — Step 13.
"""
from __future__ import annotations

import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# ── Constants (referenced by frontend too) ─────────────────────────────────────

TRIGGER_EVENTS = Literal[
    "APPOINTMENT_NO_SHOW",
    "APPOINTMENT_COMPLETED",
    "PACKAGE_EXPIRING",
    "LOW_STOCK",
    "PATIENT_BIRTHDAY",
    "DAILY_SCHEDULE",
]

ACTION_TYPES = Literal[
    "SEND_WHATSAPP",
    "SEND_SMS",
    "SEND_EMAIL",
    "APPLY_NO_SHOW_FEE",
    "SEND_INTERNAL_ALERT",
]

CONDITION_OPS = Literal["eq", "neq", "gt", "lt", "gte", "lte", "contains", "starts_with"]


# ── Condition ──────────────────────────────────────────────────────────────────

class RuleCondition(BaseModel):
    """Single condition clause: field op value."""
    field: str   = Field(..., examples=["appointment.doctor_id", "invoice.amount"])
    op:    CONDITION_OPS
    value: Any


# ── Action configs ─────────────────────────────────────────────────────────────

class SendMessageConfig(BaseModel):
    message: str = Field(..., description=(
        "Message text. Supports {{patient_name}}, {{clinic_name}}, "
        "{{date}}, {{time}}, {{amount}}, {{package_name}}."
    ))


class SendEmailConfig(BaseModel):
    subject: str
    message: str   # plain-text body; HTML wrapper added automatically


class NoShowFeeConfig(BaseModel):
    amount:      float = Field(..., gt=0, description="Fee amount in ₹")
    description: str   = "No-show consultation fee"
    gst_pct:     float = 0.0


class InternalAlertConfig(BaseModel):
    recipient_email: str
    subject:         str = "HASTA Automation Alert"
    message:         str = "Rule fired: {{rule_name}} for {{patient_name}}"


# ── Rule create / update ───────────────────────────────────────────────────────

class RuleCreate(BaseModel):
    name:           str            = Field(..., max_length=200)
    description:    Optional[str]  = None
    trigger_event:  TRIGGER_EVENTS
    conditions:     list[RuleCondition] = Field(default_factory=list)
    action_type:    ACTION_TYPES
    action_config:  dict[str, Any]
    cooldown_hours: int            = Field(24, ge=0, le=8760)
    is_active:      bool           = True


class RuleUpdate(BaseModel):
    name:           Optional[str]            = None
    description:    Optional[str]            = None
    conditions:     Optional[list[RuleCondition]] = None
    action_type:    Optional[ACTION_TYPES]   = None
    action_config:  Optional[dict[str, Any]] = None
    cooldown_hours: Optional[int]            = None
    is_active:      Optional[bool]           = None


# ── Responses ──────────────────────────────────────────────────────────────────

class RuleExecutionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:            UUID
    rule_id:       UUID
    branch_id:     UUID
    patient_id:    Optional[UUID]
    patient_name:  str = ""
    trigger_data:  dict
    action_result: dict
    status:        str
    error:         Optional[str]
    created_at:    datetime.datetime


class RuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:              UUID
    branch_id:       UUID
    name:            str
    description:     Optional[str]
    is_active:       bool
    trigger_event:   str
    conditions:      list[dict]
    action_type:     str
    action_config:   dict
    cooldown_hours:  int
    execution_count: int
    last_executed_at: Optional[datetime.datetime]
    created_at:      datetime.datetime
    updated_at:      datetime.datetime
    recent_executions: list[RuleExecutionResponse] = Field(default_factory=list)


# ── Trigger / action catalogue (served to frontend for the rule builder) ───────

class TriggerDefinition(BaseModel):
    event:       str
    label:       str
    description: str
    fields:      list[dict]   # available condition fields for this trigger


class ActionDefinition(BaseModel):
    type:        str
    label:       str
    description: str
    config_schema: dict       # JSON schema for action_config


TRIGGER_CATALOGUE: list[TriggerDefinition] = [
    TriggerDefinition(
        event="APPOINTMENT_NO_SHOW",
        label="Appointment — No Show",
        description="Fires when an appointment is marked NO_SHOW.",
        fields=[
            {"field": "appointment.doctor_id",  "label": "Doctor",      "type": "uuid"},
            {"field": "appointment.branch_id",  "label": "Branch",      "type": "uuid"},
            {"field": "appointment.start_time", "label": "Start time",  "type": "time"},
        ],
    ),
    TriggerDefinition(
        event="APPOINTMENT_COMPLETED",
        label="Appointment — Completed",
        description="Fires when an appointment is marked COMPLETED.",
        fields=[
            {"field": "appointment.doctor_id", "label": "Doctor", "type": "uuid"},
        ],
    ),
    TriggerDefinition(
        event="PACKAGE_EXPIRING",
        label="Package — Expiring Soon",
        description="Fires daily for active packages expiring within the configured window.",
        fields=[
            {"field": "package.days_to_expiry",    "label": "Days to expiry ≤", "type": "number"},
            {"field": "package.sessions_remaining", "label": "Sessions remaining ≤", "type": "number"},
        ],
    ),
    TriggerDefinition(
        event="LOW_STOCK",
        label="Inventory — Low Stock",
        description="Fires when any inventory item falls at or below its reorder level.",
        fields=[
            {"field": "item.category", "label": "Category name contains", "type": "string"},
        ],
    ),
    TriggerDefinition(
        event="PATIENT_BIRTHDAY",
        label="Patient — Birthday Today",
        description="Fires daily for patients whose birthday is today.",
        fields=[],
    ),
    TriggerDefinition(
        event="DAILY_SCHEDULE",
        label="Daily Schedule",
        description="Fires once per day regardless of clinical events. Use for reports or digests.",
        fields=[],
    ),
]

ACTION_CATALOGUE: list[ActionDefinition] = [
    ActionDefinition(
        type="SEND_WHATSAPP",
        label="Send WhatsApp Message",
        description="Sends a WhatsApp message to the patient via WABA.",
        config_schema={
            "message": {"type": "string", "label": "Message",
                        "placeholder": "Hi {{patient_name}}, ..."},
        },
    ),
    ActionDefinition(
        type="SEND_SMS",
        label="Send SMS",
        description="Sends an SMS to the patient via Twilio.",
        config_schema={
            "message": {"type": "string", "label": "Message",
                        "placeholder": "Hi {{patient_name}}, ..."},
        },
    ),
    ActionDefinition(
        type="SEND_EMAIL",
        label="Send Email",
        description="Sends an email to the patient via SendGrid.",
        config_schema={
            "subject": {"type": "string",   "label": "Subject"},
            "message": {"type": "textarea", "label": "Body"},
        },
    ),
    ActionDefinition(
        type="APPLY_NO_SHOW_FEE",
        label="Apply No-Show Fee",
        description="Creates an invoice with a no-show fee for the patient.",
        config_schema={
            "amount":      {"type": "number", "label": "Fee amount (₹)"},
            "description": {"type": "string", "label": "Line item description"},
        },
    ),
    ActionDefinition(
        type="SEND_INTERNAL_ALERT",
        label="Send Internal Alert",
        description="Sends an alert email to a clinic manager (not the patient).",
        config_schema={
            "recipient_email": {"type": "string",   "label": "Recipient email"},
            "subject":         {"type": "string",   "label": "Subject"},
            "message":         {"type": "textarea", "label": "Message"},
        },
    ),
]
