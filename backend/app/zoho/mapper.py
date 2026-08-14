"""
app/zoho/mapper.py — Step 15

Pure functions that convert HASTA SQLAlchemy objects to Zoho Books API payloads.
No DB calls — takes fully-loaded ORM objects as input.

Zoho Books India field reference:
  https://www.zoho.com/books/api/v3/contacts/
  https://www.zoho.com/books/api/v3/invoices/
  https://www.zoho.com/books/api/v3/customer-payments/
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Any, Optional


# ── Payment mode → Zoho payment mode ─────────────────────────────────────────

PAYMENT_MODE_MAP: dict[str, str] = {
    "CASH":          "Cash",
    "CARD":          "CreditCard",
    "UPI":           "Others",         # Zoho doesn't have UPI natively; map to Others + notes
    "BANK_TRANSFER": "BankTransfer",
    "PACKAGE":       None,             # Internal — not pushed to Zoho
    "COMPLIMENTARY": None,             # Internal — not pushed to Zoho
}

# Zoho India tax names (must match configured taxes in Zoho Books org)
CGST_TAX_NAME = "CGST"
SGST_TAX_NAME = "SGST"
IGST_TAX_NAME = "IGST"


# ── Contact mapper ────────────────────────────────────────────────────────────

def patient_to_contact(patient) -> dict[str, Any]:
    """
    Map a Patient ORM object to a Zoho Books Contact payload.
    contact_type=customer is required for invoice linkage.
    """
    payload: dict[str, Any] = {
        "contact_name": patient.full_name,
        "contact_type": "customer",
    }
    if patient.email:
        payload["email"] = patient.email
    if patient.phone:
        payload["phone"] = patient.phone
    if patient.address:
        payload["billing_address"] = {
            "address": patient.address,
            "country": "India",
        }
    # Custom fields — pass HAC code as reference
    payload["custom_fields"] = [
        {"label": "HAC Code", "value": patient.hac_code},
    ]
    return payload


# ── Invoice mapper ────────────────────────────────────────────────────────────

def _format_date(d: Any) -> str:
    """Ensure YYYY-MM-DD string for Zoho."""
    if isinstance(d, datetime.date):
        return d.isoformat()
    if isinstance(d, str):
        return d[:10]  # trim any time component
    return str(datetime.date.today())


def invoice_to_zoho(invoice, zoho_contact_id: str) -> dict[str, Any]:
    """
    Map a fully-loaded Invoice ORM object to a Zoho Books Invoice payload.

    Zoho invoice line items carry pre-calculated tax amounts because
    Zoho Books India uses tax groups. We pass taxable_amount + explicit
    tax amounts to avoid re-calculation mismatches.
    """
    line_items = []
    for item in (invoice.items or []):
        gst_rate = float(item.gst_rate or 0)
        taxable  = float(item.taxable_amt or 0)

        # Build tax details for this line
        taxes = []
        cgst  = float(item.cgst_amount or 0)
        sgst  = float(item.sgst_amount or 0)
        igst  = float(item.igst_amount or 0)

        if cgst > 0:
            taxes.append({
                "tax_name":    CGST_TAX_NAME,
                "tax_amount":  round(cgst, 2),
            })
        if sgst > 0:
            taxes.append({
                "tax_name":    SGST_TAX_NAME,
                "tax_amount":  round(sgst, 2),
            })
        if igst > 0:
            taxes.append({
                "tax_name":    IGST_TAX_NAME,
                "tax_amount":  round(igst, 2),
            })

        li: dict[str, Any] = {
            "name":            item.description,
            "quantity":        float(item.quantity or 1),
            "rate":            float(item.unit_price or 0),
            "discount":        float(item.discount_pct or 0),
            "discount_type":   "percentage",
            "item_total":      round(taxable, 2),
        }
        if item.hsn_sac:
            li["hsn_or_sac"] = item.hsn_sac
        if taxes:
            li["taxes"] = taxes

        line_items.append(li)

    payload: dict[str, Any] = {
        "customer_id":     zoho_contact_id,
        "invoice_number":  invoice.invoice_number,
        "date":            _format_date(invoice.invoice_date),
        "payment_terms":   0,           # due on receipt
        "line_items":      line_items,
        "notes":           invoice.notes or "",
        "sub_total":       float(invoice.subtotal or 0),
        "tax_total":       float(invoice.total_tax or 0),
        "total":           float(invoice.total_amount or 0),
        "balance":         float(invoice.balance_due or 0),
    }

    if invoice.due_date:
        payload["due_date"] = _format_date(invoice.due_date)

    if invoice.doctor and hasattr(invoice.doctor, "full_name"):
        payload["salesperson_name"] = invoice.doctor.full_name

    return payload


# ── Payment mapper ─────────────────────────────────────────────────────────────

def payment_to_zoho(
    payment,
    zoho_invoice_id:  str,
    zoho_contact_id:  str,
    invoice_number:   str,
) -> dict[str, Any] | None:
    """
    Map a Payment ORM object to a Zoho customer payment payload.
    Returns None if the payment mode should not be pushed (PACKAGE, COMPLIMENTARY).
    """
    raw_mode = (
        payment.payment_mode.value
        if hasattr(payment.payment_mode, "value")
        else str(payment.payment_mode)
    )
    zoho_mode = PAYMENT_MODE_MAP.get(raw_mode)
    if zoho_mode is None:
        return None  # skip internal modes

    notes = f"HASTA receipt {payment.receipt_number}" if payment.receipt_number else ""
    if raw_mode == "UPI" and payment.reference_number:
        notes = f"UPI {payment.reference_number}"

    payload: dict[str, Any] = {
        "customer_id":    zoho_contact_id,
        "payment_mode":   zoho_mode,
        "amount":         float(payment.total_amount or payment.amount or 0),
        "date":           payment.payment_date[:10] if payment.payment_date else str(datetime.date.today()),
        "reference_number": payment.reference_number or payment.receipt_number or "",
        "description":    notes,
        "invoices": [
            {
                "invoice_id":       zoho_invoice_id,
                "invoice_number":   invoice_number,
                "amount_applied":   float(payment.total_amount or payment.amount or 0),
            }
        ],
    }
    return payload
