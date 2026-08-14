"""
accounting/pdf.py — Step 14

Generates PDF reports using WeasyPrint + Jinja2.
WeasyPrint and Jinja2 are both already in requirements.txt.
"""
from __future__ import annotations

import datetime
import os
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

# ── Template loader ───────────────────────────────────────────────────────────

_TEMPLATE_DIR = Path(__file__).parent.parent / "templates"

_jinja_env = Environment(
    loader=FileSystemLoader(str(_TEMPLATE_DIR)),
    autoescape=select_autoescape(["html"]),
)


def _render_html(template_name: str, context: dict[str, Any]) -> str:
    tpl = _jinja_env.get_template(template_name)
    return tpl.render(**context)


def generate_dsr_pdf(dsr_data: dict, branch_name: str = "HASTA Clinic") -> bytes:
    """
    Render the DSR HTML template and convert to PDF via WeasyPrint.
    Returns PDF bytes.
    """
    from weasyprint import HTML  # imported here to avoid slow startup

    report_date = dsr_data.get("report_date", "")
    try:
        dt = datetime.date.fromisoformat(report_date)
        report_date_fmt = dt.strftime("%A, %-d %B %Y")
    except Exception:
        report_date_fmt = report_date

    collections = dsr_data.get("collections", {})
    invoices    = dsr_data.get("invoices", {})
    appts       = dsr_data.get("appointments", {})
    gst_raw     = dsr_data.get("gst_by_rate", {})

    # Convert string-keyed gst_by_rate for template
    gst_by_rate = {}
    has_igst    = False
    for rate_str, vals in gst_raw.items():
        try:
            rate_label = f"{float(rate_str):.0f}%"
        except Exception:
            rate_label = f"{rate_str}%"

        class _V:
            pass
        v = _V()
        v.taxable = vals.get("taxable", 0)
        v.cgst    = vals.get("cgst",    0)
        v.sgst    = vals.get("sgst",    0)
        v.igst    = vals.get("igst",    0)
        if v.igst > 0:
            has_igst = True
        gst_by_rate[rate_label] = v

    context = {
        "report_date":     report_date,
        "report_date_fmt": report_date_fmt,
        "branch_name":     branch_name,
        "collections":     collections,
        "total_collected": dsr_data.get("total_collected", 0),
        "invoice_count":   invoices.get("count", 0),
        "subtotal":        invoices.get("subtotal",    0),
        "discount":        invoices.get("discount",    0),
        "total_gst":       invoices.get("total_gst",  0),
        "cgst":            invoices.get("cgst",        0),
        "sgst":            invoices.get("sgst",        0),
        "igst":            invoices.get("igst",        0),
        "grand_total":     invoices.get("grand_total", 0),
        "outstanding":     invoices.get("outstanding", 0),
        "gst_by_rate":     gst_by_rate,
        "has_igst":        has_igst,
        "appt_total":      appts.get("total",     0),
        "appt_completed":  appts.get("completed", 0),
        "appt_noshow":     appts.get("no_show",   0),
        "new_patients":    dsr_data.get("new_patients", 0),
        "generated_at":    datetime.datetime.now().strftime("%d %b %Y %H:%M"),
    }

    html_content = _render_html("dsr.html", context)
    # S35-BRAND: base_url is required for WeasyPrint to resolve the relative
    # `assets/hasta-logo.png` reference in the letterhead. Without it the image
    # is silently dropped and the PDF renders with an empty header block —
    # every other renderer in the codebase already passes it.
    pdf_bytes    = HTML(
        string=html_content, base_url=str(_TEMPLATE_DIR)
    ).write_pdf()
    return pdf_bytes
