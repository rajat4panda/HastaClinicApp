#!/usr/bin/env python3
"""
HASTA Clinic Platform — Comprehensive Data Seeder
================================================
Run from inside the backend container:
  docker compose exec backend python seed.py

Creates realistic clinic data across all 16 modules:
  1 branch · 7 staff users · 20 patients · 35 appointments
  15 clinical notes · 4 packages · 8 patient packages
  20 invoices · 15 payments · 4 inventory categories
  12 inventory items · 2 GRNs · 3 automation rules

All amounts in INR. GST @18% (CGST 9% + SGST 9%).
"""
from __future__ import annotations

import asyncio
import datetime
import random
import uuid
from decimal import Decimal

import bcrypt


# ── Bootstrap app path ────────────────────────────────────────────────────────
import sys, os
sys.path.insert(0, "/app")

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal as async_session_factory
from app.db.models.branch     import Branch
from app.db.models.user       import User, UserRole
from app.db.models.patient    import Patient, Gender
from app.db.models.appointment import (
    Appointment, AppointmentStatus, BookingChannel,
)
from app.db.models.clinical   import ClinicalNote
from app.db.models.invoice    import (
    Invoice, InvoiceItem, InvoiceStatus,
    InvoiceItemType, ZohoSyncStatus,
)
from app.db.models.payment    import (
    Payment, PaymentMode, PaymentStatus, ReconciliationStatus,
)
from app.db.models.package    import (
    Package, PackageCategory, PackageItem,
    PatientPackage, PatientPackageSession, PackageStatus,
)
from app.db.models.inventory  import (
    InventoryCategory, InventoryItem,
    GoodsReceivedNote, GRNItem,
    StockMovement, MovementType,
)
from app.db.models.automation import AutomationRule
from app.db.models.service import Service, ServiceCategory


# ── Helpers ───────────────────────────────────────────────────────────────────

def pw(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt(rounds=10)).decode()

def today() -> datetime.date:
    return datetime.date.today()

def d(days_offset: int) -> datetime.date:
    return today() + datetime.timedelta(days=days_offset)

def t(hour: int, minute: int = 0) -> datetime.time:
    return datetime.time(hour, minute)

def gst_calc(unit_price: Decimal, qty: Decimal, disc_pct: Decimal, gst_rate: Decimal):
    """Returns (taxable, cgst, sgst, total_amount) for a single line item."""
    subtotal = unit_price * qty
    discount = subtotal * disc_pct / 100
    taxable  = subtotal - discount
    cgst     = taxable * gst_rate / 2 / 100
    sgst     = cgst
    total    = taxable + cgst + sgst
    return (
        taxable.quantize(Decimal("0.01")),
        cgst.quantize(Decimal("0.01")),
        sgst.quantize(Decimal("0.01")),
        total.quantize(Decimal("0.01")),
    )

_inv_seq  = 0
_pay_seq  = 0
_grn_seq  = 0
_hac_seq  = 0

def next_inv(branch_code="PUNE01"):
    global _inv_seq; _inv_seq += 1
    return f"INV-{branch_code}-{today().year}-{_inv_seq:04d}"

def next_pay():
    global _pay_seq; _pay_seq += 1
    return f"RCP-{today().year}-{_pay_seq:05d}"

def next_grn():
    global _grn_seq; _grn_seq += 1
    return f"GRN-{today().year}-{_grn_seq:04d}"

def next_hac():
    global _hac_seq; _hac_seq += 1
    return f"HAC{_hac_seq:05d}"

GST = Decimal("18")
CGST_SGST = Decimal("9")


# ── Main seeder ───────────────────────────────────────────────────────────────

