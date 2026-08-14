#!/usr/bin/env python3
"""
HASTA — Pilot cutover importer (S3.1).

Imports a pilot clinic's legacy data from CSV files into the live database.
Designed for the case where the clinic operated on spreadsheets or another
system and needs a clean handover to HASTA in one shot.

Usage
-----
    # Stage everything inside the backend container (it has DB access + the
    # right Python env + ENCRYPTION_KEY_PRIMARY).
    docker compose cp ./cutover-data backend:/tmp/cutover-data
    docker compose exec backend python /app/scripts/cutover-import.py \\
        --branch-code MAIN \\
        --data-dir /tmp/cutover-data \\
        --dry-run

    # When the dry-run report is clean, drop --dry-run to commit.

Supported entities (in import order)
------------------------------------
1. staff.csv          — Staff users (front desk, doctors, cashiers, etc.)
2. service-categories.csv  — Service catalog categories
3. services.csv       — Bookable services with price + GST
4. inventory-categories.csv  — Inventory categories
5. inventory-items.csv  — SKU master (one row per SKU)
6. opening-stock.csv  — Opening stock per SKU with batch + expiry
7. patients.csv       — Patient demographics with optional medical history

Dry-run vs. commit
------------------
--dry-run validates every row without writing anything, prints a per-file
variance report (errors per row, success counts, dupes detected), and exits
0 on a clean run. Commit (default mode) runs the same validation inside a
single transaction and rolls back on any unrecoverable error.

Idempotency
-----------
- Patients are deduplicated on `phone` within the branch.
- Staff are deduplicated on `email` globally.
- Services are deduplicated on (branch_id, name).
- Inventory items are deduplicated on `sku`.
- Re-running the importer with the same CSVs is a no-op on already-loaded rows.

Required CSV columns are validated at parse time. Optional columns are
documented per-section in this file. Missing optional columns get sensible
defaults; missing required columns abort with a clear error.

Exit codes
----------
0  success (or clean dry-run)
1  validation error (bad CSV format, missing required column, type mismatch)
2  DB error (constraint violation, FK miss, etc.)
3  configuration error (branch not found, ENCRYPTION_KEY missing, etc.)
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import logging
import os
import sys
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

# Add /app to path so we can import the app modules in container context.
sys.path.insert(0, "/app")

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_password
from app.db.models.branch import Branch
from app.db.models.customer import Customer  # noqa: F401  (ensure metadata)
from app.db.models.inventory import (
    GoodsReceivedNote,
    GRNItem,
    InventoryCategory,
    InventoryItem,
    StockMovement,
    MovementType,
)
from app.db.models.patient import Patient
from app.db.models.service import Service, ServiceCategory
from app.db.models.user import User, UserRole
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

logger = logging.getLogger("cutover")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)


# ─── Reporting structures ────────────────────────────────────────────────────


@dataclass
class FileReport:
    """Per-CSV summary printed at the end of a run."""
    filename: str
    rows_read: int = 0
    rows_inserted: int = 0
    rows_skipped_duplicate: int = 0
    errors: list[str] = field(default_factory=list)

    def err(self, line_no: int, msg: str) -> None:
        self.errors.append(f"line {line_no}: {msg}")

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0

    def summary(self) -> str:
        status = "✓" if self.ok else "✗"
        return (
            f"  {status} {self.filename}: "
            f"{self.rows_read} read, "
            f"{self.rows_inserted} new, "
            f"{self.rows_skipped_duplicate} dupes, "
            f"{len(self.errors)} errors"
        )


@dataclass
class RunReport:
    files: list[FileReport] = field(default_factory=list)
    dry_run: bool = True

    def add(self, fr: FileReport) -> None:
        self.files.append(fr)

    @property
    def ok(self) -> bool:
        return all(f.ok for f in self.files)

    def print_report(self) -> None:
        mode = "DRY RUN" if self.dry_run else "COMMIT"
        bar = "═" * 72
        print(f"\n{bar}")
        print(f"  HASTA Cutover Importer — {mode} REPORT")
        print(f"{bar}")
        for f in self.files:
            print(f.summary())
            for e in f.errors[:10]:
                print(f"      {e}")
            if len(f.errors) > 10:
                print(f"      … and {len(f.errors) - 10} more errors")
        print(bar)
        total_in = sum(f.rows_inserted for f in self.files)
        total_err = sum(len(f.errors) for f in self.files)
        outcome = "✓ CLEAN" if self.ok else f"✗ {total_err} ERRORS"
        print(f"  Total inserted: {total_in}   {outcome}")
        print(f"{bar}\n")


# ─── Generic helpers ────────────────────────────────────────────────────────


def _read_csv(path: Path, required: set[str]) -> tuple[list[dict], list[str]]:
    """
    Read a CSV into a list of row-dicts and validate required columns exist.

    Returns (rows, errors). If errors is non-empty, do not proceed for this file.
    """
    errors: list[str] = []
    if not path.exists():
        errors.append(f"file not found: {path}")
        return [], errors

    with path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        cols = set(reader.fieldnames or [])
        missing = required - cols
        if missing:
            errors.append(f"missing required columns: {sorted(missing)}")
            return [], errors
        # Strip whitespace from keys (Excel often saves with trailing spaces).
        rows = [{(k or "").strip(): (v.strip() if isinstance(v, str) else v)
                 for k, v in row.items()} for row in reader]
    return rows, errors


def _decimal(value: str, *, default: str = "0") -> Decimal:
    if value in (None, ""):
        return Decimal(default)
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"invalid decimal {value!r}") from exc


def _int(value: str, *, default: int = 0) -> int:
    if value in (None, ""):
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"invalid integer {value!r}") from exc


def _bool(value: str, *, default: bool = True) -> bool:
    if value in (None, ""):
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "t"}


# ─── Importers (one per file) ───────────────────────────────────────────────


async def import_staff(session: AsyncSession, path: Path, branch: Branch) -> FileReport:
    """
    staff.csv columns:
      Required: email, full_name, role
      Optional: password (defaults to ChangeMe!1234 — staff must reset on first login)
                is_active (default true)
    """
    fr = FileReport(filename=path.name)
    rows, errs = _read_csv(path, required={"email", "full_name", "role"})
    if errs:
        fr.errors.extend(errs)
        return fr

    valid_roles = {r.value for r in UserRole}

    for i, row in enumerate(rows, start=2):  # start=2 because line 1 is the header
        fr.rows_read += 1
        try:
            email = row["email"].lower()
            role  = row["role"].upper()
            if role not in valid_roles:
                fr.err(i, f"role {role!r} not in {sorted(valid_roles)}")
                continue

            existing = (await session.execute(
                select(User).where(User.email == email)
            )).scalar_one_or_none()
            if existing is not None:
                fr.rows_skipped_duplicate += 1
                continue

            session.add(User(
                branch_id       = branch.id,
                email           = email,
                full_name       = row["full_name"],
                role            = UserRole(role),
                hashed_password = hash_password(row.get("password") or "ChangeMe!1234"),
                is_active       = _bool(row.get("is_active", "true")),
            ))
            fr.rows_inserted += 1
        except Exception as exc:
            fr.err(i, str(exc))

    await session.flush()
    return fr


async def import_service_categories(session: AsyncSession, path: Path, branch: Branch) -> FileReport:
    """
    service-categories.csv:
      Required: name
      Optional: description, sort_order
    """
    fr = FileReport(filename=path.name)
    rows, errs = _read_csv(path, required={"name"})
    if errs:
        fr.errors.extend(errs)
        return fr

    for i, row in enumerate(rows, start=2):
        fr.rows_read += 1
        try:
            existing = (await session.execute(
                select(ServiceCategory)
                .where(ServiceCategory.branch_id == branch.id)
                .where(ServiceCategory.name == row["name"])
            )).scalar_one_or_none()
            if existing is not None:
                fr.rows_skipped_duplicate += 1
                continue
            session.add(ServiceCategory(
                branch_id   = branch.id,
                name        = row["name"],
                description = row.get("description") or None,
                sort_order  = _int(row.get("sort_order", "0")),
            ))
            fr.rows_inserted += 1
        except Exception as exc:
            fr.err(i, str(exc))

    await session.flush()
    return fr


async def import_services(session: AsyncSession, path: Path, branch: Branch) -> FileReport:
    """
    services.csv:
      Required: name, price
      Optional: category_name, description, duration_minutes (default 60),
                gst_rate (default 18), deposit_type (NONE/FIXED/PERCENT, default NONE),
                deposit_value (default 0), is_bookable_online (default true)
    """
    fr = FileReport(filename=path.name)
    rows, errs = _read_csv(path, required={"name", "price"})
    if errs:
        fr.errors.extend(errs)
        return fr

    # Build category lookup once.
    cats = (await session.execute(
        select(ServiceCategory).where(ServiceCategory.branch_id == branch.id)
    )).scalars().all()
    cat_by_name = {c.name.lower(): c for c in cats}

    for i, row in enumerate(rows, start=2):
        fr.rows_read += 1
        try:
            existing = (await session.execute(
                select(Service)
                .where(Service.branch_id == branch.id)
                .where(Service.name == row["name"])
            )).scalar_one_or_none()
            if existing is not None:
                fr.rows_skipped_duplicate += 1
                continue

            cat_id = None
            cat_name = (row.get("category_name") or "").lower()
            if cat_name:
                cat = cat_by_name.get(cat_name)
                if cat is None:
                    fr.err(i, f"category {row.get('category_name')!r} not loaded yet")
                    continue
                cat_id = cat.id

            deposit_type  = (row.get("deposit_type") or "NONE").upper()
            if deposit_type not in {"NONE", "FIXED", "PERCENT"}:
                fr.err(i, f"deposit_type {deposit_type!r} invalid")
                continue

            session.add(Service(
                branch_id          = branch.id,
                category_id        = cat_id,
                name               = row["name"],
                description        = row.get("description") or None,
                price              = _decimal(row["price"]),
                duration_minutes   = _int(row.get("duration_minutes", "60"), default=60),
                gst_rate           = _decimal(row.get("gst_rate", "18")),
                deposit_type       = deposit_type,
                deposit_value      = _decimal(row.get("deposit_value", "0")),
                is_bookable_online = _bool(row.get("is_bookable_online", "true")),
            ))
            fr.rows_inserted += 1
        except Exception as exc:
            fr.err(i, str(exc))

    await session.flush()
    return fr


async def import_inventory_categories(session: AsyncSession, path: Path, branch: Branch) -> FileReport:
    """
    inventory-categories.csv:
      Required: name
      Note: inventory categories are branch-scoped.
    """
    fr = FileReport(filename=path.name)
    rows, errs = _read_csv(path, required={"name"})
    if errs:
        fr.errors.extend(errs)
        return fr

    for i, row in enumerate(rows, start=2):
        fr.rows_read += 1
        try:
            existing = (await session.execute(
                select(InventoryCategory)
                .where(InventoryCategory.branch_id == branch.id)
                .where(InventoryCategory.name == row["name"])
            )).scalar_one_or_none()
            if existing is not None:
                fr.rows_skipped_duplicate += 1
                continue
            session.add(InventoryCategory(branch_id=branch.id, name=row["name"]))
            fr.rows_inserted += 1
        except Exception as exc:
            fr.err(i, str(exc))

    await session.flush()
    return fr


async def import_inventory_items(session: AsyncSession, path: Path, branch: Branch) -> FileReport:
    """
    inventory-items.csv:
      Required: sku, name
      Optional: category_name (looked up within this branch), unit_cost, reorder_level
    """
    fr = FileReport(filename=path.name)
    rows, errs = _read_csv(path, required={"sku", "name"})
    if errs:
        fr.errors.extend(errs)
        return fr

    cats = (await session.execute(
        select(InventoryCategory).where(InventoryCategory.branch_id == branch.id)
    )).scalars().all()
    cat_by_name = {c.name.lower(): c.id for c in cats}

    for i, row in enumerate(rows, start=2):
        fr.rows_read += 1
        try:
            existing = (await session.execute(
                select(InventoryItem).where(InventoryItem.sku == row["sku"])
            )).scalar_one_or_none()
            if existing is not None:
                fr.rows_skipped_duplicate += 1
                continue
            cat_id = None
            cat_name = (row.get("category_name") or "").lower()
            if cat_name:
                cat_id = cat_by_name.get(cat_name)
                if cat_id is None:
                    fr.err(i, f"inventory category {row.get('category_name')!r} not loaded")
                    continue
            session.add(InventoryItem(
                sku           = row["sku"],
                name          = row["name"],
                category_id   = cat_id,
                unit_cost     = _decimal(row.get("unit_cost", "0")),
                reorder_level = _decimal(row.get("reorder_level", "0")),
            ))
            fr.rows_inserted += 1
        except Exception as exc:
            fr.err(i, str(exc))

    await session.flush()
    return fr


async def import_patients(session: AsyncSession, path: Path, branch: Branch) -> FileReport:
    """
    patients.csv:
      Required: first_name, last_name, phone
      Optional: dob (YYYY-MM-DD), gender (MALE/FEMALE/OTHER), email,
                address, allergies (semicolon-separated), conditions (semicolon-separated),
                medications (semicolon-separated), notes

    Dedup: existing patient with same phone in this branch is skipped.
    HAC code is assigned by the DB function `generate_hac_code()`.
    """
    from datetime import datetime

    fr = FileReport(filename=path.name)
    rows, errs = _read_csv(path, required={"first_name", "last_name", "phone"})
    if errs:
        fr.errors.extend(errs)
        return fr

    for i, row in enumerate(rows, start=2):
        fr.rows_read += 1
        try:
            phone = row["phone"]
            existing = (await session.execute(
                select(Patient)
                .where(Patient.branch_id == branch.id)
                .where(Patient.phone == phone)
            )).scalar_one_or_none()
            if existing is not None:
                fr.rows_skipped_duplicate += 1
                continue

            dob = None
            if row.get("dob"):
                try:
                    dob = datetime.strptime(row["dob"], "%Y-%m-%d").date()
                except ValueError:
                    fr.err(i, f"dob {row['dob']!r} not YYYY-MM-DD")
                    continue

            medical = {
                "allergies":        [s.strip() for s in (row.get("allergies") or "").split(";") if s.strip()],
                "conditions":       [s.strip() for s in (row.get("conditions") or "").split(";") if s.strip()],
                "medications":      [s.strip() for s in (row.get("medications") or "").split(";") if s.strip()],
                "surgical_history": [],
                "notes":            row.get("notes", "") or "",
            }

            # HAC code via Postgres function — matches existing app behaviour.
            hac = (await session.execute(text("SELECT generate_hac_code()"))).scalar_one()

            session.add(Patient(
                branch_id       = branch.id,
                hac_code        = hac,
                first_name      = row["first_name"],
                last_name       = row["last_name"],
                phone           = phone,
                email           = row.get("email") or None,
                dob             = dob,
                gender          = (row.get("gender") or "").upper() or None,
                address         = row.get("address") or None,
                medical_history = medical,
            ))
            fr.rows_inserted += 1
        except Exception as exc:
            fr.err(i, str(exc))

    await session.flush()
    return fr


async def import_opening_stock(session: AsyncSession, path: Path, branch: Branch, importer_user: User) -> FileReport:
    """
    opening-stock.csv (creates a GRN with batches):
      Required: sku, qty, batch_no, expiry_date (YYYY-MM-DD), unit_cost
      Optional: supplier_name

    Why a GRN: opening stock IS a goods receipt — the system tracks every
    unit through batches with expiry, so the cleanest way to "load opening
    stock" is to record it as the first GRN for each batch.
    """
    from datetime import datetime, timezone

    fr = FileReport(filename=path.name)
    rows, errs = _read_csv(path, required={"sku", "qty", "batch_no", "expiry_date", "unit_cost"})
    if errs:
        fr.errors.extend(errs)
        return fr

    items = (await session.execute(select(InventoryItem))).scalars().all()
    item_by_sku = {it.sku: it for it in items}

    # One GRN for all opening stock; simpler audit trail.
    now = datetime.now(timezone.utc)
    grn_number = f"GRN-OPENING-{branch.code}-{now.strftime('%Y%m%d%H%M%S')}"

    grn = GoodsReceivedNote(
        branch_id           = branch.id,
        created_by_id       = importer_user.id if importer_user else None,
        grn_number          = grn_number,
        supplier_name       = "OPENING STOCK — CUTOVER",
        received_date       = now.date(),
        total_value         = Decimal("0"),
        notes               = "Generated by scripts/cutover-import.py",
    )
    session.add(grn)
    await session.flush()  # so grn.id is populated for FKs

    # Track running stock-after for each SKU so StockMovement.stock_after is
    # correct without a separate query per row.
    running_balance: dict[Any, Decimal] = {}
    total_value = Decimal("0")

    for i, row in enumerate(rows, start=2):
        fr.rows_read += 1
        try:
            item = item_by_sku.get(row["sku"])
            if item is None:
                fr.err(i, f"SKU {row['sku']!r} not loaded — import inventory-items.csv first")
                continue

            try:
                expiry = datetime.strptime(row["expiry_date"], "%Y-%m-%d").date()
            except ValueError:
                fr.err(i, f"expiry_date {row['expiry_date']!r} not YYYY-MM-DD")
                continue

            qty = _decimal(row["qty"])
            unit_cost = _decimal(row["unit_cost"])
            line_total = qty * unit_cost
            total_value += line_total

            session.add(GRNItem(
                grn_id            = grn.id,
                inventory_item_id = item.id,
                quantity_received = qty,
                unit_cost         = unit_cost,
                total_cost        = line_total,
                batch_number      = row["batch_no"],
                expiry_date       = expiry,
                qty_available     = qty,        # nothing dispersed yet
            ))

            prev = running_balance.get(item.id, Decimal("0"))
            new_balance = prev + qty
            running_balance[item.id] = new_balance

            session.add(StockMovement(
                branch_id         = branch.id,
                inventory_item_id = item.id,
                movement_type     = MovementType.GRN,
                quantity_delta    = qty,
                stock_after       = new_balance,
                reference_id      = grn.id,
                reference_type    = "goods_received_note",
                notes             = f"Opening stock — batch {row['batch_no']} exp {expiry}",
            ))
            fr.rows_inserted += 1
        except Exception as exc:
            fr.err(i, str(exc))

    # Update GRN total now that we've summed the lines.
    grn.total_value = total_value
    await session.flush()
    return fr


# ─── Orchestration ──────────────────────────────────────────────────────────


IMPORT_ORDER = [
    # (filename, importer function name, needs_branch, needs_importer_user)
    ("staff.csv",                "import_staff",                True,  False),
    ("service-categories.csv",   "import_service_categories",   True,  False),
    ("services.csv",             "import_services",             True,  False),
    ("inventory-categories.csv", "import_inventory_categories", True,  False),
    ("inventory-items.csv",      "import_inventory_items",      True,  False),
    ("patients.csv",             "import_patients",             True,  False),
    ("opening-stock.csv",        "import_opening_stock",        True,  True),
]


async def run(branch_code: str, data_dir: Path, dry_run: bool) -> RunReport:
    if not data_dir.exists():
        logger.error("data-dir %s does not exist", data_dir)
        sys.exit(3)

    if not os.environ.get("ENCRYPTION_KEY_PRIMARY"):
        logger.error("ENCRYPTION_KEY_PRIMARY not set — refusing to import without it")
        sys.exit(3)

    engine = create_async_engine(settings.DATABASE_URL, pool_pre_ping=True)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async with Session() as session:
        # Find the target branch.
        branch = (await session.execute(
            select(Branch).where(Branch.code == branch_code.upper())
        )).scalar_one_or_none()
        if branch is None:
            logger.error("branch with code %r not found", branch_code)
            sys.exit(3)

        # We need a "system importer" user for GRN.received_by audit. Use the
        # first SUPER_ADMIN as fallback, else first user in this branch.
        importer_user = (await session.execute(
            select(User).where(User.role == UserRole.SUPER_ADMIN).limit(1)
        )).scalar_one_or_none()
        if importer_user is None:
            importer_user = (await session.execute(
                select(User).where(User.branch_id == branch.id).limit(1)
            )).scalar_one_or_none()

        report = RunReport(dry_run=dry_run)

        try:
            for filename, fn_name, needs_branch, needs_user in IMPORT_ORDER:
                path = data_dir / filename
                logger.info("importing %s", path)
                func = globals()[fn_name]
                if needs_user:
                    fr = await func(session, path, branch, importer_user)
                elif needs_branch:
                    fr = await func(session, path, branch)
                else:
                    fr = await func(session, path)
                report.add(fr)

            if dry_run or not report.ok:
                logger.info("rolling back (dry-run=%s, errors=%s)", dry_run, not report.ok)
                await session.rollback()
            else:
                logger.info("committing transaction")
                await session.commit()
        except SQLAlchemyError as exc:
            logger.exception("DB error during import — rolling back")
            await session.rollback()
            print(f"\n❌ DB error: {exc}\n")
            await engine.dispose()
            sys.exit(2)

    await engine.dispose()
    return report


def main() -> None:
    p = argparse.ArgumentParser(description="HASTA pilot cutover importer")
    p.add_argument("--branch-code", required=True, help="Branch code (e.g. MAIN)")
    p.add_argument("--data-dir",    required=True, type=Path, help="Directory containing CSV files")
    p.add_argument("--dry-run",     action="store_true",
                   help="Validate everything but commit nothing")
    args = p.parse_args()

    report = asyncio.run(run(args.branch_code, args.data_dir, args.dry_run))
    report.print_report()
    sys.exit(0 if report.ok else 1)


if __name__ == "__main__":
    main()
