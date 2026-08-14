"""
HASTA Reports — base classes & export adapters (P4-01).

Every report service inherits BaseReport and returns a ReportResult
(generic rows+columns dataclass). The three adapters (PDF/CSV/XLSX) consume
ReportResult and emit bytes — so new reports never touch the adapters.
"""
from __future__ import annotations

import csv
import io
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession


# ─────────────────────────────────────────────────────────────────────────────
# Data containers
# ─────────────────────────────────────────────────────────────────────────────

class ExportFormat(str, Enum):
    PDF  = "PDF"
    CSV  = "CSV"
    XLSX = "XLSX"


@dataclass
class ReportColumn:
    key:    str
    label:  str
    fmt:    str  = "text"     # text | number | currency | percent | date
    total:  bool = False
    width:  int  = 20         # XLSX char width


@dataclass
class ReportResult:
    title:        str
    columns:      list[ReportColumn]
    rows:         list[dict[str, Any]]
    totals:       dict[str, Any] = field(default_factory=dict)
    filters:      dict[str, Any] = field(default_factory=dict)
    branch_name:  str = ""
    notes:        str = ""
    generated_at: datetime = field(default_factory=datetime.utcnow)


# ─────────────────────────────────────────────────────────────────────────────
# BaseReport
# ─────────────────────────────────────────────────────────────────────────────

class BaseReport(ABC):
    """Subclass and implement run()."""

    name:  str       # URL slug
    title: str       # human title

    @abstractmethod
    async def run(
        self,
        *,
        session:    AsyncSession,
        branch_id:  UUID,
        date_from:  date,
        date_to:    date,
        **kwargs:   Any,
    ) -> ReportResult:
        ...


# ─────────────────────────────────────────────────────────────────────────────
# Export adapters
# ─────────────────────────────────────────────────────────────────────────────

class CSVAdapter:
    """UTF-8 CSV with Excel-compatible BOM."""

    def render(self, result: ReportResult) -> bytes:
        buf = io.StringIO()
        writer = csv.DictWriter(
            buf,
            fieldnames=[c.key for c in result.columns],
            extrasaction="ignore",
        )
        writer.writerow({c.key: c.label for c in result.columns})
        for row in result.rows:
            writer.writerow(self._coerce(row))
        if result.totals:
            totals = {c.key: "" for c in result.columns}
            totals.update(result.totals)
            totals[result.columns[0].key] = "TOTAL"
            writer.writerow(self._coerce(totals))
        return ("\ufeff" + buf.getvalue()).encode("utf-8")

    @staticmethod
    def _coerce(row: dict) -> dict:
        out = {}
        for k, v in row.items():
            if v is None:
                out[k] = ""
            elif isinstance(v, Decimal):
                out[k] = str(v)
            elif isinstance(v, (date, datetime)):
                out[k] = v.isoformat()
            else:
                out[k] = v
        return out