async def seed():
    print("\n╔══════════════════════════════════════════════════════╗")
    print("║       HASTA Clinic — Data Seeder                     ║")
    print("╚══════════════════════════════════════════════════════╝\n")

    async with async_session_factory() as session:

        # ── Guard against double-seeding ──────────────────────────────────────
        import sys as _sys
        force    = "--force" in _sys.argv
        existing = await session.scalar(select(Branch).limit(1))

        if existing and not force:
            print("⚠  Database already has data.")
            print("   Run:  python seed.py --force   to wipe all data and re-seed.\n")
            return

        if existing and force:
            print("→ --force detected — truncating all tables…")
            await session.execute(text("TRUNCATE branches RESTART IDENTITY CASCADE"))
            await session.commit()
            print("  ✓ All data cleared. Re-seeding…\n")

        # ═════════════════════════════════════════════════════════════════════
        # 1. BRANCH
        # ═════════════════════════════════════════════════════════════════════
        print("→ Creating branch…")
        branch = Branch(
            id      = uuid.uuid4(),
            name    = "HASTA Wellness & Aesthetic Clinic",
            code    = "PUNE01",
            address = "Shop 12, Koregaon Park Plaza, North Main Road",
            city    = "Pune",
            state   = "Maharashtra",
            pincode = "411001",
            phone   = "+912025501234",
            email   = "pune@hastaclinic.in",
            gstin   = "27AABCU9603R1ZN",
            is_active = True,
        )
        session.add(branch)
        await session.flush()
        BID = branch.id

        # ═════════════════════════════════════════════════════════════════════
        # 1b. SERVICE CATALOG — Categories + Bookable Services (Step C4)
        # ═════════════════════════════════════════════════════════════════════
        print("→ Creating service catalog…")

        CATALOG = [
            # (category_name, sort_order, [(svc_name, price, duration_min, gst, short_desc)])
            ("Skin & Aesthetics", 1, [
                ("HydraFacial",               Decimal("3500"),  60, Decimal("18"), "Deep cleansing hydradermabrasion facial"),
                ("Chemical Peel",             Decimal("2500"),  45, Decimal("18"), "Exfoliating peel for brighter skin"),
                ("Laser Hair Reduction",      Decimal("4000"),  60, Decimal("18"), "Permanent hair reduction via diode laser"),
                ("Botox — Forehead Lines",    Decimal("8000"),  30, Decimal("18"), "Botulinum toxin for dynamic wrinkles"),
                ("Collagen Booster Facial",   Decimal("3000"),  60, Decimal("18"), "Stimulates natural collagen production"),
                ("Microneedling (Dermapen)",  Decimal("4500"),  60, Decimal("18"), "Micro-channel collagen induction therapy"),
            ]),
            ("Hair Treatments", 2, [
                ("PRP Hair Treatment",        Decimal("5000"),  60, Decimal("18"), "Platelet-rich plasma for hair regrowth"),
                ("Scalp Detox Treatment",     Decimal("1800"),  45, Decimal("18"), "Deep cleansing scalp treatment"),
                ("Hair Mesotherapy",          Decimal("3500"),  45, Decimal("18"), "Micro-injections to nourish hair follicles"),
            ]),
            ("Dental Care", 3, [
                ("Scaling & Polishing",       Decimal("1200"),  45, Decimal("18"), "Professional dental cleaning"),
                ("Teeth Whitening",           Decimal("4500"),  60, Decimal("18"), "In-clinic laser teeth whitening"),
                ("Fluoride Treatment",        Decimal("800"),   30, Decimal("18"), "Strengthens enamel and prevents decay"),
                ("Root Canal Treatment",      Decimal("7000"),  90, Decimal("18"), "Single-sitting endodontic therapy"),
                ("Dental Consultation",       Decimal("500"),   20, Decimal("18"), "Comprehensive dental check-up"),
            ]),
            ("Body Contouring", 4, [
                ("Cryolipolysis (Fat Freeze)", Decimal("6000"), 60, Decimal("18"), "Non-surgical fat reduction"),
                ("RF Body Tightening",         Decimal("4000"), 60, Decimal("18"), "Radiofrequency skin tightening"),
                ("Slimming Wrap",              Decimal("2500"), 60, Decimal("18"), "Detoxifying and inch-loss body wrap"),
            ]),
        ]

        for cat_name, cat_sort, services_in_cat in CATALOG:
            cat = ServiceCategory(
                id          = uuid.uuid4(),
                branch_id   = BID,
                name        = cat_name,
                description = f"{cat_name} treatments at HASTA Clinic",
                sort_order  = cat_sort,
                is_active   = True,
            )
            session.add(cat)
            await session.flush()

            for svc_idx, (svc_name, price, duration, gst, short_desc) in enumerate(services_in_cat):
                svc = Service(
                    id                 = uuid.uuid4(),
                    branch_id          = BID,
                    category_id        = cat.id,
                    name               = svc_name,
                    short_description  = short_desc,
                    price              = price,
                    duration_minutes   = duration,
                    gst_rate           = gst,
                    sort_order         = svc_idx,
                    is_active          = True,
                    is_bookable_online = True,
                )
                session.add(svc)

        await session.flush()

        # ═════════════════════════════════════════════════════════════════════
        # 2. USERS (7 staff members)
        # ═════════════════════════════════════════════════════════════════════
        print("→ Creating staff users…")

        USERS_RAW = [
            # (email, full_name, role, phone, password)
            ("admin@hasta.in",        "System Administrator", UserRole.SUPER_ADMIN,   "+919900000001", "Admin@1234"),
            ("manager@hasta.in",      "Priya Sharma",         UserRole.BRANCH_MGR,    "+919900000002", "Manager@1234"),
            ("dr.mehta@hasta.in",     "Dr. Rajesh Mehta",     UserRole.DOCTOR,        "+919900000003", "Doctor@1234"),
            ("dr.kapoor@hasta.in",    "Dr. Anjali Kapoor",    UserRole.DOCTOR,        "+919900000004", "Doctor@1234"),
            ("frontdesk@hasta.in",    "Sneha Patil",          UserRole.FRONT_DESK,    "+919900000005", "Front@1234"),
            ("cashier@hasta.in",      "Rohan Desai",          UserRole.CASHIER,       "+919900000006", "Cash@1234"),
            ("inventory@hasta.in",    "Kiran Joshi",          UserRole.INVENTORY_MGR, "+919900000007", "Inv@1234"),
        ]

        users: dict[str, User] = {}
        for email, name, role, phone, password in USERS_RAW:
            u = User(
                id              = uuid.uuid4(),
                branch_id       = BID,
                email           = email,
                hashed_password = pw(password),
                full_name       = name,
                phone           = phone,
                role            = role,
                is_active       = True,
            )
            session.add(u)
            users[email] = u

        await session.flush()
        ADMIN = users["admin@hasta.in"]
        DR_MEHTA  = users["dr.mehta@hasta.in"]
        DR_KAPOOR = users["dr.kapoor@hasta.in"]
        FRONT     = users["frontdesk@hasta.in"]
        CASHIER   = users["cashier@hasta.in"]

        # ═════════════════════════════════════════════════════════════════════
        # 3. PATIENTS (20)
        # ═════════════════════════════════════════════════════════════════════
        print("→ Creating patients…")

        PATIENTS_RAW = [
            # (first, last, dob, gender, phone, email, address, condition)
            ("Priya",    "Sharma",    "1992-03-14", "FEMALE", "9876501001", "priya.sharma@gmail.com",   "401 Koregaon Park, Pune",          "Acne scars, pigmentation"),
            ("Rahul",    "Mehta",     "1996-07-22", "MALE",   "9876501002", "rahul.mehta@gmail.com",    "12 Viman Nagar, Pune",             "Hair thinning, scalp issues"),
            ("Ananya",   "Patel",     "1999-11-05", "FEMALE", "9876501003", "ananya.patel@yahoo.com",   "7 Baner Road, Pune",               "Unwanted hair, dark spots"),
            ("Vikram",   "Singh",     "1979-04-18", "MALE",   "9876501004", "vikram.singh@hotmail.com", "88 Aundh, Pune",                   "Tooth decay, gingivitis"),
            ("Kavita",   "Nair",      "1986-09-30", "FEMALE", "9876501005", "kavita.nair@gmail.com",    "55 Wakad, Pune",                   "Anti-aging, wrinkles"),
            ("Arjun",    "Joshi",     "1993-01-12", "MALE",   "9876501006", "arjun.joshi@gmail.com",    "33 Kothrud, Pune",                 "Acne, oily skin"),
            ("Meera",    "Iyer",      "1982-06-25", "FEMALE", "9876501007", "meera.iyer@gmail.com",     "21 Pimpri, Pune",                  "Skin brightening, dullness"),
            ("Aditya",   "Kumar",     "1998-02-08", "MALE",   "9876501008", "aditya.kumar@outlook.com", "9 Hinjawadi, Pune",                "Beard shaping, acne"),
            ("Divya",    "Reddy",     "1989-12-19", "FEMALE", "9876501009", "divya.reddy@gmail.com",    "62 Magarpatta, Pune",              "Lip enhancement, skin care"),
            ("Sanjay",   "Desai",     "1972-08-03", "MALE",   "9876501010", "sanjay.desai@gmail.com",   "15 Hadapsar, Pune",                "RCT, crowns, implant consult"),
            ("Pooja",    "Gupta",     "1995-05-27", "FEMALE", "9876501011", "pooja.gupta@gmail.com",    "44 Undri, Pune",                   "Laser hair removal, facials"),
            ("Rohit",    "Malhotra",  "1987-10-14", "MALE",   "9876501012", "rohit.m@gmail.com",        "18 NIBM, Pune",                    "Hair loss, PRP therapy"),
            ("Sunita",   "Rao",       "1976-03-07", "FEMALE", "9876501013", "sunita.rao@gmail.com",     "77 Kondhwa, Pune",                 "Anti-aging, Botox consult"),
            ("Nikhil",   "Bhat",      "1991-07-16", "MALE",   "9876501014", "nikhil.bhat@gmail.com",    "29 Bavdhan, Pune",                 "Sports injury recovery, scars"),
            ("Asha",     "Kulkarni",  "1969-01-28", "FEMALE", "9876501015", "asha.kulkarni@gmail.com",  "5 Erandwane, Pune",                "Full dental work, whitening"),
            ("Karan",    "Verma",     "2000-09-03", "MALE",   "9876501016", "karan.verma@gmail.com",    "31 Shivajinagar, Pune",            "Acne treatment, chemical peel"),
            ("Shweta",   "Choudhary", "1983-04-21", "FEMALE", "9876501017", "shweta.c@gmail.com",       "50 Camp, Pune",                    "Bridal grooming package"),
            ("Manish",   "Agarwal",   "1980-11-09", "MALE",   "9876501018", "manish.agarwal@gmail.com", "14 Deccan, Pune",                  "Teeth whitening, scaling"),
            ("Deepa",    "Pillai",    "1988-06-15", "FEMALE", "9876501019", "deepa.pillai@gmail.com",   "67 Kalyani Nagar, Pune",           "HydraFacial, pigmentation"),
            ("Amit",     "Pandey",    "1995-02-26", "MALE",   "9876501020", "amit.pandey@gmail.com",    "22 Vishrantwadi, Pune",            "Full-body laser hair removal"),
        ]

        patients: list[Patient] = []
        for first, last, dob_str, gender, phone, email, address, condition in PATIENTS_RAW:
            p = Patient(
                id              = uuid.uuid4(),
                branch_id       = BID,
                hac_code        = next_hac(),
                first_name      = first,
                last_name       = last,
                dob             = datetime.date.fromisoformat(dob_str),
                gender          = gender,
                phone           = phone,
                email           = email,
                address         = address,
                medical_history = {"chief_complaint": condition, "allergies": "None known"},
                consent_signed_at = datetime.datetime.utcnow() - datetime.timedelta(days=random.randint(1, 90)),
                is_active       = True,
            )
            session.add(p)
            patients.append(p)

        await session.flush()

        # ═════════════════════════════════════════════════════════════════════
        # 4. INVENTORY — Categories + Items + GRN
        # ═════════════════════════════════════════════════════════════════════
        print("→ Creating inventory…")

        cats = {}
        for cat_name in ["Injectables & Fillers", "Skincare & Topicals", "Dental Supplies", "Consumables"]:
            c = InventoryCategory(branch_id=BID, name=cat_name, description=f"{cat_name} for clinic use")
            session.add(c)
            await session.flush()
            cats[cat_name] = c.id

        ITEMS_RAW = [
            # (name, sku, unit, reorder, qty, cost, category)
            ("Botox 100U Vial",              "BOT-100U",  "vials",  5,  20, Decimal("3500"), "Injectables & Fillers"),
            ("Juvederm Ultra 1ml",           "JUV-ULT1",  "units",  3,  12, Decimal("5200"), "Injectables & Fillers"),
            ("Chemical Peel 30% (TCA)",      "PEL-TCA30", "bottles",5,  15, Decimal("1200"), "Skincare & Topicals"),
            ("Hyaluronic Acid Serum 30ml",   "HA-SER30",  "bottles",10, 30, Decimal("450"),  "Skincare & Topicals"),
            ("Vitamin C Brightening Serum",  "VIT-C-SER", "bottles",8,  25, Decimal("380"),  "Skincare & Topicals"),
            ("Nitrile Gloves (Box 100)",     "GLV-NITR",  "boxes",  10, 50, Decimal("220"),  "Consumables"),
            ("Disposable Syringes 5ml",      "SYR-5ML",   "pieces", 50, 200,Decimal("12"),   "Consumables"),
            ("Sterile Saline 100ml",         "SAL-100ML", "bottles",20, 60, Decimal("45"),   "Consumables"),
            ("Dental Bonding Agent",         "DEN-BOND",  "units",  5,  15, Decimal("850"),  "Dental Supplies"),
            ("Teeth Whitening Gel 35%",      "WHT-GEL35", "units",  8,  20, Decimal("650"),  "Dental Supplies"),
            ("Composite Resin Kit",          "COM-RESIN", "kits",   3,  10, Decimal("2200"), "Dental Supplies"),
            ("PRP Centrifuge Tubes",         "PRP-TUBE",  "pieces", 20, 80, Decimal("85"),   "Consumables"),
        ]

        inv_items: dict[str, InventoryItem] = {}
        for name, sku, unit, reorder, qty, cost, cat_name in ITEMS_RAW:
            item = InventoryItem(
                id            = uuid.uuid4(),
                branch_id     = BID,
                category_id   = cats[cat_name],
                name          = name,
                sku           = sku,
                unit          = unit,
                reorder_level = Decimal(str(reorder)),
                current_stock = Decimal(str(qty)),
                unit_cost     = cost,
                is_active     = True,
            )
            session.add(item)
            inv_items[sku] = item

        await session.flush()

        # Create 2 GRNs and stock movements
        for grn_offset, supplier, items_subset in [
            (-45, "Aesthetic Pharma India Pvt Ltd", ["BOT-100U","JUV-ULT1","PEL-TCA30","HA-SER30","VIT-C-SER"]),
            (-20, "Medistore Wholesale",             ["GLV-NITR","SYR-5ML","SAL-100ML","DEN-BOND","WHT-GEL35","COM-RESIN","PRP-TUBE"]),
        ]:
            grn_date   = d(grn_offset)
            grn_total  = Decimal("0")
            grn        = GoodsReceivedNote(
                id                  = uuid.uuid4(),
                branch_id           = BID,
                created_by_id       = ADMIN.id,
                grn_number          = next_grn(),
                supplier_name       = supplier,
                supplier_invoice_no = f"SI-{random.randint(10000,99999)}",
                received_date       = grn_date,
                total_value         = Decimal("0"),  # updated below
            )
            session.add(grn)
            await session.flush()

            for sku in items_subset:
                item = inv_items[sku]
                qty  = Decimal(str(random.randint(10, 30)))
                cost = item.unit_cost or Decimal("100")
                tc   = (qty * cost).quantize(Decimal("0.01"))
                grn_total += tc

                session.add(GRNItem(
                    grn_id            = grn.id,
                    inventory_item_id = item.id,
                    quantity_received = qty,
                    unit_cost         = cost,
                    total_cost        = tc,
                    batch_number      = f"BT-{random.randint(1000,9999)}",
                    expiry_date       = d(365 + random.randint(0, 365)),
                ))
                session.add(StockMovement(
                    id                = uuid.uuid4(),
                    branch_id         = BID,
                    inventory_item_id = item.id,
                    movement_type     = MovementType.GRN,
                    quantity_delta    = qty,
                    stock_after       = item.current_stock,
                    reference_id      = grn.id,
                    reference_type    = "GRN",
                    notes             = f"GRN from {supplier}",
                ))

            grn.total_value = grn_total

        # Simulate 2 low-stock items so the alert appears on dashboard
        inv_items["BOT-100U"].current_stock = Decimal("3")   # below reorder=5
        inv_items["DEN-BOND"].current_stock = Decimal("2")   # below reorder=5
        await session.flush()

        # ═════════════════════════════════════════════════════════════════════
        # 5. PACKAGES (4)
        # ═════════════════════════════════════════════════════════════════════
        print("→ Creating service packages…")

        PKGS_RAW = [
            # (name, cat, sessions, days, price, items)
            ("Laser Hair Reduction — Full Body",
             PackageCategory.SKIN, 8, 365, Decimal("28000"),
             [("Laser Hair Reduction Session", 8)]),

            ("Anti-Aging Facial Package",
             PackageCategory.SKIN, 4, 180, Decimal("12000"),
             [("HydraFacial", 2), ("Chemical Peel", 1), ("Collagen Booster", 1)]),

            ("Dental Care & Whitening Bundle",
             PackageCategory.DENTAL, 3, 120, Decimal("9000"),
             [("Scaling & Polishing", 1), ("Teeth Whitening", 1), ("Fluoride Treatment", 1)]),

            ("PRP Hair Growth Program",
             PackageCategory.HAIR, 6, 270, Decimal("18000"),
             [("PRP Hair Treatment Session", 6)]),
        ]

        packages: list[Package] = []
        for name, cat, sessions, days, price, items in PKGS_RAW:
            pkg = Package(
                id             = uuid.uuid4(),
                branch_id      = BID,
                name           = name,
                description    = f"{sessions}-session package — results in {days} days",
                category       = cat,
                total_sessions = sessions,
                validity_days  = days,
                price          = price,
                gst_rate       = GST,
                is_active      = True,
            )
            session.add(pkg)
            await session.flush()
            for svc_name, qty in items:
                session.add(PackageItem(
                    package_id        = pkg.id,
                    service_name      = svc_name,
                    sessions_included = qty,
                    sort_order        = 1,
                ))
            packages.append(pkg)

        await session.flush()

        # ═════════════════════════════════════════════════════════════════════
        # 6. APPOINTMENTS (35) — past, today, future
        # ═════════════════════════════════════════════════════════════════════
        print("→ Creating appointments…")

        SERVICES = [
            ("Botox — Forehead Lines",            Decimal("8000"),  DR_MEHTA),
            ("Dermal Filler — Nasolabial Folds",  Decimal("12000"), DR_MEHTA),
            ("HydraFacial",                       Decimal("3500"),  DR_KAPOOR),
            ("Chemical Peel (TCA 30%)",            Decimal("2500"),  DR_KAPOOR),
            ("Laser Hair Reduction — Underarms",  Decimal("2000"),  DR_KAPOOR),
            ("PRP Hair Treatment",                Decimal("6000"),  DR_MEHTA),
            ("Carbon Laser Facial",               Decimal("4000"),  DR_KAPOOR),
            ("Scaling & Polishing",               Decimal("1500"),  DR_MEHTA),
            ("Root Canal Treatment",              Decimal("4500"),  DR_MEHTA),
            ("Teeth Whitening (In-clinic)",       Decimal("5000"),  DR_MEHTA),
            ("Lip Augmentation (Filler)",         Decimal("15000"), DR_MEHTA),
            ("Acne Scar Treatment",               Decimal("3000"),  DR_KAPOOR),
        ]

        # Track appointments for invoice creation
        completed_appts: list[tuple[Appointment, str, Decimal, User]] = []
        all_appts: list[Appointment] = []

        def make_appt(patient, status, appt_date, hour, svc_name, price, doctor,
                      channel=BookingChannel.WALK_IN, queue=None):
            appt = Appointment(
                id               = uuid.uuid4(),
                branch_id        = BID,
                patient_id       = patient.id,
                doctor_id        = doctor.id,
                appointment_date = appt_date,
                start_time       = t(hour),
                end_time         = t(hour + 1) if hour < 23 else t(hour),
                duration_minutes = 45,
                channel          = channel,
                status           = status,
                notes            = f"Patient: {patient.first_name}. Service: {svc_name}",
            )
            if queue:
                appt.queue_token = queue
            if status == AppointmentStatus.COMPLETED:
                appt.checked_in_at = datetime.datetime.combine(
                    appt_date, t(hour)) - datetime.timedelta(minutes=15)
            return appt

        # ── PAST COMPLETED (14) — generate invoices for these ───────────────
        past_configs = [
            # (patient_idx, days_ago, hour, svc_idx)
            (0,  -3,  10, 0),   # Priya — Botox
            (1,  -7,  11, 5),   # Rahul — PRP Hair
            (2,  -10, 14, 2),   # Ananya — HydraFacial
            (3,  -5,  9,  7),   # Vikram — Scaling
            (4,  -14, 10, 1),   # Kavita — Filler
            (5,  -21, 15, 3),   # Arjun — Chemical Peel
            (6,  -8,  11, 6),   # Meera — Carbon Laser
            (7,  -2,  14, 3),   # Aditya — Chemical Peel
            (8,  -12, 10, 10),  # Divya — Lip Augmentation
            (9,  -18, 9,  8),   # Sanjay — RCT
            (10, -6,  11, 4),   # Pooja — Laser Hair
            (11, -30, 10, 5),   # Rohit — PRP Hair
            (12, -25, 14, 0),   # Sunita — Botox
            (14, -45, 9,  9),   # Asha — Teeth Whitening
        ]
        for pat_idx, days, hour, svc_idx in past_configs:
            svc_name, price, doctor = SERVICES[svc_idx]
            appt = make_appt(
                patients[pat_idx], AppointmentStatus.COMPLETED,
                d(days), hour, svc_name, price, doctor,
            )
            session.add(appt)
            all_appts.append(appt)
            completed_appts.append((appt, svc_name, price, doctor))

        # ── PAST CANCELLED (3) ────────────────────────────────────────────────
        for pat_idx, days, hour, svc_idx in [(13, -4, 10, 2), (15, -9, 11, 3), (16, -15, 14, 0)]:
            svc_name, price, doctor = SERVICES[svc_idx]
            appt = make_appt(
                patients[pat_idx], AppointmentStatus.CANCELLED,
                d(days), hour, svc_name, price, doctor,
            )
            appt.cancellation_reason = "Patient requested reschedule"
            session.add(appt); all_appts.append(appt)

        # ── PAST NO-SHOW (2) ──────────────────────────────────────────────────
        for pat_idx, days, hour, svc_idx in [(17, -6, 10, 1), (18, -11, 11, 4)]:
            svc_name, price, doctor = SERVICES[svc_idx]
            appt = make_appt(
                patients[pat_idx], AppointmentStatus.NO_SHOW,
                d(days), hour, svc_name, price, doctor,
            )
            session.add(appt); all_appts.append(appt)

        # ── TODAY (5) ─────────────────────────────────────────────────────────
        today_appts = [
            (0,  AppointmentStatus.COMPLETED,    10, 0,  1),
            (2,  AppointmentStatus.IN_PROGRESS,  11, 2,  2),
            (4,  AppointmentStatus.CHECKED_IN,   14, 0,  3),
            (6,  AppointmentStatus.CONFIRMED,    15, 6,  4),
            (8,  AppointmentStatus.BOOKED,       16, 10, 5),
        ]
        for pat_idx, status, hour, svc_idx, q in today_appts:
            svc_name, price, doctor = SERVICES[svc_idx]
            appt = make_appt(
                patients[pat_idx], status,
                today(), hour, svc_name, price, doctor,
                channel=BookingChannel.WEB if pat_idx % 2 == 0 else BookingChannel.WALK_IN,
                queue=q,
            )
            session.add(appt); all_appts.append(appt)
            if status == AppointmentStatus.COMPLETED:
                completed_appts.append((appt, svc_name, price, doctor))

        # ── FUTURE (11) ───────────────────────────────────────────────────────
        future_slots = [
            (1,  1,  9,  5,  BookingChannel.WHATSAPP),
            (3,  1,  11, 8,  BookingChannel.WEB),
            (5,  2,  10, 3,  BookingChannel.WALK_IN),
            (7,  2,  14, 6,  BookingChannel.PHONE),
            (9,  3,  9,  9,  BookingChannel.WEB),
            (10, 3,  11, 4,  BookingChannel.WHATSAPP),
            (11, 5,  10, 5,  BookingChannel.WALK_IN),
            (12, 5,  14, 0,  BookingChannel.WEB),
            (13, 7,  9,  2,  BookingChannel.PHONE),
            (15, 7,  11, 7,  BookingChannel.WALK_IN),
            (16, 10, 14, 11, BookingChannel.WEB),
        ]
        for pat_idx, days_ahead, hour, svc_idx, channel in future_slots:
            svc_name, price, doctor = SERVICES[svc_idx]
            status = AppointmentStatus.CONFIRMED if days_ahead <= 3 else AppointmentStatus.BOOKED
            appt = make_appt(
                patients[pat_idx], status,
                d(days_ahead), hour, svc_name, price, doctor, channel=channel,
            )
            session.add(appt); all_appts.append(appt)

        await session.flush()

        # ═════════════════════════════════════════════════════════════════════
        # 7. CLINICAL NOTES (for all COMPLETED appointments)
        # ═════════════════════════════════════════════════════════════════════
        print("→ Creating clinical notes…")

        NOTES = [
            ("Patient presents with deep forehead rhytids. Denies any prior Botox.",
             "Moderate horizontal forehead lines, 2 vertical glabellar lines. Skin hydration good.",
             "Dynamic forehead rhytids, glabellar lines grade 2.",
             "Botox 20U forehead, 10U glabellar. Review in 2 weeks."),
            ("Hair loss for past 2 years. No hormonal conditions.",
             "Hamilton-Norwood Scale II. Scalp healthy, no seborrhoeic dermatitis.",
             "Androgenetic alopecia, mild-moderate.",
             "PRP scalp injections x6 sessions monthly. Minoxidil 5% topical."),
            ("Dull, uneven skin. Wants brighter complexion.",
             "Fitzpatrick type III. Mild PIH, no active acne.",
             "Post-inflammatory hyperpigmentation, dullness.",
             "HydraFacial with Vit-C boost. SPF 50 daily. Review in 4 weeks."),
            ("Tooth pain for 3 weeks, hot sensitivity.",
             "Caries in #36 extending to pulp. Periapical radiolucency on X-ray.",
             "Pulpitis #36, periapical abscess.",
             "RCT #36 — 2 sitting procedure. Amoxicillin 500mg x5 days."),
            ("Nasolabial folds, volume loss in cheeks.",
             "Moderate NLF, mild malar volume loss. Good skin turgor.",
             "Mid-face volume loss, nasolabial fold grade 3.",
             "Juvederm Ultra 1ml NLF. Review 2 weeks for correction."),
            ("Acne lesions, open pores.",
             "Comedones, papules grade II on cheeks, T-zone. No cysts.",
             "Acne vulgaris grade II.",
             "TCA 30% peel. Salicylic wash, retinol 0.05% at night. No sun exposure."),
            ("Wants skin brightening for event.",
             "Fitzpatrick II, sebaceous skin, some comedones.",
             "Congested skin, mild pigmentation.",
             "Carbon laser peel. Hydrating serum post-procedure. SPF mandatory."),
            ("Open pores, rough texture.",
             "Large pores, surface sebum, no active infection.",
             "Sebaceous skin, coarse texture.",
             "TCA 20% superficial peel. Niacinamide serum morning."),
            ("Lip thinning, wants fuller lips.",
             "Thin upper lip vermillion, slight asymmetry.",
             "Lip hypoplasia, mild asymmetry.",
             "HA filler 1ml lips (0.5U upper, 0.5U lower). Arnica post-care."),
            ("Multiple caries, teeth sensitivity.",
             "Caries in #16, #26, #46. Calculus, gingivitis.",
             "Multiple caries, chronic periodontitis.",
             "Full mouth scaling today. Composite restorations x3 next sitting."),
            ("Bikini area and underarms laser.",
             "Fitzpatrick IV. Hair density medium. Skin intact, no active irritation.",
             "Unwanted hair — bikini, underarms.",
             "Diode laser session 1. SPF post. Avoid shaving between sessions."),
            ("Hair fall increased. Scalp itchy.",
             "Diffuse hair fall, telogen effluvium pattern. Scalp slightly inflamed.",
             "Telogen effluvium, probable nutritional deficiency.",
             "PRP session 1. Biotin supplements. Haematology workup."),
            ("Wants preventive anti-aging.",
             "Periorbital fine lines, slight brow ptosis.",
             "Early periorbital aging, mild crow's feet.",
             "Botox 12U crow's feet bilateral. Hydrating serum. Review 3 weeks."),
            ("Old fillings breaking, pain on biting.",
             "Fractured amalgam #15. #45 restoration marginal failure.",
             "Failed restorations #15, #45.",
             "Replace with composite. Fluoride treatment post."),
            ("Stained teeth, pre-wedding.",
             "Extrinsic staining, calculus. No sensitivity.",
             "Extrinsic staining, plaque.",
             "Scaling + in-clinic whitening. Maintenance tray given."),
        ]

        for i, (appt, svc_name, price, doctor) in enumerate(completed_appts):
            note_data = NOTES[i % len(NOTES)]
            fu_days = random.choice([7, 14, 21, 30, None])
            note = ClinicalNote(
                id             = uuid.uuid4(),
                appointment_id = appt.id,
                patient_id     = appt.patient_id,
                doctor_id      = doctor.id,
                subjective     = note_data[0],
                objective      = note_data[1],
                assessment     = note_data[2],
                plan           = note_data[3],
                prescription   = f"As discussed. Follow-up in {fu_days} days." if fu_days else "As discussed.",
                follow_up_days = fu_days,
                before_photos  = [],
                after_photos   = [],
            )
            session.add(note)

        await session.flush()

        # ═════════════════════════════════════════════════════════════════════
        # 8. INVOICES + PAYMENTS (for completed appointments)
        # ═════════════════════════════════════════════════════════════════════
        print("→ Creating invoices & payments…")

        PAYMENT_MODES = [PaymentMode.CASH, PaymentMode.CARD, PaymentMode.UPI, PaymentMode.CARD]

        def build_invoice(appt, svc_name, price, doctor, status, discount_pct=Decimal("0")):
            inv_id   = uuid.uuid4()
            qty      = Decimal("1")
            gst_rate = GST
            unit_p   = price
            taxable, cgst, sgst, total = gst_calc(unit_p, qty, discount_pct, gst_rate)
            subtotal = (unit_p * qty).quantize(Decimal("0.01"))
            disc_amt = (subtotal * discount_pct / 100).quantize(Decimal("0.01"))

            inv = Invoice(
                id               = inv_id,
                branch_id        = BID,
                patient_id       = appt.patient_id,
                appointment_id   = appt.id,
                doctor_id        = doctor.id,
                invoice_number   = next_inv(),
                invoice_date     = str(appt.appointment_date),
                due_date         = str(appt.appointment_date),
                subtotal         = subtotal,
                discount_amount  = disc_amt,
                taxable_amount   = taxable,
                cgst_amount      = cgst,
                sgst_amount      = sgst,
                igst_amount      = Decimal("0"),
                total_tax        = cgst + sgst,
                total_amount     = total,
                amount_paid      = total if status == InvoiceStatus.PAID else Decimal("0"),
                balance_due      = Decimal("0") if status == InvoiceStatus.PAID else total,
                status           = status,
                zoho_sync_status = ZohoSyncStatus.PENDING,
                finalized_at     = datetime.datetime.utcnow() if status != InvoiceStatus.DRAFT else None,
            )
            item = InvoiceItem(
                invoice_id   = inv_id,
                item_type    = InvoiceItemType.SERVICE,
                description  = svc_name,
                quantity     = qty,
                unit_price   = unit_p,
                discount_pct = discount_pct,
                taxable_amt  = taxable,
                gst_rate     = gst_rate,
                cgst_rate    = CGST_SGST,
                sgst_rate    = CGST_SGST,
                cgst_amount  = cgst,
                sgst_amount  = sgst,
                igst_amount  = Decimal("0"),
                total_amount = total,
            )
            return inv, item

        # 12 PAID, 2 CONFIRMED, 1 PARTIALLY_PAID
        statuses = (
            [InvoiceStatus.PAID] * 12
            + [InvoiceStatus.CONFIRMED] * 2
            + [InvoiceStatus.PARTIALLY_PAID] * 1
        )
        discounts = [Decimal("0")] * 10 + [Decimal("10")] * 3 + [Decimal("5")] * 2

        all_invoices: list[Invoice] = []

        for i, (appt, svc_name, price, doctor) in enumerate(completed_appts):
            status  = statuses[i % len(statuses)]
            disc    = discounts[i % len(discounts)]
            inv, item = build_invoice(appt, svc_name, price, doctor, status, disc)
            session.add(inv)
            session.add(item)
            all_invoices.append(inv)

        await session.flush()

        # Payments for PAID invoices
        for i, inv in enumerate(all_invoices):
            if inv.status != InvoiceStatus.PAID:
                continue
            appt_date = inv.invoice_date  # string YYYY-MM-DD
            mode      = PAYMENT_MODES[i % len(PAYMENT_MODES)]
            pay = Payment(
                id                   = uuid.uuid4(),
                invoice_id           = inv.id,
                branch_id            = BID,
                posted_by_user_id    = CASHIER.id,
                payment_mode         = mode,
                status               = PaymentStatus.SUCCESS,
                amount               = inv.total_amount,
                total_amount         = inv.total_amount,
                payment_date         = appt_date,
                business_date        = datetime.date.fromisoformat(appt_date),
                receipt_number       = next_pay(),
                reference_number     = f"REF{random.randint(100000,999999)}" if mode == PaymentMode.UPI else None,
                is_split_payment     = False,
                reconciliation_status = ReconciliationStatus.OPEN,
            )
            session.add(pay)

        # Partial payment for PARTIALLY_PAID
        for inv in all_invoices:
            if inv.status != InvoiceStatus.PARTIALLY_PAID:
                continue
            partial = (inv.total_amount / 2).quantize(Decimal("0.01"))
            inv.amount_paid = partial
            inv.balance_due = inv.total_amount - partial
            pay = Payment(
                id                   = uuid.uuid4(),
                invoice_id           = inv.id,
                branch_id            = BID,
                posted_by_user_id    = CASHIER.id,
                payment_mode         = PaymentMode.CASH,
                status               = PaymentStatus.SUCCESS,
                amount               = partial,
                total_amount         = partial,
                payment_date         = inv.invoice_date,
                business_date        = datetime.date.fromisoformat(inv.invoice_date),
                receipt_number       = next_pay(),
                is_split_payment     = False,
                reconciliation_status = ReconciliationStatus.OPEN,
            )
            session.add(pay)

        await session.flush()

        # ═════════════════════════════════════════════════════════════════════
        # 9. PATIENT PACKAGES (8) — some with remaining sessions
        # ═════════════════════════════════════════════════════════════════════
        print("→ Creating patient packages…")

        pkg_configs = [
            # (patient_idx, pkg_idx, sessions_used, days_ago_purchase)
            (0,  0, 2, 30),   # Priya — Laser Hair, 6 left
            (1,  3, 1, 45),   # Rahul — PRP, 5 left
            (2,  1, 3, 60),   # Ananya — Facial, 1 left
            (4,  0, 5, 90),   # Kavita — Laser Hair, 3 left
            (10, 0, 0, 10),   # Pooja — Laser Hair, all left
            (11, 3, 4, 120),  # Rohit — PRP, 2 left
            (14, 2, 2, 80),   # Asha — Dental, 1 left
            (19, 0, 1, 20),   # Amit — Laser Hair, 7 left
        ]

        for pat_idx, pkg_idx, used, days_ago in pkg_configs:
            pkg       = packages[pkg_idx]
            purchase  = d(-days_ago)
            expiry    = purchase + datetime.timedelta(days=pkg.validity_days)
            remaining = pkg.total_sessions - used
            status    = PackageStatus.ACTIVE if remaining > 0 and expiry >= today() else PackageStatus.COMPLETED

            pp = PatientPackage(
                id                 = uuid.uuid4(),
                patient_id         = patients[pat_idx].id,
                package_id         = pkg.id,
                branch_id          = BID,
                purchase_date      = purchase,
                expiry_date        = expiry,
                sessions_total     = pkg.total_sessions,
                sessions_used      = used,
                sessions_remaining = remaining,
                status             = status,
            )
            session.add(pp)

            # Add session records for used sessions
            for s in range(used):
                session.add(PatientPackageSession(
                    id                 = uuid.uuid4(),
                    patient_package_id = pp.id,
                    branch_id          = BID,
                    session_number     = s + 1,
                    consumed_at        = purchase + datetime.timedelta(days=(s + 1) * 21),
                    service_name       = pkg.name,
                ))

        await session.flush()

        # ═════════════════════════════════════════════════════════════════════
        # 10. AUTOMATION RULES (3 practical examples)
        # ═════════════════════════════════════════════════════════════════════
        print("→ Creating automation rules…")

        rules = [
            AutomationRule(
                id             = uuid.uuid4(),
                branch_id      = BID,
                created_by_id  = ADMIN.id,
                name           = "No-Show Fee — ₹500",
                description    = "Automatically creates a ₹500 consultation fee invoice when any appointment is marked No-Show.",
                trigger_event  = "APPOINTMENT_NO_SHOW",
                conditions     = [],
                action_type    = "APPLY_NO_SHOW_FEE",
                action_config  = {"amount": 500, "description": "No-show consultation fee"},
                cooldown_hours = 24,
                is_active      = True,
            ),
            AutomationRule(
                id             = uuid.uuid4(),
                branch_id      = BID,
                created_by_id  = ADMIN.id,
                name           = "Birthday Greeting — WhatsApp",
                description    = "Sends a personalised birthday wish via WhatsApp to patients on their birthday.",
                trigger_event  = "PATIENT_BIRTHDAY",
                conditions     = [],
                action_type    = "SEND_WHATSAPP",
                action_config  = {
                    "message": (
                        "🎂 Happy Birthday, {{patient_name}}!\n\n"
                        "Wishing you a year full of health and happiness from all of us at HASTA Wellness Clinic.\n\n"
                        "Enjoy 10% off your next visit as a birthday treat! 🎉"
                    )
                },
                cooldown_hours = 8760,  # once per year
                is_active      = True,
            ),
            AutomationRule(
                id             = uuid.uuid4(),
                branch_id      = BID,
                created_by_id  = ADMIN.id,
                name           = "Package Expiry — 7-Day Warning",
                description    = "Sends a WhatsApp reminder to patients whose package expires within 7 days.",
                trigger_event  = "PACKAGE_EXPIRING",
                conditions     = [{"field": "package.days_to_expiry", "op": "lte", "value": 7}],
                action_type    = "SEND_WHATSAPP",
                action_config  = {
                    "message": (
                        "⚠️ Hi {{patient_name}}, your *{{package_name}}* package at HASTA Clinic "
                        "expires in *{{amount}} days*.\n\n"
                        "Please schedule your remaining sessions soon. Call us at +91-20-2550-1234."
                    )
                },
                cooldown_hours = 24,
                is_active      = True,
            ),
        ]
        for r in rules:
            session.add(r)

        await session.flush()
        await session.commit()

    # ═════════════════════════════════════════════════════════════════════════
    # SUMMARY
    # ═════════════════════════════════════════════════════════════════════════
    print("\n" + "═" * 56)
    print("  ✅  SEEDING COMPLETE")
    print("═" * 56)
    print(f"\n  Branch : HASTA Wellness & Aesthetic Clinic, Pune")
    print(f"  Code   : PUNE01\n")
    print("  ── Staff Login Credentials ────────────────────────")
    creds = [
        ("Super Admin",    "admin@hasta.in",        "Admin@1234"),
        ("Branch Manager", "manager@hasta.in",      "Manager@1234"),
        ("Doctor (Mehta)", "dr.mehta@hasta.in",     "Doctor@1234"),
        ("Doctor (Kapoor)","dr.kapoor@hasta.in",    "Doctor@1234"),
        ("Front Desk",     "frontdesk@hasta.in",    "Front@1234"),
        ("Cashier",        "cashier@hasta.in",      "Cash@1234"),
        ("Inventory Mgr",  "inventory@hasta.in",    "Inv@1234"),
    ]
    for role, email, pwd in creds:
        print(f"  {role:<18} {email:<28} {pwd}")

    print("\n  ── Data Summary ───────────────────────────────────")
    print("  20 patients  |  35 appointments  |  15 invoices")
    print("  15 clinical notes  |  4 packages  |  8 patient packages")
    print("  12 inventory items |  2 GRNs      |  3 automation rules")
    print("  2 low-stock alerts (Botox + Dental Bonding Agent)")
    print("\n" + "═" * 56 + "\n")


if __name__ == "__main__":
    asyncio.run(seed())