class XLSXAdapter:
    """Formatted workbook with teal header, currency/number formats, totals row."""

    _NUMBER_FMT   = "#,##0.00"
    _CURRENCY_FMT = '"₹"#,##0.00'
    _PERCENT_FMT  = "0.00%"
    _DATE_FMT     = "DD-MMM-YYYY"

    def render(self, result: ReportResult) -> bytes:
        # Lazy import — openpyxl is heavy
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill

        wb = Workbook()
        ws = wb.active
        ws.title = result.title[:31]

        header_fill = PatternFill("solid", fgColor="1D9E75")
        header_font = Font(bold=True, color="FFFFFF", size=10)
        total_font  = Font(bold=True, size=10)

        # Title + metadata block
        ws.append([result.title])
        ws["A1"].font = Font(bold=True, size=12)
        ws.append([
            f"Branch: {result.branch_name}",
            "",
            f"Generated: {result.generated_at.strftime('%d %b %Y %H:%M UTC')}",
        ])
        if result.filters:
            ws.append(["Filters: " + ", ".join(f"{k}={v}" for k, v in result.filters.items())])
        if result.notes:
            ws.append([result.notes])
        ws.append([])

        header_row = ws.max_row + 1
        ws.append([c.label for c in result.columns])
        for col_idx, col in enumerate(result.columns, start=1):
            cell = ws.cell(row=header_row, column=col_idx)
            cell.fill      = header_fill
            cell.font      = header_font
            cell.alignment = Alignment(horizontal="center")
            ws.column_dimensions[cell.column_letter].width = col.width

        for row in result.rows:
            ws.append([self._val(row.get(c.key), c.fmt) for c in result.columns])
            r = ws.max_row
            for col_idx, col in enumerate(result.columns, start=1):
                cell = ws.cell(row=r, column=col_idx)
                self._apply_format(cell, col.fmt)

        if result.totals:
            vals = []
            for i, col in enumerate(result.columns):
                if i == 0:
                    vals.append("TOTAL")
                elif col.total and col.key in result.totals:
                    vals.append(self._val(result.totals[col.key], col.fmt))
                else:
                    vals.append("")
            ws.append(vals)
            for col_idx in range(1, len(result.columns) + 1):
                cell = ws.cell(row=ws.max_row, column=col_idx)
                cell.font = total_font
                self._apply_format(cell, result.columns[col_idx - 1].fmt)

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    @classmethod
    def _apply_format(cls, cell, fmt: str) -> None:
        from openpyxl.styles import Alignment
        if fmt == "currency":
            cell.number_format = cls._CURRENCY_FMT
            cell.alignment = Alignment(horizontal="right")
        elif fmt == "number":
            cell.number_format = cls._NUMBER_FMT
            cell.alignment = Alignment(horizontal="right")
        elif fmt == "percent":
            cell.number_format = cls._PERCENT_FMT
            cell.alignment = Alignment(horizontal="right")
        elif fmt == "date":
            cell.number_format = cls._DATE_FMT

    @staticmethod
    def _val(v: Any, fmt: str) -> Any:
        if v is None:
            return ""
        if isinstance(v, Decimal):
            return float(v)
        if fmt == "percent" and isinstance(v, (int, float)):
            return v / 100
        return v


class PDFAdapter:
    """WeasyPrint + Jinja. Template path: app/templates/reports/base_report.html."""

    def __init__(self, template_dir: str = "app/templates/reports"):
        from jinja2 import Environment, FileSystemLoader, select_autoescape
        self._env = Environment(
            loader=FileSystemLoader(template_dir),
            autoescape=select_autoescape(["html"]),
        )

    def render(self, result: ReportResult) -> bytes:
        from weasyprint import HTML
        tmpl = self._env.get_template("base_report.html")
        html = tmpl.render(
            report=result,
            rows=result.rows,
            columns=result.columns,
            totals=result.totals,
        )
        return HTML(string=html).write_pdf()


# ─────────────────────────────────────────────────────────────────────────────
# Factory
# ─────────────────────────────────────────────────────────────────────────────

_csv  = CSVAdapter()
_xlsx = XLSXAdapter()
_pdf: PDFAdapter | None = None


def get_adapter(fmt: ExportFormat):
    global _pdf
    if fmt is ExportFormat.CSV:
        return _csv
    if fmt is ExportFormat.XLSX:
        return _xlsx
    if fmt is ExportFormat.PDF:
        if _pdf is None:
            _pdf = PDFAdapter()
        return _pdf
    raise ValueError(f"Unknown format: {fmt!r}")


def mime_type(fmt: ExportFormat) -> str:
    return {
        ExportFormat.PDF:  "application/pdf",
        ExportFormat.CSV:  "text/csv; charset=utf-8",
        ExportFormat.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }[fmt]


def file_extension(fmt: ExportFormat) -> str:
    return fmt.value.lower()
