#!/usr/bin/env python3
"""
HASTA Clinic Platform — Complete Patient-Staff Flow Seeder
==========================================================
Demonstrates four end-to-end patient journeys from registration through
post-treatment care, populating every model the journey actually touches.

Run AFTER the base seed has populated branch / users / services / packages /
inventory:

    docker compose exec backend python seed.py             # base data
    docker compose exec backend python seed_complete_flow.py

Re-run safely with --force to wipe just the flow-demo data:

    docker compose exec backend python seed_complete_flow.py --force

Patients created (HAC codes are auto-assigned beyond the existing base):

    1. Aarti Joshi      — first-visit online booking, full happy path
                          Customer self-register → online booking with
                          deposit → consents → check-in → consultation →
                          batch-traced consumable → invoice paid → 4
                          aftercare follow-ups scheduled.

    2. Rohan Iyer       — returning patient redeeming a package session
                          Active PRP package → books session 4 via
                          WhatsApp → completes → session decrement →
                          no invoice (covered by package).

    3. Vikram Nair      — multi-sitting dental course in progress
                          Treatment plan with 3 items → sitting #1 done
                          last week → sitting #2 today (IN_PROGRESS) →
                          DENTAL consent + photography consent →
                          batch-traced composite resin dispersed.

    4. Sneha Kulkarni   — no-show recovery flow
                          Online booking with deposit captured →
                          patient no-shows → automation rule fires →
                          appointment.no_show DomainEvent → ₹500 fee
                          invoice → rebook scheduled for next week.

All amounts INR. GST 18% (CGST 9% + SGST 9%).
"""
from __future__ import annotations

import asyncio
import datetime
import random
import sys
import uuid
from decimal import Decimal

import bcrypt

# ── Bootstrap app path ────────────────────────────────────────────────────────
sys.path.insert(0, "/app")

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal as async_session_factory

# Models — explicit imports keep the dependency graph visible.
from app.db.models.branch              import Branch
from app.db.models.user                import User, UserRole
from app.db.models.patient             import Patient, Gender
from app.db.models.customer            import Customer
from app.db.models.customer_patient    import CustomerPatient
from app.db.models.service             import Service, ServiceCategory, DepositType
from app.db.models.appointment         import (
    Appointment, AppointmentStatus, BookingChannel,
)
from app.db.models.appointment_followup import (
    AppointmentFollowup, FollowupKind, FollowupStatus, LEAD_TIME_HOURS,
)
from app.db.models.patient_consent     import PatientConsent, ConsentKind
from app.db.models.clinical            import (
    ClinicalNote,
    TreatmentPlan, TreatmentPlanItem, TreatmentPlanStatus,
    DentalSitting, DentalSittingItem,
)
from app.db.models.clinical_photo      import (
    ClinicalPhoto, PhotoType, WatermarkStatus, StorageBackendName,
)
from app.db.models.invoice             import (
    Invoice, InvoiceItem, InvoiceStatus, InvoiceItemType, ZohoSyncStatus,
)
from app.db.models.payment             import (
    Payment, PaymentMode, PaymentStatus, ReconciliationStatus,
)
from app.db.models.payment_intent      import (
    PaymentIntent, PaymentIntentStatus, PaymentIntentPurpose,
    PaymentGatewayProvider,
)
from app.db.models.package             import (
    Package, PackageCategory, PackageItem,
    PatientPackage, PatientPackageSession, PackageStatus,
)
from app.db.models.inventory           import (
    InventoryItem, GoodsReceivedNote, GRNItem,
    StockDispersal, StockDispersalItem,
    StockMovement, MovementType,
)
from app.db.models.domain_event        import DomainEvent
from app.db.models.lead                 import (
    Lead, LeadStage, LeadLostReason, LeadScoreBucket,
    LeadActivity, LeadActivityType,
)
from app.db.models.marketing            import (
    MarketingSegment, MarketingStaticList, MarketingStaticListMember,
    MarketingCampaign, CampaignEnrollment, CampaignSend,
    CampaignEngagement, CampaignConversion, MarketingPreferenceAudit,
)
from app.events.types                  import EventName


# ── Helpers ───────────────────────────────────────────────────────────────────

def now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)

def today() -> datetime.date:
    return datetime.date.today()

def d(days_offset: int) -> datetime.date:
    return today() + datetime.timedelta(days=days_offset)

def t(hour: int, minute: int = 0) -> datetime.time:
    return datetime.time(hour, minute)

def ts(date: datetime.date, hour: int, minute: int = 0) -> datetime.datetime:
    """Compose an aware UTC datetime from a date and HH:MM."""
    return datetime.datetime.combine(
        date, datetime.time(hour, minute), tzinfo=datetime.timezone.utc,
    )

def gst_split(unit_price: Decimal, qty: Decimal,
              disc_pct: Decimal = Decimal("0"),
              gst_rate: Decimal = Decimal("18")) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal]:
    """Returns (subtotal, discount_amt, taxable, cgst, sgst, total)."""
    subtotal = (unit_price * qty).quantize(Decimal("0.01"))
    discount = (subtotal * disc_pct / 100).quantize(Decimal("0.01"))
    taxable  = (subtotal - discount).quantize(Decimal("0.01"))
    cgst     = (taxable * gst_rate / 2 / 100).quantize(Decimal("0.01"))
    sgst     = cgst
    total    = (taxable + cgst + sgst).quantize(Decimal("0.01"))
    return subtotal, discount, taxable, cgst, sgst, total


# Sequence generators that pick up where the base seed leaves off.
# These are seeded inside seed() so the first call hits the DB.
_inv_seq = 100   # base seed uses 1..N; 100 is well clear.
_pay_seq = 100
_grn_seq = 100
_hac_seq = 100   # base uses HAC00001..HAC00020; 100+ is safe.

def next_inv(branch_code="PUNE01") -> str:
    global _inv_seq; _inv_seq += 1
    return f"INV-{branch_code}-{today().year}-{_inv_seq:04d}"

def next_pay() -> str:
    global _pay_seq; _pay_seq += 1
    return f"RCP-{today().year}-{_pay_seq:05d}"

def next_grn() -> str:
    global _grn_seq; _grn_seq += 1
    return f"GRN-{today().year}-{_grn_seq:04d}"

def next_hac() -> str:
    global _hac_seq; _hac_seq += 1
    return f"HAC{_hac_seq:05d}"


# Marker used to identify rows created by THIS seed for safe --force cleanup.
FLOW_TAG = "[seed_complete_flow]"


# ── Enum-cast inserts ─────────────────────────────────────────────────────────
# A handful of columns (patient_consents.kind, clinical_photos.photo_type /
# storage_backend / watermark_status) have a Postgres ENUM type at the DB
# layer but are declared as String in the SQLAlchemy model. asyncpg refuses
# the implicit VARCHAR → enum cast that psycopg would tolerate, so we bypass
# the ORM for these inserts and emit raw SQL with explicit ::enum casts.

async def _insert_consent(session, **fields):
    """INSERT a row into patient_consents with kind cast to consent_kind_enum."""
    fields.setdefault("id", uuid.uuid4())
    cols = list(fields.keys())
    # Build VALUES clause: every column → :name except kind which needs an
    # explicit cast. We use CAST(... AS enum) rather than ::enum because
    # SQLAlchemy's parameter parser treats `::` as ambiguous and refuses
    # to substitute the parameter on the left side of it.
    values_parts = []
    for c in cols:
        if c == "kind":
            values_parts.append("CAST(:kind AS consent_kind_enum)")
        else:
            values_parts.append(f":{c}")
    sql = (
        f"INSERT INTO patient_consents ({', '.join(cols)}) "
        f"VALUES ({', '.join(values_parts)})"
    )
    await session.execute(text(sql), fields)
    return fields["id"]


async def _insert_clinical_photo(session, **fields):
    """INSERT a row into clinical_photos with three enum-typed columns cast."""
    fields.setdefault("id", uuid.uuid4())
    cols = list(fields.keys())
    enum_casts = {
        "photo_type":       "clinical_photo_type_enum",
        "storage_backend":  "clinical_photo_storage_backend_enum",
        "watermark_status": "clinical_photo_watermark_status_enum",
    }
    values_parts = [
        f"CAST(:{c} AS {enum_casts[c]})" if c in enum_casts else f":{c}"
        for c in cols
    ]
    sql = (
        f"INSERT INTO clinical_photos ({', '.join(cols)}) "
        f"VALUES ({', '.join(values_parts)})"
    )
    await session.execute(text(sql), fields)
    return fields["id"]


# ──────────────────────────────────────────────────────────────────────────────
# Main seeder
# ──────────────────────────────────────────────────────────────────────────────

async def seed():
    print("\n" + "═" * 72)
    print("  HASTA Clinic — Complete Patient-Staff Flow Seeder")
    print("═" * 72 + "\n")

    force = "--force" in sys.argv

    async with async_session_factory() as session:

        # ── Preflight: base data must exist ──────────────────────────────────
        branch = await session.scalar(
            select(Branch).where(Branch.code == "PUNE01")
        )
        if not branch:
            print("⛔ Base seed not run yet.")
            print("   Run:  docker compose exec backend python seed.py")
            print("   Then: docker compose exec backend python seed_complete_flow.py\n")
            return

        BID = branch.id
        print(f"✓ Branch found: {branch.name} ({branch.code})")

        # ── Resolve staff users we need by role ──────────────────────────────
        users_by_email = {
            u.email: u
            for u in (await session.scalars(
                select(User).where(User.branch_id == BID)
            )).all()
        }
        try:
            ADMIN     = users_by_email["admin@hasta.in"]
            MANAGER   = users_by_email["manager@hasta.in"]
            DR_MEHTA  = users_by_email["dr.mehta@hasta.in"]
            DR_KAPOOR = users_by_email["dr.kapoor@hasta.in"]
            FRONT     = users_by_email["frontdesk@hasta.in"]
            CASHIER   = users_by_email["cashier@hasta.in"]
        except KeyError as e:
            print(f"⛔ Required staff user missing: {e}")
            print("   Run the base seed first.\n")
            return
        print(f"✓ Staff resolved: {len(users_by_email)} users")

        # ── Resolve services we'll book ──────────────────────────────────────
        services = {
            s.name: s
            for s in (await session.scalars(
                select(Service).where(Service.branch_id == BID)
            )).all()
        }
        required = [
            "HydraFacial",
            "PRP Hair Treatment",
            "Root Canal Treatment",
            "Botox — Forehead Lines",
        ]
        for name in required:
            if name not in services:
                print(f"⛔ Required service missing: {name!r}")
                print("   Run the base seed first.\n")
                return
        print(f"✓ Services resolved: {len(services)} services")

        # ── Resolve inventory items we'll disperse ───────────────────────────
        inv_items = {
            i.sku: i
            for i in (await session.scalars(
                select(InventoryItem).where(InventoryItem.branch_id == BID)
            )).all()
        }
        for sku in ("VIT-C-SER", "COM-RESIN", "GLV-NITR", "SYR-5ML"):
            if sku not in inv_items:
                print(f"⛔ Required SKU missing: {sku}")
                print("   Run the base seed first.\n")
                return
        print(f"✓ Inventory resolved: {len(inv_items)} items")

        # ── Resolve PRP package for the returning-patient story ──────────────
        prp_pkg = await session.scalar(
            select(Package).where(
                Package.branch_id == BID,
                Package.name.like("PRP Hair Growth%"),
            )
        )
        if not prp_pkg:
            print("⛔ PRP Hair Growth package missing.")
            return
        print(f"✓ Package resolved: {prp_pkg.name}\n")

        # ── --force cleanup ──────────────────────────────────────────────────
        if force:
            print("→ --force detected — wiping existing flow-demo rows…")
            # Delete in FK-safe order. We identify our rows via the FLOW_TAG
            # marker we leave in notes/description fields.
            await session.execute(text("""
                DELETE FROM domain_events
                 WHERE payload @> :marker
            """), {"marker": '{"_seed":"complete_flow"}'})

            await session.execute(text("""
                DELETE FROM appointment_followups
                 WHERE appointment_id IN (
                    SELECT id FROM appointments
                     WHERE notes LIKE :tag
                 )
            """), {"tag": f"%{FLOW_TAG}%"})

            # Find all patients flagged by this seed (HAC >= HAC00100)
            flow_pat_ids = (await session.scalars(text("""
                SELECT id FROM patients WHERE hac_code >= 'HAC00100'
            """))).all()

            if flow_pat_ids:
                ids_csv = ",".join(f"'{p}'" for p in flow_pat_ids)
                # Cascade-friendly delete across all dependent tables.
                # Order: leaf-first — payments → invoice_items → invoices,
                # then clinical_photos → clinical_notes → consents →
                # appointments → patients. patient_packages CASCADE wipes
                # sessions automatically.
                await session.execute(text(f"""
                    DELETE FROM payments
                     WHERE invoice_id IN (
                        SELECT id FROM invoices WHERE patient_id IN ({ids_csv})
                     )
                """))
                await session.execute(text(f"""
                    DELETE FROM payment_intents WHERE patient_id IN ({ids_csv})
                """))
                await session.execute(text(f"""
                    DELETE FROM invoices WHERE patient_id IN ({ids_csv})
                """))
                await session.execute(text(f"""
                    DELETE FROM stock_dispersals
                     WHERE appointment_id IN (
                        SELECT id FROM appointments WHERE patient_id IN ({ids_csv})
                     )
                """))
                await session.execute(text(f"""
                    DELETE FROM stock_movements
                     WHERE reference_id IN (
                        SELECT id FROM appointments WHERE patient_id IN ({ids_csv})
                     )
                """))
                await session.execute(text(f"""
                    DELETE FROM clinical_photos WHERE patient_id IN ({ids_csv})
                """))
                await session.execute(text(f"""
                    DELETE FROM dental_sittings WHERE patient_id IN ({ids_csv})
                """))
                await session.execute(text(f"""
                    DELETE FROM treatment_plans WHERE patient_id IN ({ids_csv})
                """))
                await session.execute(text(f"""
                    DELETE FROM clinical_notes WHERE patient_id IN ({ids_csv})
                """))
                # patient_consents rows are protected by an immutability
                # trigger (migration 046) that RAISEs on DELETE. For the
                # demo-data wipe we disable *only* that named trigger for the
                # duration of the delete, then re-enable it. We own the table
                # (migrations run as the same role), so ALTER TABLE is allowed.
                await session.execute(text(
                    "ALTER TABLE patient_consents "
                    "DISABLE TRIGGER trg_patient_consents_immutable"
                ))
                await session.execute(text(f"""
                    DELETE FROM patient_consents WHERE patient_id IN ({ids_csv})
                """))
                await session.execute(text(
                    "ALTER TABLE patient_consents "
                    "ENABLE TRIGGER trg_patient_consents_immutable"
                ))
                await session.execute(text(f"""
                    DELETE FROM appointment_followups WHERE patient_id IN ({ids_csv})
                """))
                await session.execute(text(f"""
                    DELETE FROM patient_package_sessions
                     WHERE patient_package_id IN (
                        SELECT id FROM patient_packages WHERE patient_id IN ({ids_csv})
                     )
                """))
                await session.execute(text(f"""
                    DELETE FROM patient_packages WHERE patient_id IN ({ids_csv})
                """))
                await session.execute(text(f"""
                    DELETE FROM appointments WHERE patient_id IN ({ids_csv})
                """))
                await session.execute(text(f"""
                    DELETE FROM customer_patients WHERE patient_id IN ({ids_csv})
                """))
                await session.execute(text(f"""
                    DELETE FROM patients WHERE id IN ({ids_csv})
                """))
                # Customers we created by phone — delete only the demo phones
                await session.execute(text("""
                    DELETE FROM customers WHERE phone IN
                      ('9988770001','9988770002','9988770003','9988770004')
                """))
            await session.commit()
            print(f"  ✓ Removed {len(flow_pat_ids)} flow patients and dependents\n")

            # ── CRM cleanup (Leads + Marketing) ──────────────────────────────
            # The patient-scoped CRM rows (campaign_enrollments / _sends /
            # _conversions, static-list members, preference audits) already
            # cascaded away with the patient deletes above. What survives is
            # the branch-scoped parent rows (campaigns, segments, lists) and
            # leads (converted_patient_id is SET NULL, not CASCADE), so we
            # remove those explicitly by their FLOW_TAG marker. Deleting a
            # campaign cascades to any enrollments/sends/engagement/conversions
            # that referenced non-flow patients; deleting a lead cascades to
            # its lead_activities.
            print("→ --force: wiping CRM demo rows (leads + marketing)…")
            await session.execute(text(
                "DELETE FROM marketing_campaigns WHERE description LIKE :tag"
            ), {"tag": f"%{FLOW_TAG}%"})
            await session.execute(text(
                "DELETE FROM marketing_static_lists WHERE description LIKE :tag"
            ), {"tag": f"%{FLOW_TAG}%"})
            await session.execute(text(
                "DELETE FROM marketing_segments WHERE description LIKE :tag"
            ), {"tag": f"%{FLOW_TAG}%"})
            await session.execute(text(
                "DELETE FROM marketing_preference_audit WHERE note LIKE :tag"
            ), {"tag": f"%{FLOW_TAG}%"})
            await session.execute(text(
                "DELETE FROM leads WHERE notes LIKE :tag"
            ), {"tag": f"%{FLOW_TAG}%"})
            await session.commit()
            print("  ✓ CRM demo rows removed\n")

        # Reset sequence counters AFTER any cleanup so a fresh run is clean.
        global _inv_seq, _pay_seq, _grn_seq, _hac_seq
        _inv_seq = _pay_seq = _grn_seq = _hac_seq = 100

        # ════════════════════════════════════════════════════════════════════
        # PATIENT 1 — Aarti Joshi: full first-visit happy path
        # ════════════════════════════════════════════════════════════════════
        print("→ Patient 1: Aarti Joshi — first-visit online booking…")

        # Step 1: Customer self-registers via the customer app (OTP flow).
        # The Customer row is the app-side identity; the Patient is the
        # branch-scoped clinical record. CustomerPatient links them.
        cust_aarti = Customer(
            id           = uuid.uuid4(),
            phone        = "9988770001",
            country_code = "+91",
            full_name    = "Aarti Joshi",
            email        = "aarti.joshi@example.com",
            dob          = datetime.date(1995, 4, 12),
            gender       = "FEMALE",
            is_active    = True,
            is_verified  = True,            # OTP verified
            medical_history = {
                "conditions": [],
                "medications": [],
                "surgical_history": [],
                "notes": "First-time aesthetic patient. Concerned about dullness.",
            },
            allergies   = ["nickel"],
            preferences = {
                "sms": True, "email": True,
                "whatsapp": True, "push": True,
                "language": "en",
            },
            address                 = "Flat 12, Sunshine Apartments, Aundh, Pune",
            emergency_contact_name  = "Rajesh Joshi (Husband)",
            emergency_contact_phone = "9988770099",
        )
        session.add(cust_aarti)

        pat_aarti = Patient(
            id         = uuid.uuid4(),
            branch_id  = BID,
            hac_code   = next_hac(),
            first_name = "Aarti",
            last_name  = "Joshi",
            dob        = datetime.date(1995, 4, 12),
            gender     = Gender.FEMALE.value,
            phone      = "9988770001",
            email      = "aarti.joshi@example.com",
            address    = "Flat 12, Sunshine Apartments, Aundh, Pune",
            medical_history = {
                "allergies": ["nickel"],
                "conditions": [],
                "medications": [],
                "surgical_history": [],
                "notes": (
                    f"{FLOW_TAG} First-time patient — concerned about dullness "
                    "and uneven tone. Booked HydraFacial online."
                ),
            },
            consent_signed_at = now() - datetime.timedelta(days=2),
            is_active  = True,
            created_by = FRONT.id,
        )
        session.add(pat_aarti)
        await session.flush()

        # Link the Customer → Patient. ``link_source='booking_flow'`` is the
        # value the booking endpoint uses when it creates the link as part
        # of the first booking.
        session.add(CustomerPatient(
            customer_id = cust_aarti.id,
            patient_id  = pat_aarti.id,
            link_source = "booking_flow",
        ))

        # Step 2: Browse + book online. HydraFacial requires a fixed deposit.
        # We need to flip the service to FIXED-deposit so the demo lights up
        # the Razorpay flow. We do this once and only if the base seed had
        # NONE configured.
        hydra = services["HydraFacial"]
        if hydra.deposit_type == DepositType.NONE:
            hydra.deposit_type  = DepositType.FIXED
            hydra.deposit_value = Decimal("500.00")
            await session.flush()

        # Appointment is created in BOOKED state pending deposit capture.
        appt_aarti = Appointment(
            id               = uuid.uuid4(),
            branch_id        = BID,
            patient_id       = pat_aarti.id,
            doctor_id        = DR_KAPOOR.id,
            appointment_date = today(),                       # today
            start_time       = t(11, 0),
            end_time         = t(12, 0),
            duration_minutes = 60,
            channel          = BookingChannel.WEB,
            status           = AppointmentStatus.IN_PROGRESS,  # current state
            treatment_type   = "HydraFacial",
            department       = "Skin & Aesthetics",
            deposit_amount   = Decimal("500.00"),
            deposit_paid     = True,
            deposit_paid_at  = now() - datetime.timedelta(hours=26),
            reminder_24h_sent = True,
            reminder_2h_sent  = True,
            prep_instructions = (
                "• Avoid retinol and exfoliating acids 48 hours before\n"
                "• Arrive with a clean face — no makeup\n"
                "• Stay hydrated; drink at least 2L water on the day"
            ),
            aftercare_notes = (
                "• Avoid direct sun for 48 hours; use SPF 50+\n"
                "• Skip harsh exfoliants for 5 days\n"
                "• Mild redness for 2–4 hours is normal"
            ),
            checked_in_at           = now() - datetime.timedelta(minutes=45),
            checked_in_by           = FRONT.id,
            consultation_started_at = now() - datetime.timedelta(minutes=20),
            consultation_started_by = DR_KAPOOR.id,
            notes  = f"{FLOW_TAG} First-visit HydraFacial booked via WEB channel.",
            queue_token = 14,
            queue_date  = today(),
        )
        session.add(appt_aarti)
        await session.flush()

        # Step 3: PaymentIntent for the deposit. Lifecycle: PENDING → CAPTURED.
        # We seed both so the customer wallet shows a captured intent.
        pi_aarti = PaymentIntent(
            id               = uuid.uuid4(),
            branch_id        = BID,
            purpose          = PaymentIntentPurpose.APPOINTMENT_DEPOSIT,
            appointment_id   = appt_aarti.id,
            customer_id      = cust_aarti.id,
            patient_id       = pat_aarti.id,
            amount           = Decimal("500.00"),
            amount_paise     = 50000,
            currency         = "INR",
            gateway          = PaymentGatewayProvider.RAZORPAY,
            gateway_order_id   = f"order_demo_{uuid.uuid4().hex[:14]}",
            gateway_payment_id = f"pay_demo_{uuid.uuid4().hex[:14]}",
            gateway_signature  = uuid.uuid4().hex + uuid.uuid4().hex[:32],
            receipt          = f"appt_{appt_aarti.id.hex[:12]}",
            status           = PaymentIntentStatus.CAPTURED,
            captured_at      = now() - datetime.timedelta(hours=26),
            gateway_metadata = {
                "method": "upi", "vpa": "aarti@upi", "bank": "HDFC",
            },
            idempotency_key  = f"deposit-{appt_aarti.id}",
        )
        session.add(pi_aarti)

        # Step 4: Consents — GENERAL_INTAKE (signed at registration) +
        # PHOTOGRAPHY (signed at appointment, gates before/after photos).
        # PatientConsent is immutable — once written, the trigger blocks UPDATE.
        signed_at_intake = now() - datetime.timedelta(hours=24)
        await _insert_consent(
            session,
            branch_id               = BID,
            patient_id              = pat_aarti.id,
            appointment_id          = None,
            kind                    = ConsentKind.GENERAL_INTAKE.value,
            treatment_label         = "General Clinic Intake & Privacy",
            body_html               = (
                "<h3>HASTA Clinic — General Intake</h3>"
                "<p>I confirm the medical information I have provided is "
                "accurate to the best of my knowledge. I consent to clinical "
                "examination, photography for medical records, and the "
                "treatment plan as discussed.</p>"
            ),
            signed_by_user_id       = FRONT.id,
            patient_name_at_signing = "Aarti Joshi",
            signature_image_url     = "/uploads/signatures/demo/aarti_intake.png",
            ip_address              = "103.21.124.55",
            user_agent              = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4)",
            signed_at               = signed_at_intake,
            created_at              = signed_at_intake,
        )
        signed_at_photo = now() - datetime.timedelta(minutes=42)
        await _insert_consent(
            session,
            branch_id               = BID,
            patient_id              = pat_aarti.id,
            appointment_id          = appt_aarti.id,
            kind                    = ConsentKind.PHOTOGRAPHY.value,
            treatment_label         = "Before/After Photography",
            body_html               = (
                "<h3>Photography Consent — HydraFacial</h3>"
                "<p>I consent to before/after photographs being taken for "
                "treatment record purposes only. These photos will not be "
                "used in marketing without my separate, written consent.</p>"
            ),
            signed_by_user_id       = DR_KAPOOR.id,
            patient_name_at_signing = "Aarti Joshi",
            signature_image_url     = "/uploads/signatures/demo/aarti_photo.png",
            ip_address              = "192.168.10.5",
            user_agent              = "ClinicTablet/2.1 (iPad; iPadOS 17.4)",
            signed_at               = signed_at_photo,
            created_at              = signed_at_photo,
        )

        # Step 5: SOAP clinical note — written DURING the consultation.
        note_aarti = ClinicalNote(
            id             = uuid.uuid4(),
            appointment_id = appt_aarti.id,
            patient_id     = pat_aarti.id,
            doctor_id      = DR_KAPOOR.id,
            subjective     = (
                "27/F, first cosmetic visit. Reports skin feeling dull and "
                "uneven for 6+ months. No actives at home. No prior "
                "facial procedures. Allergic to nickel only."
            ),
            objective      = (
                "Fitzpatrick III. Mild blackheads on T-zone. Surface "
                "dehydration on cheeks. No active acne, no broken capillaries. "
                "VAS pain pre-procedure: 0/10."
            ),
            assessment     = (
                "Surface dullness, mild congestion, dehydrated stratum "
                "corneum. Suitable candidate for HydraFacial Standard."
            ),
            plan           = (
                "1) HydraFacial Standard today (cleanse → exfoliate → "
                "extract → hydrate). 2) Vit-C serum at home AM + SPF 50. "
                "3) Recommend Anti-Aging Facial package (4 sessions) for "
                "longer-term outcome. 4) Review at 4 weeks."
            ),
            prescription   = (
                "• Vitamin C Brightening Serum 30ml — 1 dispensed today\n"
                "• SPF 50 — daily, mandatory\n"
                "Follow-up in 30 days."
            ),
            follow_up_days = 30,
            follow_up_date = d(30),
            body_map_annotations = [
                {"region": "forehead", "note": "Mild surface dullness"},
                {"region": "cheeks_l", "note": "Dehydration"},
                {"region": "cheeks_r", "note": "Dehydration"},
            ],
        )
        session.add(note_aarti)
        await session.flush()

        # Step 6: Treatment plan — single session for this visit, plus a
        # recommendation row that the staff can convert to a package later.
        plan_aarti = TreatmentPlan(
            id                  = uuid.uuid4(),
            patient_id          = pat_aarti.id,
            doctor_id           = DR_KAPOOR.id,
            branch_id           = BID,
            encounter_id        = appt_aarti.id,
            title               = "HydraFacial — Refresh & Brighten",
            description         = (
                f"{FLOW_TAG} Single-session HydraFacial today. Recommend "
                "Anti-Aging Facial package for sustained results."
            ),
            department          = "Skin & Aesthetics",
            status              = TreatmentPlanStatus.ACTIVE,
            total_sessions      = 1,
            completed_sessions  = 1,
        )
        session.add(plan_aarti)
        await session.flush()
        session.add(TreatmentPlanItem(
            plan_id        = plan_aarti.id,
            service_name   = "HydraFacial",
            service_code   = "HF-STD",
            quantity       = 1,
            unit_price     = hydra.price,
            discount_pct   = Decimal("0"),
            status         = "COMPLETED",
            session_number = 1,
            notes          = "Standard 60-minute HydraFacial, Vit-C boost.",
        ))

        # Step 7: Before/After photos. The watermark task hasn't run in seed,
        # so we leave one PENDING and one COMPLETED to show both states in UI.
        await _insert_clinical_photo(
            session,
            branch_id         = BID,
            encounter_id      = appt_aarti.id,
            patient_id        = pat_aarti.id,
            clinical_note_id  = note_aarti.id,
            photo_type        = PhotoType.BEFORE.value,
            storage_key       = f"clinical/{BID}/{appt_aarti.id}/before_face.jpg",
            storage_backend   = StorageBackendName.LOCAL.value,
            content_type      = "image/jpeg",
            size_bytes        = 482_117,
            original_filename = "aarti_before_face.jpg",
            sha256            = "a" * 64,
            watermark_status  = WatermarkStatus.COMPLETED.value,
            watermark_key     = f"clinical/{BID}/{appt_aarti.id}/before_face_wm.jpg",
            uploaded_by_id    = DR_KAPOOR.id,
            uploaded_at       = now() - datetime.timedelta(minutes=30),
        )
        await _insert_clinical_photo(
            session,
            branch_id         = BID,
            encounter_id      = appt_aarti.id,
            patient_id        = pat_aarti.id,
            clinical_note_id  = note_aarti.id,
            photo_type        = PhotoType.AFTER.value,
            storage_key       = f"clinical/{BID}/{appt_aarti.id}/after_face.jpg",
            storage_backend   = StorageBackendName.LOCAL.value,
            content_type      = "image/jpeg",
            size_bytes        = 467_932,
            original_filename = "aarti_after_face.jpg",
            sha256            = "b" * 64,
            watermark_status  = WatermarkStatus.PENDING.value,  # task pending
            uploaded_by_id    = DR_KAPOOR.id,
            uploaded_at       = now() - datetime.timedelta(minutes=2),
        )

        # Step 8: Consumable dispersal — Vit-C serum sold to the patient as
        # part of the visit. Batch-traced via grn_item_id (FEFO).
        # Pick the earliest-expiring batch with qty available.
        grn_item_vit = await session.scalar(text("""
            SELECT id FROM grn_items
             WHERE inventory_item_id = :iid
               AND qty_available > 0
             ORDER BY expiry_date ASC NULLS LAST, id ASC
             LIMIT 1
        """), {"iid": str(inv_items["VIT-C-SER"].id)})

        disp_aarti = StockDispersal(
            id              = uuid.uuid4(),
            branch_id       = BID,
            appointment_id  = appt_aarti.id,
            dispersed_by_id = DR_KAPOOR.id,
            dispersal_date  = today(),
            notes           = f"{FLOW_TAG} Vit-C serum dispensed during HydraFacial.",
        )
        session.add(disp_aarti)
        await session.flush()
        session.add(StockDispersalItem(
            dispersal_id      = disp_aarti.id,
            inventory_item_id = inv_items["VIT-C-SER"].id,
            quantity          = Decimal("1"),
            unit_cost         = inv_items["VIT-C-SER"].unit_cost,
            grn_item_id       = grn_item_vit,
        ))
        # Decrement on-hand and the GRN batch's qty_available.
        inv_items["VIT-C-SER"].current_stock -= Decimal("1")
        if grn_item_vit:
            await session.execute(text("""
                UPDATE grn_items
                   SET qty_available = qty_available - 1
                 WHERE id = :gid
            """), {"gid": grn_item_vit})
        # Append to the immutable stock ledger.
        session.add(StockMovement(
            id                = uuid.uuid4(),
            branch_id         = BID,
            inventory_item_id = inv_items["VIT-C-SER"].id,
            movement_type     = MovementType.DISPERSAL,
            quantity_delta    = Decimal("-1"),
            stock_after       = inv_items["VIT-C-SER"].current_stock,
            reference_id      = disp_aarti.id,
            reference_type    = "StockDispersal",
            notes             = "HydraFacial — Aarti Joshi",
        ))

        # Step 9: Invoice. Service line + product line. Deposit credited.
        # GST: HydraFacial ₹3500 @18% + Vit-C ₹380 @18% (sold at unit_cost
        # + small markup for demo realism).
        svc_line = gst_split(hydra.price, Decimal("1"))
        prod_unit = (inv_items["VIT-C-SER"].unit_cost * Decimal("1.5")).quantize(Decimal("0.01"))
        prod_line = gst_split(prod_unit, Decimal("1"))

        subtotal      = svc_line[0] + prod_line[0]
        discount_amt  = Decimal("0")
        taxable_total = svc_line[2] + prod_line[2]
        cgst_total    = svc_line[3] + prod_line[3]
        sgst_total    = svc_line[4] + prod_line[4]
        invoice_total = svc_line[5] + prod_line[5]

        # Deposit was ₹500; balance = invoice_total - 500.
        deposit_credit = Decimal("500.00")
        balance_due    = (invoice_total - deposit_credit).quantize(Decimal("0.01"))

        inv_aarti = Invoice(
            id              = uuid.uuid4(),
            branch_id       = BID,
            patient_id      = pat_aarti.id,
            appointment_id  = appt_aarti.id,
            encounter_id    = appt_aarti.id,
            doctor_id       = DR_KAPOOR.id,
            invoice_number  = next_inv(),
            invoice_date    = str(today()),
            due_date        = str(today()),
            subtotal        = subtotal,
            discount_amount = discount_amt,
            taxable_amount  = taxable_total,
            cgst_amount     = cgst_total,
            sgst_amount     = sgst_total,
            igst_amount     = Decimal("0"),
            total_tax       = cgst_total + sgst_total,
            total_amount    = invoice_total,
            amount_paid     = invoice_total,           # paid in full now
            balance_due     = Decimal("0"),
            status          = InvoiceStatus.PAID,
            zoho_sync_status = ZohoSyncStatus.PENDING,
            finalized_at    = now() - datetime.timedelta(minutes=8),
            notes           = f"{FLOW_TAG} HydraFacial first-visit invoice.",
        )
        session.add(inv_aarti)
        await session.flush()
        session.add(InvoiceItem(
            invoice_id   = inv_aarti.id,
            appointment_id = appt_aarti.id,
            item_type    = InvoiceItemType.SERVICE,
            description  = "HydraFacial — Standard 60 min",
            hsn_sac      = "999722",
            quantity     = Decimal("1"),
            unit_price   = hydra.price,
            discount_pct = Decimal("0"),
            taxable_amt  = svc_line[2],
            gst_rate     = Decimal("18"),
            cgst_rate    = Decimal("9"),
            sgst_rate    = Decimal("9"),
            cgst_amount  = svc_line[3],
            sgst_amount  = svc_line[4],
            total_amount = svc_line[5],
        ))
        session.add(InvoiceItem(
            invoice_id   = inv_aarti.id,
            appointment_id = appt_aarti.id,
            item_type    = InvoiceItemType.PRODUCT,
            description  = "Vitamin C Brightening Serum 30ml",
            hsn_sac      = "33049990",
            quantity     = Decimal("1"),
            unit_price   = prod_unit,
            discount_pct = Decimal("0"),
            taxable_amt  = prod_line[2],
            gst_rate     = Decimal("18"),
            cgst_rate    = Decimal("9"),
            sgst_rate    = Decimal("9"),
            cgst_amount  = prod_line[3],
            sgst_amount  = prod_line[4],
            total_amount = prod_line[5],
        ))
        # Deposit payment (already captured) — recorded as a Payment row
        # so the cashier UI shows it as a settled receipt.
        session.add(Payment(
            id                    = uuid.uuid4(),
            invoice_id            = inv_aarti.id,
            branch_id             = BID,
            posted_by_user_id     = CASHIER.id,
            payment_mode          = PaymentMode.UPI,
            status                = PaymentStatus.SUCCESS,
            amount                = deposit_credit,
            total_amount          = deposit_credit,
            payment_date          = str(today()),
            business_date         = today(),
            receipt_number        = next_pay(),
            reference_number      = pi_aarti.gateway_payment_id,
            gateway_txn_id        = pi_aarti.gateway_payment_id,
            notes                 = "Deposit applied at finalisation",
            is_split_payment      = False,
            reconciliation_status = ReconciliationStatus.OPEN,
        ))
        # Balance payment — UPI again at the front desk.
        session.add(Payment(
            id                    = uuid.uuid4(),
            invoice_id            = inv_aarti.id,
            branch_id             = BID,
            posted_by_user_id     = CASHIER.id,
            payment_mode          = PaymentMode.UPI,
            status                = PaymentStatus.SUCCESS,
            amount                = balance_due,
            total_amount          = balance_due,
            payment_date          = str(today()),
            business_date         = today(),
            receipt_number        = next_pay(),
            reference_number      = f"UPI{random.randint(1_000_000, 9_999_999)}",
            notes                 = "Balance after deposit",
            is_split_payment      = False,
            reconciliation_status = ReconciliationStatus.OPEN,
        ))

        # Step 10: Schedule the four AppointmentFollowup rows. The Celery
        # sweep (P5-04) picks these up by due_at and dispatches WhatsApp.
        completed_at = now()
        for kind in (
            FollowupKind.AFTERCARE_NOW,
            FollowupKind.REVIEW_PROMPT,
            FollowupKind.FOLLOWUP_DAY_7,
            FollowupKind.FOLLOWUP_DAY_30,
        ):
            session.add(AppointmentFollowup(
                id             = uuid.uuid4(),
                appointment_id = appt_aarti.id,
                patient_id     = pat_aarti.id,
                branch_id      = BID,
                kind           = kind,
                due_at         = completed_at + datetime.timedelta(
                    hours=LEAD_TIME_HOURS[kind]),
                status         = (
                    FollowupStatus.SENT
                    if kind == FollowupKind.AFTERCARE_NOW
                    else FollowupStatus.PENDING
                ),
                sent_at        = (
                    completed_at + datetime.timedelta(minutes=2)
                    if kind == FollowupKind.AFTERCARE_NOW
                    else None
                ),
                delivery_channel = (
                    "whatsapp" if kind == FollowupKind.AFTERCARE_NOW else None
                ),
            ))

        # Step 11: Domain events — replay-safe log of everything that
        # happened. Mirrors what the live publisher would have written.
        for ev_name, payload, ts_offset in (
            (EventName.APPOINTMENT_BOOKED,    {
                "scheduled_at_iso": ts(today(), 11).isoformat(),
                "channel": "WEB",
            }, datetime.timedelta(hours=-26)),
            (EventName.APPOINTMENT_CONFIRMED, {"deposit_paid": True},
                datetime.timedelta(hours=-26)),
            (EventName.APPOINTMENT_CHECKED_IN, {
                "checked_in_at_iso": (now() - datetime.timedelta(minutes=45)).isoformat(),
                "queue_token": 14,
            }, datetime.timedelta(minutes=-45)),
            (EventName.APPOINTMENT_STARTED,   {
                "started_at_iso": (now() - datetime.timedelta(minutes=20)).isoformat(),
                "doctor_id": str(DR_KAPOOR.id),
            }, datetime.timedelta(minutes=-20)),
            (EventName.APPOINTMENT_COMPLETED, {
                "completed_at_iso": now().isoformat(),
                "treatment_type": "HydraFacial",
            }, datetime.timedelta(0)),
            (EventName.INVOICE_FINALIZED,     {
                "invoice_id": str(inv_aarti.id),
                "total": str(invoice_total),
                "finalized_at_iso": (now() - datetime.timedelta(minutes=8)).isoformat(),
            }, datetime.timedelta(minutes=-8)),
            (EventName.PAYMENT_CAPTURED,      {
                "amount": str(balance_due), "mode": "UPI",
                "captured_at_iso": now().isoformat(),
            }, datetime.timedelta(minutes=-2)),
        ):
            base_payload = {
                "appointment_id": str(appt_aarti.id),
                "patient_id":     str(pat_aarti.id),
                "branch_id":      str(BID),
                "doctor_id":      str(DR_KAPOOR.id),
                "_seed":          "complete_flow",
            }
            # INVOICE_FINALIZED / PAYMENT_CAPTURED have invoice-specific keys
            if ev_name == EventName.INVOICE_FINALIZED:
                base_payload.pop("appointment_id", None)
                base_payload.pop("doctor_id",      None)
            if ev_name == EventName.PAYMENT_CAPTURED:
                base_payload.pop("appointment_id", None)
                base_payload.pop("doctor_id",      None)
                base_payload["invoice_id"] = str(inv_aarti.id)
                base_payload["payment_id"] = str(uuid.uuid4())
            base_payload.update(payload)

            session.add(DomainEvent(
                id           = uuid.uuid4(),
                event_id     = uuid.uuid4(),
                event_name   = ev_name.value,
                branch_id    = BID,
                entity_type  = "appointment",
                entity_id    = appt_aarti.id,
                payload      = base_payload,
                published_at = now() + ts_offset,
                consumed_at  = now() + ts_offset + datetime.timedelta(seconds=1),
                consumer_count = 1,
            ))

        await session.flush()
        print("  ✓ Aarti Joshi — registration → booking → consult → invoice → 4 follow-ups")

        # ════════════════════════════════════════════════════════════════════
        # PATIENT 2 — Rohan Iyer: returning patient, package redemption
        # ════════════════════════════════════════════════════════════════════
        print("→ Patient 2: Rohan Iyer — package session redemption (PRP)…")

        cust_rohan = Customer(
            id           = uuid.uuid4(),
            phone        = "9988770002",
            country_code = "+91",
            full_name    = "Rohan Iyer",
            email        = "rohan.iyer@example.com",
            dob          = datetime.date(1988, 11, 23),
            gender       = "MALE",
            is_active    = True,
            is_verified  = True,
            medical_history = {
                "conditions": ["androgenetic alopecia"],
                "medications": ["minoxidil 5% topical"],
                "surgical_history": [], "notes": "",
            },
            allergies               = [],
            address                 = "B-704, Lodha Belmondo, Mahalunge, Pune",
            emergency_contact_name  = "Priya Iyer (Wife)",
            emergency_contact_phone = "9988770098",
        )
        session.add(cust_rohan)

        pat_rohan = Patient(
            id         = uuid.uuid4(),
            branch_id  = BID,
            hac_code   = next_hac(),
            first_name = "Rohan",
            last_name  = "Iyer",
            dob        = datetime.date(1988, 11, 23),
            gender     = Gender.MALE.value,
            phone      = "9988770002",
            email      = "rohan.iyer@example.com",
            address    = "B-704, Lodha Belmondo, Mahalunge, Pune",
            medical_history = {
                "allergies": [],
                "conditions": ["androgenetic alopecia"],
                "medications": ["minoxidil 5% topical"],
                "surgical_history": [],
                "notes": (
                    f"{FLOW_TAG} 4th PRP session of 6-session package. "
                    "Stable response, mild improvement."
                ),
            },
            consent_signed_at = now() - datetime.timedelta(days=120),
            is_active  = True,
            created_by = FRONT.id,
        )
        session.add(pat_rohan)
        await session.flush()
        session.add(CustomerPatient(
            customer_id = cust_rohan.id,
            patient_id  = pat_rohan.id,
            link_source = "phone_backfill",
        ))

        # PRP package — bought 90 days ago, 3 sessions used, redeeming the 4th today.
        rohan_pkg = PatientPackage(
            id                  = uuid.uuid4(),
            patient_id          = pat_rohan.id,
            package_id          = prp_pkg.id,
            branch_id           = BID,
            purchase_date       = d(-90),
            expiry_date         = d(-90) + datetime.timedelta(days=prp_pkg.validity_days),
            sessions_total      = prp_pkg.total_sessions,
            sessions_used       = 4,             # after today's redemption
            sessions_remaining  = prp_pkg.total_sessions - 4,
            status              = PackageStatus.ACTIVE,
            notes               = f"{FLOW_TAG} Booked monthly via WhatsApp.",
        )
        session.add(rohan_pkg)
        await session.flush()
        # Past 3 sessions
        for s in range(1, 4):
            session.add(PatientPackageSession(
                id                 = uuid.uuid4(),
                patient_package_id = rohan_pkg.id,
                branch_id          = BID,
                session_number     = s,
                consumed_at        = d(-90 + s * 28),
                service_name       = "PRP Hair Treatment",
                notes              = f"Session {s} — uneventful.",
            ))

        # Today's appointment — already COMPLETED; no invoice (package covers it).
        appt_rohan = Appointment(
            id               = uuid.uuid4(),
            branch_id        = BID,
            patient_id       = pat_rohan.id,
            doctor_id        = DR_MEHTA.id,
            appointment_date = today(),
            start_time       = t(15, 0),
            end_time         = t(16, 0),
            duration_minutes = 60,
            channel          = BookingChannel.WHATSAPP,
            status           = AppointmentStatus.COMPLETED,
            treatment_type   = "PRP Hair Treatment — Session 4 of 6",
            department       = "Hair Treatments",
            deposit_amount   = Decimal("0"),    # package covers
            deposit_paid     = False,
            reminder_24h_sent = True,
            reminder_2h_sent  = True,
            checked_in_at           = ts(today(), 14, 50),
            checked_in_by           = FRONT.id,
            consultation_started_at = ts(today(), 15, 5),
            consultation_started_by = DR_MEHTA.id,
            notes  = f"{FLOW_TAG} Package redemption — no charge.",
        )
        session.add(appt_rohan)
        await session.flush()

        # Today's package session row — links to today's appointment.
        session.add(PatientPackageSession(
            id                 = uuid.uuid4(),
            patient_package_id = rohan_pkg.id,
            branch_id          = BID,
            session_number     = 4,
            consumed_at        = today(),
            consultation_id    = appt_rohan.id,
            service_name       = "PRP Hair Treatment",
            notes              = "Centrifuge cycle 8min. 12cc plasma. No bruising.",
        ))

        # Clinical note for the session.
        session.add(ClinicalNote(
            id             = uuid.uuid4(),
            appointment_id = appt_rohan.id,
            patient_id     = pat_rohan.id,
            doctor_id      = DR_MEHTA.id,
            subjective     = (
                "Reports modest reduction in hair shedding since last session. "
                "Adherent to minoxidil. No scalp irritation."
            ),
            objective      = (
                "Hamilton-Norwood Scale II, stable. Density slightly improved "
                "in mid-frontal zone. Scalp clean, no folliculitis."
            ),
            assessment     = "Androgenetic alopecia — responsive to PRP + topical.",
            plan           = (
                "PRP session 4 of 6 administered today. 12cc autologous PRP, "
                "frontal + vertex. Continue minoxidil 5% nightly. Next session "
                "in 4 weeks."
            ),
            prescription   = "Minoxidil 5% — continue. Biotin 5mg OD.",
            follow_up_days = 28,
            follow_up_date = d(28),
        ))

        # Domain events — package redemption signals.
        ev_payload_base = {
            "patient_package_id": str(rohan_pkg.id),
            "package_id":         str(prp_pkg.id),
            "patient_id":         str(pat_rohan.id),
            "branch_id":          str(BID),
            "_seed":              "complete_flow",
        }
        session.add(DomainEvent(
            id           = uuid.uuid4(),
            event_id     = uuid.uuid4(),
            event_name   = EventName.PACKAGE_SESSION_REDEEMED.value,
            branch_id    = BID,
            entity_type  = "patient_package",
            entity_id    = rohan_pkg.id,
            payload      = {**ev_payload_base, "sessions_used": 4, "sessions_total": 6},
            published_at = now(),
            consumed_at  = now() + datetime.timedelta(seconds=1),
            consumer_count = 1,
        ))
        # 4 of 6 = 66% — under 80%, so no PACKAGE_80_USED yet.

        await session.flush()
        print("  ✓ Rohan Iyer — PRP session 4 redeemed (2 remaining)")

        # ════════════════════════════════════════════════════════════════════
        # PATIENT 3 — Vikram Nair: dental course in progress
        # ════════════════════════════════════════════════════════════════════
        print("→ Patient 3: Vikram Nair — multi-sitting dental course (RCT)…")

        cust_vikram = Customer(
            id           = uuid.uuid4(),
            phone        = "9988770003",
            country_code = "+91",
            full_name    = "Vikram Nair",
            email        = "vikram.nair@example.com",
            dob          = datetime.date(1976, 6, 4),
            gender       = "MALE",
            is_active    = True,
            is_verified  = True,
            medical_history = {
                "conditions": ["hypertension"],
                "medications": ["amlodipine 5mg OD"],
                "surgical_history": [], "notes": "",
            },
            allergies               = ["sulpha drugs"],
            address                 = "Plot 28, Survey Park, Hadapsar, Pune",
            emergency_contact_name  = "Lakshmi Nair (Wife)",
            emergency_contact_phone = "9988770097",
        )
        session.add(cust_vikram)

        pat_vikram = Patient(
            id         = uuid.uuid4(),
            branch_id  = BID,
            hac_code   = next_hac(),
            first_name = "Vikram",
            last_name  = "Nair",
            dob        = datetime.date(1976, 6, 4),
            gender     = Gender.MALE.value,
            phone      = "9988770003",
            email      = "vikram.nair@example.com",
            address    = "Plot 28, Survey Park, Hadapsar, Pune",
            medical_history = {
                "allergies": ["sulpha drugs"],
                "conditions": ["hypertension"],
                "medications": ["amlodipine 5mg OD"],
                "surgical_history": [],
                "notes": f"{FLOW_TAG} RCT #36 — 3 sittings. BP stable.",
            },
            consent_signed_at = now() - datetime.timedelta(days=10),
            is_active  = True,
            created_by = FRONT.id,
        )
        session.add(pat_vikram)
        await session.flush()
        session.add(CustomerPatient(
            customer_id = cust_vikram.id,
            patient_id  = pat_vikram.id,
            link_source = "booking_flow",
        ))

        rct_svc = services["Root Canal Treatment"]

        # Treatment plan — 3 sittings. Sitting 1 = COMPLETED, 2 = today,
        # 3 = scheduled next week.
        plan_vikram = TreatmentPlan(
            id                  = uuid.uuid4(),
            patient_id          = pat_vikram.id,
            doctor_id           = DR_MEHTA.id,
            branch_id           = BID,
            title               = "RCT #36 — 3-sitting endodontic course",
            description         = (
                f"{FLOW_TAG} Root canal treatment of tooth #36 over 3 visits "
                "with composite restoration in final sitting."
            ),
            department          = "Dental Care",
            status              = TreatmentPlanStatus.ACTIVE,
            total_sessions      = 3,
            completed_sessions  = 1,    # only sitting 1 done so far
        )
        session.add(plan_vikram)
        await session.flush()
        for n, name, qty, status in (
            (1, "Access opening + pulp extirpation", 1, "COMPLETED"),
            (2, "Cleaning, shaping, intracanal medicament", 1, "IN_PROGRESS"),
            (3, "Obturation + composite restoration",   1, "PENDING"),
        ):
            session.add(TreatmentPlanItem(
                plan_id        = plan_vikram.id,
                service_name   = name,
                service_code   = f"RCT-S{n}",
                quantity       = qty,
                unit_price     = (rct_svc.price / 3).quantize(Decimal("0.01")),
                discount_pct   = Decimal("0"),
                status         = status,
                session_number = n,
                notes          = "",
            ))

        # DENTAL consent (one-time) + PHOTOGRAPHY consent for X-ray records.
        sig1 = now() - datetime.timedelta(days=10)
        await _insert_consent(
            session,
            branch_id               = BID,
            patient_id              = pat_vikram.id,
            appointment_id          = None,
            kind                    = ConsentKind.DENTAL.value,
            treatment_label         = "Root Canal Treatment — Tooth #36",
            body_html               = (
                "<h3>Endodontic Treatment Consent</h3>"
                "<p>I understand the procedure involves removal of pulp "
                "tissue, cleaning of root canals, and final restoration. "
                "Risks include post-op pain, instrument fracture, and rare "
                "need for extraction or apical surgery.</p>"
            ),
            signed_by_user_id       = DR_MEHTA.id,
            patient_name_at_signing = "Vikram Nair",
            signature_image_url     = "/uploads/signatures/demo/vikram_dental.png",
            ip_address              = "192.168.10.5",
            user_agent              = "ClinicTablet/2.1 (iPad)",
            signed_at               = sig1,
            created_at              = sig1,
        )
        sig2 = now() - datetime.timedelta(days=10)
        await _insert_consent(
            session,
            branch_id               = BID,
            patient_id              = pat_vikram.id,
            appointment_id          = None,
            kind                    = ConsentKind.PHOTOGRAPHY.value,
            treatment_label         = "Intra-oral X-ray + clinical record photos",
            body_html               = (
                "<h3>Photography Consent — Dental Records</h3>"
                "<p>I consent to intra-oral X-rays and clinical photographs "
                "for treatment planning and records.</p>"
            ),
            signed_by_user_id       = DR_MEHTA.id,
            patient_name_at_signing = "Vikram Nair",
            signature_image_url     = "/uploads/signatures/demo/vikram_photo.png",
            ip_address              = "192.168.10.5",
            user_agent              = "ClinicTablet/2.1 (iPad)",
            signed_at               = sig2,
            created_at              = sig2,
        )

        # ── Sitting 1 — COMPLETED 7 days ago ─────────────────────────────────
        appt_v1 = Appointment(
            id               = uuid.uuid4(),
            branch_id        = BID,
            patient_id       = pat_vikram.id,
            doctor_id        = DR_MEHTA.id,
            appointment_date = d(-7),
            start_time       = t(10, 0),
            end_time         = t(11, 30),
            duration_minutes = 90,
            channel          = BookingChannel.WALK_IN,
            status           = AppointmentStatus.COMPLETED,
            treatment_type   = "RCT #36 — Sitting 1",
            department       = "Dental Care",
            checked_in_at    = ts(d(-7), 9, 50),
            checked_in_by    = FRONT.id,
            consultation_started_at = ts(d(-7), 10, 5),
            consultation_started_by = DR_MEHTA.id,
            notes            = f"{FLOW_TAG} RCT sitting 1 — access opened, pulp removed.",
        )
        session.add(appt_v1)
        await session.flush()
        sit_v1 = DentalSitting(
            id                = uuid.uuid4(),
            patient_id        = pat_vikram.id,
            appointment_id    = appt_v1.id,
            treatment_plan_id = plan_vikram.id,
            doctor_id         = DR_MEHTA.id,
            branch_id         = BID,
            sitting_number    = 1,
            sitting_date      = d(-7),
            duration_mins     = 90,
            status            = "COMPLETED",
            chief_complaint   = "Severe pain on biting + cold sensitivity #36",
            tooth_numbers     = ["36"],
            procedure         = "Access opening + pulp extirpation",
            material_used     = "Calcium hydroxide intracanal dressing",
            clinical_notes    = (
                "LA 2% lignocaine 1.8ml ID block + buccal infiltration. "
                "Pulp extirpated, working length determined (#36 mesial 21mm, "
                "distal 19.5mm). CaOH dressing placed. Cavit-G temporary."
            ),
            next_sitting_notes = "Cleaning + shaping in sitting 2.",
            x_ray_urls        = ["/uploads/xrays/demo/vikram_36_iopa1.png"],
        )
        session.add(sit_v1)
        await session.flush()
        for tooth, surface, proc, code, amt in (
            ("36", "occlusal", "Access cavity preparation",  "ACS-OCC", Decimal("800")),
            ("36", "—",        "Pulp extirpation",            "PUL-EXT", Decimal("1200")),
            ("36", "—",        "CaOH intracanal dressing",    "CAOH",    Decimal("400")),
        ):
            session.add(DentalSittingItem(
                sitting_id     = sit_v1.id,
                tooth_number   = tooth,
                quadrant       = "Q3",
                surface        = surface,
                procedure_name = proc,
                procedure_code = code,
                status         = "COMPLETED",
                amount         = amt,
            ))

        # ── Sitting 2 — TODAY, IN_PROGRESS ───────────────────────────────────
        appt_v2 = Appointment(
            id               = uuid.uuid4(),
            branch_id        = BID,
            patient_id       = pat_vikram.id,
            doctor_id        = DR_MEHTA.id,
            appointment_date = today(),
            start_time       = t(10, 0),
            end_time         = t(11, 30),
            duration_minutes = 90,
            channel          = BookingChannel.PHONE,
            status           = AppointmentStatus.IN_PROGRESS,
            treatment_type   = "RCT #36 — Sitting 2",
            department       = "Dental Care",
            checked_in_at    = now() - datetime.timedelta(minutes=70),
            checked_in_by    = FRONT.id,
            consultation_started_at = now() - datetime.timedelta(minutes=55),
            consultation_started_by = DR_MEHTA.id,
            queue_token      = 7,
            queue_date       = today(),
            notes            = f"{FLOW_TAG} RCT sitting 2 — cleaning & shaping.",
        )
        session.add(appt_v2)
        await session.flush()
        sit_v2 = DentalSitting(
            id                = uuid.uuid4(),
            patient_id        = pat_vikram.id,
            appointment_id    = appt_v2.id,
            treatment_plan_id = plan_vikram.id,
            doctor_id         = DR_MEHTA.id,
            branch_id         = BID,
            sitting_number    = 2,
            sitting_date      = today(),
            duration_mins     = 90,
            status            = "IN_PROGRESS",
            chief_complaint   = "Asymptomatic; here for sitting 2.",
            tooth_numbers     = ["36"],
            procedure         = "Cleaning, shaping, intracanal medicament refresh",
            material_used     = "ProTaper Gold + NaOCl 3% irrigation",
            clinical_notes    = (
                "Cavit removed. Canals cleaned with hand & rotary files (ProTaper "
                "Gold up to F2). NaOCl + EDTA irrigation. Fresh CaOH dressing."
            ),
            next_sitting_notes = "Obturation in sitting 3 + composite restoration.",
        )
        session.add(sit_v2)
        await session.flush()

        # Batch-traced consumable: composite resin kit. FEFO selection.
        grn_item_resin = await session.scalar(text("""
            SELECT id FROM grn_items
             WHERE inventory_item_id = :iid AND qty_available > 0
             ORDER BY expiry_date ASC NULLS LAST, id ASC
             LIMIT 1
        """), {"iid": str(inv_items["COM-RESIN"].id)})
        # Also disperse gloves and a syringe.
        grn_item_gloves = await session.scalar(text("""
            SELECT id FROM grn_items
             WHERE inventory_item_id = :iid AND qty_available > 0
             ORDER BY expiry_date ASC NULLS LAST, id ASC
             LIMIT 1
        """), {"iid": str(inv_items["GLV-NITR"].id)})
        grn_item_syr = await session.scalar(text("""
            SELECT id FROM grn_items
             WHERE inventory_item_id = :iid AND qty_available > 0
             ORDER BY expiry_date ASC NULLS LAST, id ASC
             LIMIT 1
        """), {"iid": str(inv_items["SYR-5ML"].id)})

        disp_v2 = StockDispersal(
            id              = uuid.uuid4(),
            branch_id       = BID,
            appointment_id  = appt_v2.id,
            dispersed_by_id = DR_MEHTA.id,
            dispersal_date  = today(),
            notes           = f"{FLOW_TAG} RCT sitting 2 consumables.",
        )
        session.add(disp_v2)
        await session.flush()
        for sku, qty, grn_id in (
            ("GLV-NITR", Decimal("1"), grn_item_gloves),    # 1 box of gloves opened
            ("SYR-5ML",  Decimal("3"), grn_item_syr),       # 3 syringes for irrigation
            ("COM-RESIN",Decimal("0.1"), grn_item_resin),   # partial kit (sitting 3 finishes)
        ):
            item = inv_items[sku]
            session.add(StockDispersalItem(
                dispersal_id      = disp_v2.id,
                inventory_item_id = item.id,
                quantity          = qty,
                unit_cost         = item.unit_cost,
                grn_item_id       = grn_id,
            ))
            item.current_stock -= qty
            if grn_id:
                await session.execute(text("""
                    UPDATE grn_items
                       SET qty_available = GREATEST(qty_available - :q, 0)
                     WHERE id = :gid
                """), {"q": qty, "gid": grn_id})
            session.add(StockMovement(
                id                = uuid.uuid4(),
                branch_id         = BID,
                inventory_item_id = item.id,
                movement_type     = MovementType.DISPERSAL,
                quantity_delta    = -qty,
                stock_after       = item.current_stock,
                reference_id      = appt_v2.id,
                reference_type    = "StockDispersal",
                notes             = f"RCT sitting 2 — {sku}",
            ))

        # Sitting 3 — scheduled next week, BOOKED.
        appt_v3 = Appointment(
            id               = uuid.uuid4(),
            branch_id        = BID,
            patient_id       = pat_vikram.id,
            doctor_id        = DR_MEHTA.id,
            appointment_date = d(7),
            start_time       = t(10, 0),
            end_time         = t(11, 30),
            duration_minutes = 90,
            channel          = BookingChannel.PHONE,
            status           = AppointmentStatus.CONFIRMED,
            treatment_type   = "RCT #36 — Sitting 3 (final)",
            department       = "Dental Care",
            notes            = f"{FLOW_TAG} RCT sitting 3 — obturation + composite.",
        )
        session.add(appt_v3)
        await session.flush()
        print("  ✓ Vikram Nair — RCT 3-sitting course (sitting 2 in progress)")

        # ════════════════════════════════════════════════════════════════════
        # PATIENT 4 — Sneha Kulkarni: no-show recovery
        # ════════════════════════════════════════════════════════════════════
        print("→ Patient 4: Sneha Kulkarni — no-show recovery flow…")

        cust_sneha = Customer(
            id           = uuid.uuid4(),
            phone        = "9988770004",
            country_code = "+91",
            full_name    = "Sneha Kulkarni",
            email        = "sneha.k@example.com",
            dob          = datetime.date(1991, 8, 18),
            gender       = "FEMALE",
            is_active    = True,
            is_verified  = True,
            medical_history = {
                "conditions": [], "medications": [],
                "surgical_history": [], "notes": "",
            },
            allergies = [],
            address   = "Row House 4, Vimanpura, Pune",
        )
        session.add(cust_sneha)

        pat_sneha = Patient(
            id         = uuid.uuid4(),
            branch_id  = BID,
            hac_code   = next_hac(),
            first_name = "Sneha",
            last_name  = "Kulkarni",
            dob        = datetime.date(1991, 8, 18),
            gender     = Gender.FEMALE.value,
            phone      = "9988770004",
            email      = "sneha.k@example.com",
            address    = "Row House 4, Vimanpura, Pune",
            medical_history = {
                "allergies": [], "conditions": [], "medications": [],
                "surgical_history": [],
                "notes": f"{FLOW_TAG} Booked Botox, no-showed. Rebook scheduled.",
            },
            consent_signed_at = now() - datetime.timedelta(days=5),
            is_active  = True,
            created_by = FRONT.id,
        )
        session.add(pat_sneha)
        await session.flush()
        session.add(CustomerPatient(
            customer_id = cust_sneha.id,
            patient_id  = pat_sneha.id,
            link_source = "booking_flow",
        ))

        botox = services["Botox — Forehead Lines"]
        # Make sure Botox has a deposit policy for the demo.
        if botox.deposit_type == DepositType.NONE:
            botox.deposit_type  = DepositType.PERCENT
            botox.deposit_value = Decimal("25.00")
            await session.flush()

        # The original (no-showed) appointment — 2 days ago.
        appt_sneha_orig = Appointment(
            id               = uuid.uuid4(),
            branch_id        = BID,
            patient_id       = pat_sneha.id,
            doctor_id        = DR_MEHTA.id,
            appointment_date = d(-2),
            start_time       = t(11, 0),
            end_time         = t(11, 30),
            duration_minutes = 30,
            channel          = BookingChannel.WEB,
            status           = AppointmentStatus.NO_SHOW,
            treatment_type   = "Botox — Forehead Lines",
            department       = "Skin & Aesthetics",
            deposit_amount   = (botox.price * Decimal("0.25")).quantize(Decimal("0.01")),
            deposit_paid     = True,
            deposit_paid_at  = now() - datetime.timedelta(days=3, hours=4),
            reminder_24h_sent = True,
            reminder_2h_sent  = True,
            notes            = f"{FLOW_TAG} Patient did not arrive; no contact.",
        )
        session.add(appt_sneha_orig)
        await session.flush()

        deposit_amt = appt_sneha_orig.deposit_amount   # ₹2,000
        # Captured deposit intent
        session.add(PaymentIntent(
            id                 = uuid.uuid4(),
            branch_id          = BID,
            purpose            = PaymentIntentPurpose.APPOINTMENT_DEPOSIT,
            appointment_id     = appt_sneha_orig.id,
            customer_id        = cust_sneha.id,
            patient_id         = pat_sneha.id,
            amount             = deposit_amt,
            amount_paise       = int(deposit_amt * 100),
            currency           = "INR",
            gateway            = PaymentGatewayProvider.RAZORPAY,
            gateway_order_id   = f"order_demo_{uuid.uuid4().hex[:14]}",
            gateway_payment_id = f"pay_demo_{uuid.uuid4().hex[:14]}",
            gateway_signature  = uuid.uuid4().hex + uuid.uuid4().hex[:32],
            receipt            = f"appt_{appt_sneha_orig.id.hex[:12]}",
            status             = PaymentIntentStatus.CAPTURED,
            captured_at        = now() - datetime.timedelta(days=3, hours=4),
            gateway_metadata   = {"method": "card", "last4": "4242"},
            idempotency_key    = f"deposit-{appt_sneha_orig.id}",
        ))

        # Automation outcome: 50% deposit forfeited as no-show fee invoice.
        # The remainder would be wallet-credited; we don't model the wallet
        # row here, just the fee invoice the cashier sees.
        forfeit = (deposit_amt * Decimal("0.50")).quantize(Decimal("0.01"))
        ns_subtotal, _, ns_taxable, ns_cgst, ns_sgst, ns_total = gst_split(
            forfeit, Decimal("1"))
        inv_ns = Invoice(
            id              = uuid.uuid4(),
            branch_id       = BID,
            patient_id      = pat_sneha.id,
            appointment_id  = appt_sneha_orig.id,
            invoice_number  = next_inv(),
            invoice_date    = str(d(-2)),
            due_date        = str(d(-2)),
            subtotal        = ns_subtotal,
            taxable_amount  = ns_taxable,
            cgst_amount     = ns_cgst,
            sgst_amount     = ns_sgst,
            total_tax       = ns_cgst + ns_sgst,
            total_amount    = ns_total,
            amount_paid     = ns_total,    # offset by forfeited deposit
            balance_due     = Decimal("0"),
            status          = InvoiceStatus.PAID,
            zoho_sync_status = ZohoSyncStatus.PENDING,
            finalized_at    = now() - datetime.timedelta(days=2, hours=2),
            notes           = f"{FLOW_TAG} No-show fee — 50% of deposit retained.",
        )
        session.add(inv_ns)
        await session.flush()
        session.add(InvoiceItem(
            invoice_id   = inv_ns.id,
            appointment_id = appt_sneha_orig.id,
            item_type    = InvoiceItemType.SERVICE,
            description  = "No-show fee — Botox booking",
            hsn_sac      = "999722",
            quantity     = Decimal("1"),
            unit_price   = forfeit,
            taxable_amt  = ns_taxable,
            gst_rate     = Decimal("18"),
            cgst_rate    = Decimal("9"),
            sgst_rate    = Decimal("9"),
            cgst_amount  = ns_cgst,
            sgst_amount  = ns_sgst,
            total_amount = ns_total,
        ))
        session.add(Payment(
            id                    = uuid.uuid4(),
            invoice_id            = inv_ns.id,
            branch_id             = BID,
            posted_by_user_id     = MANAGER.id,
            payment_mode          = PaymentMode.CARD,
            status                = PaymentStatus.SUCCESS,
            amount                = ns_total,
            total_amount          = ns_total,
            payment_date          = str(d(-2)),
            business_date         = d(-2),
            receipt_number        = next_pay(),
            reference_number      = "FORFEIT-DEPOSIT",
            notes                 = "Deposit forfeit — no-show automation",
            is_split_payment      = False,
            reconciliation_status = ReconciliationStatus.OPEN,
        ))

        # The rebook — patient called yesterday, now scheduled for next week.
        appt_sneha_new = Appointment(
            id               = uuid.uuid4(),
            branch_id        = BID,
            patient_id       = pat_sneha.id,
            doctor_id        = DR_MEHTA.id,
            appointment_date = d(7),
            start_time       = t(11, 0),
            end_time         = t(11, 30),
            duration_minutes = 30,
            channel          = BookingChannel.PHONE,
            status           = AppointmentStatus.CONFIRMED,
            treatment_type   = "Botox — Forehead Lines",
            department       = "Skin & Aesthetics",
            deposit_amount   = (botox.price * Decimal("0.25")).quantize(Decimal("0.01")),
            deposit_paid     = False,
            rescheduled_from = appt_sneha_orig.id,
            notes            = f"{FLOW_TAG} Rebook after no-show; deposit due.",
        )
        session.add(appt_sneha_new)
        await session.flush()

        # Domain events: NO_SHOW + the resulting INVOICE_FINALIZED.
        session.add(DomainEvent(
            id           = uuid.uuid4(),
            event_id     = uuid.uuid4(),
            event_name   = EventName.APPOINTMENT_NO_SHOW.value,
            branch_id    = BID,
            entity_type  = "appointment",
            entity_id    = appt_sneha_orig.id,
            payload      = {
                "appointment_id": str(appt_sneha_orig.id),
                "patient_id":     str(pat_sneha.id),
                "branch_id":      str(BID),
                "marked_at_iso":  (now() - datetime.timedelta(days=2, hours=2)).isoformat(),
                "deposit_amount": str(deposit_amt),
                "deposit_paid":   True,
                "_seed":          "complete_flow",
            },
            published_at   = now() - datetime.timedelta(days=2, hours=2),
            consumed_at    = now() - datetime.timedelta(days=2, hours=1, minutes=59),
            consumer_count = 1,
        ))
        session.add(DomainEvent(
            id           = uuid.uuid4(),
            event_id     = uuid.uuid4(),
            event_name   = EventName.INVOICE_FINALIZED.value,
            branch_id    = BID,
            entity_type  = "invoice",
            entity_id    = inv_ns.id,
            payload      = {
                "invoice_id": str(inv_ns.id),
                "patient_id": str(pat_sneha.id),
                "branch_id":  str(BID),
                "total":      str(ns_total),
                "finalized_at_iso": (now() - datetime.timedelta(days=2, hours=2)).isoformat(),
                "trigger":    "no_show_fee",
                "_seed":      "complete_flow",
            },
            published_at   = now() - datetime.timedelta(days=2, hours=2),
            consumed_at    = now() - datetime.timedelta(days=2, hours=1, minutes=58),
            consumer_count = 1,
        ))
        session.add(DomainEvent(
            id           = uuid.uuid4(),
            event_id     = uuid.uuid4(),
            event_name   = EventName.APPOINTMENT_BOOKED.value,
            branch_id    = BID,
            entity_type  = "appointment",
            entity_id    = appt_sneha_new.id,
            payload      = {
                "appointment_id": str(appt_sneha_new.id),
                "patient_id":     str(pat_sneha.id),
                "branch_id":      str(BID),
                "doctor_id":      str(DR_MEHTA.id),
                "scheduled_at_iso": ts(d(7), 11).isoformat(),
                "channel":        "PHONE",
                "rescheduled_from": str(appt_sneha_orig.id),
                "_seed":          "complete_flow",
            },
            published_at   = now() - datetime.timedelta(days=1),
            consumed_at    = now() - datetime.timedelta(days=1) + datetime.timedelta(seconds=2),
            consumer_count = 1,
        ))

        await session.flush()
        print("  ✓ Sneha Kulkarni — no-show → fee invoice → rebook scheduled\n")

        # ════════════════════════════════════════════════════════════════════
        # PART 5 — CRM: LEADS PIPELINE + MARKETING AUTOMATION
        # ════════════════════════════════════════════════════════════════════
        # Populates the Leads and Marketing modules so the CRM dashboards
        # (pipeline board, lead scoring, campaign performance, attribution)
        # have realistic data the moment you log in. Everything here is
        # tagged with FLOW_TAG in a notes/description field so --force can
        # find and remove it.
        print("→ CRM: seeding leads pipeline + marketing automation…")

        svc_hydra = services["HydraFacial"]
        svc_prp   = services["PRP Hair Treatment"]
        svc_botox = services["Botox — Forehead Lines"]

        def _activity(lead, user, atype, channel, summary, when):
            return LeadActivity(
                id            = uuid.uuid4(),
                lead_id       = lead.id,
                user_id       = (user.id if user else None),
                activity_type = atype,
                channel       = channel,
                summary       = f"{FLOW_TAG} {summary}",
                occurred_at   = when,
            )

        # ── Leads across every pipeline stage ────────────────────────────────
        # 1) WON — converted to Aarti (links lead history → patient record)
        lead_won = Lead(
            id=uuid.uuid4(), branch_id=BID,
            full_name="Aarti Joshi", phone="9988770001",
            email="aarti.joshi@example.com",
            stage=LeadStage.WON, owner_id=FRONT.id,
            source="meta_ad",
            utm_source="facebook", utm_medium="paid_social",
            utm_campaign="glow_diwali_2024", utm_term=None,
            utm_content="carousel_a",
            fbclid="fb.1.1700000000.AbCdEf", fbp="fb.1.1700000000.987654321",
            attribution_captured_at=now() - datetime.timedelta(days=9),
            interested_service_ids=str(svc_hydra.id),
            notes=f"{FLOW_TAG} Clicked Diwali carousel ad, booked HydraFacial.",
            first_contacted_at=now() - datetime.timedelta(days=8),
            last_contacted_at=now() - datetime.timedelta(days=3),
            qualified_at=now() - datetime.timedelta(days=7),
            consulted_at=now() - datetime.timedelta(days=3),
            won_at=now() - datetime.timedelta(days=2),
            converted_patient_id=pat_aarti.id,
            score=88, score_bucket=LeadScoreBucket.VERY_HOT,
            score_factors=[
                {"category": "engagement", "factor": "ad_click",        "points": 20},
                {"category": "intent",     "factor": "booking_started", "points": 40},
                {"category": "fit",        "factor": "service_premium", "points": 28},
            ],
            score_updated_at=now() - datetime.timedelta(days=2),
        )
        # 2) CONSULTED / HOT — google ad, attended a consult, not yet won
        lead_hot = Lead(
            id=uuid.uuid4(), branch_id=BID,
            full_name="Neha Bhandari", phone="9912340007",
            email="neha.bhandari@example.com",
            stage=LeadStage.CONSULTED, owner_id=DR_KAPOOR.id,
            source="google_ad",
            utm_source="google", utm_medium="cpc",
            utm_campaign="botox_search_2024", utm_term="botox near me",
            utm_content="rsa_v2",
            gclid="Cj0KCQ-demo-gclid-001",
            attribution_captured_at=now() - datetime.timedelta(days=5),
            interested_service_ids=str(svc_botox.id),
            notes=f"{FLOW_TAG} Searched 'botox near me', booked consult, deciding.",
            first_contacted_at=now() - datetime.timedelta(days=5),
            last_contacted_at=now() - datetime.timedelta(days=1),
            qualified_at=now() - datetime.timedelta(days=4),
            consulted_at=now() - datetime.timedelta(days=1),
            score=72, score_bucket=LeadScoreBucket.HOT,
            score_factors=[
                {"category": "engagement", "factor": "ad_click",       "points": 20},
                {"category": "intent",     "factor": "consult_done",   "points": 35},
                {"category": "recency",    "factor": "contacted_24h",  "points": 17},
            ],
            score_updated_at=now() - datetime.timedelta(days=1),
        )
        # 3) QUALIFIED / WARM — instagram DM
        lead_qual = Lead(
            id=uuid.uuid4(), branch_id=BID,
            full_name="Imran Shaikh", phone="9876541230",
            email=None,
            stage=LeadStage.QUALIFIED, owner_id=FRONT.id,
            source="instagram_dm",
            interested_service_ids=str(svc_prp.id),
            notes=f"{FLOW_TAG} DM'd about hair-fall, eligible for PRP, sent pricing.",
            first_contacted_at=now() - datetime.timedelta(days=3),
            last_contacted_at=now() - datetime.timedelta(days=2),
            qualified_at=now() - datetime.timedelta(days=2),
            score=54, score_bucket=LeadScoreBucket.WARM,
            score_factors=[
                {"category": "engagement", "factor": "dm_inbound",     "points": 18},
                {"category": "fit",        "factor": "clinically_fit", "points": 22},
                {"category": "recency",    "factor": "contacted_72h",  "points": 14},
            ],
            score_updated_at=now() - datetime.timedelta(days=2),
        )
        # 4) CONTACTED / COLD — walk-in enquiry, early
        lead_cont = Lead(
            id=uuid.uuid4(), branch_id=BID,
            full_name="Pooja Deshmukh", phone="9765412300",
            email="pooja.d@example.com",
            stage=LeadStage.CONTACTED, owner_id=FRONT.id,
            source="walk_in",
            interested_service_ids=str(svc_hydra.id),
            notes=f"{FLOW_TAG} Walked in for brochure, called back once.",
            first_contacted_at=now() - datetime.timedelta(days=1),
            last_contacted_at=now() - datetime.timedelta(days=1),
            score=28, score_bucket=LeadScoreBucket.COLD,
            score_factors=[
                {"category": "engagement", "factor": "walk_in",       "points": 15},
                {"category": "recency",    "factor": "contacted_24h", "points": 13},
            ],
            score_updated_at=now() - datetime.timedelta(days=1),
        )
        # 5) NEW / COLD — just arrived from the customer app, untouched
        lead_new = Lead(
            id=uuid.uuid4(), branch_id=BID,
            full_name="Sameer Kulkarni", phone="9701234567",
            email="sameer.k@example.com",
            stage=LeadStage.NEW, owner_id=None,
            source="customer_app",
            interested_service_ids=str(svc_botox.id),
            notes=f"{FLOW_TAG} Self-registered in app, requested callback. UNTOUCHED.",
            score=10, score_bucket=LeadScoreBucket.COLD,
            score_factors=[
                {"category": "engagement", "factor": "app_signup", "points": 10},
            ],
            score_updated_at=now(),
        )
        # 6) LOST — priced out, kept for analytics
        lead_lost = Lead(
            id=uuid.uuid4(), branch_id=BID,
            full_name="Rwithik Menon", phone="9890011223",
            email="rithik.menon@example.com",
            stage=LeadStage.LOST, owner_id=FRONT.id,
            source="meta_ad",
            utm_source="instagram", utm_medium="paid_social",
            utm_campaign="botox_aware_2024", utm_content="reel_b",
            fbclid="fb.1.1699000000.LostLead",
            attribution_captured_at=now() - datetime.timedelta(days=12),
            interested_service_ids=str(svc_botox.id),
            notes=f"{FLOW_TAG} Interested but quoted competitor was cheaper.",
            first_contacted_at=now() - datetime.timedelta(days=11),
            last_contacted_at=now() - datetime.timedelta(days=6),
            lost_at=now() - datetime.timedelta(days=5),
            lost_reason=LeadLostReason.PRICE,
            lost_notes=f"{FLOW_TAG} Went with a cheaper clinic in Baner.",
            score=38, score_bucket=LeadScoreBucket.WARM,
            score_factors=[
                {"category": "engagement", "factor": "ad_click", "points": 20},
                {"category": "intent",     "factor": "enquired",  "points": 18},
            ],
            score_updated_at=now() - datetime.timedelta(days=5),
        )
        all_leads = [lead_won, lead_hot, lead_qual, lead_cont, lead_new, lead_lost]
        for _ld in all_leads:
            session.add(_ld)
        await session.flush()

        # ── Lead activity logs (append-only touch history) ───────────────────
        session.add_all([
            _activity(lead_won, FRONT, LeadActivityType.CREATED, None,
                      "Lead auto-created from Meta ad click.",
                      now() - datetime.timedelta(days=9)),
            _activity(lead_won, FRONT, LeadActivityType.CONTACTED, "whatsapp",
                      "Sent welcome + slot options.",
                      now() - datetime.timedelta(days=8)),
            _activity(lead_won, FRONT, LeadActivityType.STAGE_CHANGE, None,
                      "QUALIFIED → CONSULTED after consult.",
                      now() - datetime.timedelta(days=3)),
            _activity(lead_won, FRONT, LeadActivityType.CONVERTED, None,
                      "Converted to patient (HydraFacial booked).",
                      now() - datetime.timedelta(days=2)),

            _activity(lead_hot, DR_KAPOOR, LeadActivityType.CREATED, None,
                      "Lead from Google search ad.",
                      now() - datetime.timedelta(days=5)),
            _activity(lead_hot, DR_KAPOOR, LeadActivityType.CONTACTED, "call",
                      "Discussed Botox, booked consult.",
                      now() - datetime.timedelta(days=4)),
            _activity(lead_hot, DR_KAPOOR, LeadActivityType.NOTE, None,
                      "Attended consult, weighing budget.",
                      now() - datetime.timedelta(days=1)),

            _activity(lead_qual, FRONT, LeadActivityType.CREATED, "whatsapp",
                      "Inbound IG DM about hair-fall.",
                      now() - datetime.timedelta(days=3)),
            _activity(lead_qual, FRONT, LeadActivityType.CONTACTED, "whatsapp",
                      "Shared PRP package pricing.",
                      now() - datetime.timedelta(days=2)),

            _activity(lead_cont, FRONT, LeadActivityType.CREATED, "in_person",
                      "Walk-in brochure request.",
                      now() - datetime.timedelta(days=1)),
            _activity(lead_cont, FRONT, LeadActivityType.CONTACTED, "call",
                      "Follow-up call, will think about it.",
                      now() - datetime.timedelta(days=1)),

            _activity(lead_new, None, LeadActivityType.CREATED, None,
                      "Self-registered via customer app — awaiting first touch.",
                      now()),

            _activity(lead_lost, FRONT, LeadActivityType.CREATED, None,
                      "Lead from Instagram awareness reel.",
                      now() - datetime.timedelta(days=11)),
            _activity(lead_lost, FRONT, LeadActivityType.LOST, "call",
                      "Marked LOST — chose cheaper competitor.",
                      now() - datetime.timedelta(days=5)),
        ])
        await session.flush()
        print(f"  ✓ Leads: {len(all_leads)} across NEW→WON/LOST with activity logs")

        # ── Marketing segments (saved audience queries) ──────────────────────
        seg_lapsed = MarketingSegment(
            id=uuid.uuid4(), branch_id=BID,
            name="Lapsed Patients — 90+ days",
            description=f"{FLOW_TAG} Patients with no visit in 90+ days.",
            rules=[{"field": "last_visit_days_ago", "op": "gte", "value": 90}],
            is_archived=False, created_by=MANAGER.id,
        )
        seg_highvalue = MarketingSegment(
            id=uuid.uuid4(), branch_id=BID,
            name="High-Value Aesthetic Patients",
            description=f"{FLOW_TAG} Lifetime spend ≥ ₹50,000.",
            rules=[{"field": "lifetime_spend", "op": "gte", "value": 50000}],
            is_archived=False, created_by=MANAGER.id,
        )
        session.add_all([seg_lapsed, seg_highvalue])

        # ── Static list (frozen audience for a one-off blast) ────────────────
        promo_list = MarketingStaticList(
            id=uuid.uuid4(), branch_id=BID,
            name="Diwali Promo Blast",
            description=f"{FLOW_TAG} Hand-picked patients for the Diwali offer.",
            member_count=3, created_by=MANAGER.id,
        )
        session.add(promo_list)
        await session.flush()
        session.add_all([
            MarketingStaticListMember(list_id=promo_list.id, patient_id=pat_aarti.id),
            MarketingStaticListMember(list_id=promo_list.id, patient_id=pat_rohan.id),
            MarketingStaticListMember(list_id=promo_list.id, patient_id=pat_vikram.id),
        ])

        # ── Campaigns ────────────────────────────────────────────────────────
        # A) CRON segment-driven 2-step win-back (whatsapp → email if no engage)
        camp_winback = MarketingCampaign(
            id=uuid.uuid4(), branch_id=BID,
            name="Lapsed Patient Win-Back",
            description=f"{FLOW_TAG} Re-engage patients lapsed 90+ days.",
            status="ACTIVE",
            audience_kind="SEGMENT", audience_ref_id=seg_lapsed.id,
            trigger_kind="CRON",
            trigger_config={"cron": "0 9 * * *", "tz": "Asia/Kolkata"},
            steps=[
                {"step_index": 0, "delay_hours": 0,  "channel": "whatsapp",
                 "skip_if_engaged": False,
                 "variants": [
                     {"variant_id": "_", "template_key": "lapsed_winback_v1", "weight": 1},
                 ]},
                {"step_index": 1, "delay_hours": 72, "channel": "email",
                 "skip_if_engaged": True,
                 "variants": [
                     {"variant_id": "_", "template_key": "lapsed_winback_followup", "weight": 1},
                 ]},
            ],
            max_per_day=200, throttle_days=14,
            start_at=now() - datetime.timedelta(days=7),
            created_by=MANAGER.id,
        )
        # B) MANUAL static-list 1-step Diwali broadcast
        camp_promo = MarketingCampaign(
            id=uuid.uuid4(), branch_id=BID,
            name="Diwali Skin Glow Offer",
            description=f"{FLOW_TAG} One-off Diwali offer to a static list.",
            status="ACTIVE",
            audience_kind="STATIC_LIST", audience_ref_id=promo_list.id,
            trigger_kind="MANUAL", trigger_config={},
            steps=[
                {"step_index": 0, "delay_hours": 0, "channel": "whatsapp",
                 "skip_if_engaged": False,
                 "variants": [
                     {"variant_id": "A", "template_key": "diwali_offer_v1", "weight": 1},
                     {"variant_id": "B", "template_key": "diwali_offer_v2", "weight": 1},
                 ]},
            ],
            max_per_day=500, throttle_days=30,
            start_at=now() - datetime.timedelta(days=1),
            created_by=MANAGER.id,
        )
        session.add_all([camp_winback, camp_promo])
        await session.flush()

        # ── Enrollments (one patient × campaign × trigger) ───────────────────
        # Rohan enrolled in win-back, step 0 sent, awaiting step 1.
        enr_rohan = CampaignEnrollment(
            id=uuid.uuid4(), campaign_id=camp_winback.id,
            patient_id=pat_rohan.id, branch_id=BID,
            enrolled_at=now() - datetime.timedelta(days=2),
            source="CRON", source_payload={"segment": "Lapsed Patients — 90+ days"},
            current_step=1, status="IN_PROGRESS",
            next_step_due_at=now() + datetime.timedelta(days=1),
        )
        # Vikram got the Diwali blast (single step) → COMPLETED.
        enr_vikram = CampaignEnrollment(
            id=uuid.uuid4(), campaign_id=camp_promo.id,
            patient_id=pat_vikram.id, branch_id=BID,
            enrolled_at=now() - datetime.timedelta(days=1),
            source="MANUAL", source_payload={"list": "Diwali Promo Blast"},
            current_step=1, status="COMPLETED",
            completed_at=now() - datetime.timedelta(hours=20),
        )
        # Aarti also on the Diwali blast, still in progress.
        enr_aarti = CampaignEnrollment(
            id=uuid.uuid4(), campaign_id=camp_promo.id,
            patient_id=pat_aarti.id, branch_id=BID,
            enrolled_at=now() - datetime.timedelta(days=1),
            source="MANUAL", source_payload={"list": "Diwali Promo Blast"},
            current_step=1, status="IN_PROGRESS",
        )
        session.add_all([enr_rohan, enr_vikram, enr_aarti])
        await session.flush()

        # ── Sends (per-step audit) ───────────────────────────────────────────
        send_rohan = CampaignSend(
            id=uuid.uuid4(), enrollment_id=enr_rohan.id, campaign_id=camp_winback.id,
            patient_id=pat_rohan.id, branch_id=BID,
            step_index=0, channel="whatsapp", status="SENT",
            template_key="lapsed_winback_v1", variant_id="_",
            provider_message_id="wamid.DEMO-rohan-0",
            to_phone_suffix="0002",
            sent_at=now() - datetime.timedelta(days=2),
        )
        send_vikram = CampaignSend(
            id=uuid.uuid4(), enrollment_id=enr_vikram.id, campaign_id=camp_promo.id,
            patient_id=pat_vikram.id, branch_id=BID,
            step_index=0, channel="whatsapp", status="SENT",
            template_key="diwali_offer_v1", variant_id="A",
            provider_message_id="wamid.DEMO-vikram-0",
            to_phone_suffix="0003",
            sent_at=now() - datetime.timedelta(days=1),
        )
        send_aarti = CampaignSend(
            id=uuid.uuid4(), enrollment_id=enr_aarti.id, campaign_id=camp_promo.id,
            patient_id=pat_aarti.id, branch_id=BID,
            step_index=0, channel="whatsapp", status="SENT",
            template_key="diwali_offer_v2", variant_id="B",
            provider_message_id="wamid.DEMO-aarti-0",
            to_phone_suffix="0001",
            sent_at=now() - datetime.timedelta(days=1),
        )
        session.add_all([send_rohan, send_vikram, send_aarti])
        await session.flush()

        # ── Engagement (webhook-driven events) ───────────────────────────────
        session.add_all([
            CampaignEngagement(id=uuid.uuid4(), send_id=send_rohan.id, kind="DELIVERED",
                               occurred_at=now() - datetime.timedelta(days=2)),
            CampaignEngagement(id=uuid.uuid4(), send_id=send_rohan.id, kind="READ",
                               occurred_at=now() - datetime.timedelta(days=2, hours=-1)),
            CampaignEngagement(id=uuid.uuid4(), send_id=send_vikram.id, kind="DELIVERED",
                               occurred_at=now() - datetime.timedelta(days=1)),
            CampaignEngagement(id=uuid.uuid4(), send_id=send_vikram.id, kind="CLICKED",
                               occurred_at=now() - datetime.timedelta(hours=22),
                               detail={"url": "https://hasta.in/diwali"}),
            CampaignEngagement(id=uuid.uuid4(), send_id=send_aarti.id, kind="DELIVERED",
                               occurred_at=now() - datetime.timedelta(days=1)),
        ])

        # ── Conversion (attributed downstream invoice) ───────────────────────
        # Vikram clicked the Diwali offer then transacted → credit the campaign.
        # source_id is a soft reference to the finalized invoice (no FK).
        session.add(CampaignConversion(
            id=uuid.uuid4(), enrollment_id=enr_vikram.id, campaign_id=camp_promo.id,
            patient_id=pat_vikram.id, branch_id=BID,
            kind="INVOICE_FINALIZED", source_id=uuid.uuid4(),
            occurred_at=now() - datetime.timedelta(hours=18),
            attributed_value=Decimal("8260.00"), attribution_window_days=14,
        ))

        # ── Marketing preference audit (consent trail) ───────────────────────
        session.add_all([
            MarketingPreferenceAudit(
                id=uuid.uuid4(), patient_id=pat_aarti.id, customer_id=cust_aarti.id,
                channel="whatsapp", was_opted_out=True, became_opted_out=False,
                source="customer_app", ip="49.36.10.22",
                user_agent="HastaApp/2.3 (Android 14)",
                note=f"{FLOW_TAG} Opted in to WhatsApp marketing in app.",
                changed_at=now() - datetime.timedelta(days=2),
            ),
            MarketingPreferenceAudit(
                id=uuid.uuid4(), patient_id=pat_sneha.id, customer_id=None,
                channel="sms", was_opted_out=False, became_opted_out=True,
                source="unsubscribe_link",
                note=f"{FLOW_TAG} Unsubscribed from SMS via footer link.",
                changed_at=now() - datetime.timedelta(days=1),
            ),
        ])
        await session.flush()
        print("  ✓ Marketing: 2 segments, 1 static list (3 members), "
              "2 campaigns, 3 enrollments, 3 sends, 5 engagements, "
              "1 conversion, 2 preference audits\n")

        # ════════════════════════════════════════════════════════════════════
        # COMMIT + SUMMARY
        # ════════════════════════════════════════════════════════════════════
        await session.commit()

    print("═" * 72)
    print("  ✅  COMPLETE-FLOW SEED DONE")
    print("═" * 72)
    print("""
  Login as any base-seed staff user (admin/manager/doctor/etc) and
  observe the four end-to-end journeys:

  1. Aarti Joshi      — TODAY 11:00 — IN_PROGRESS
                        Customer self-registered, paid ₹500 deposit,
                        signed 2 consents, full SOAP + before/after,
                        Vit-C serum dispensed (batch traced),
                        invoice paid via UPI, 4 follow-ups scheduled.

  2. Rohan Iyer       — TODAY 15:00 — COMPLETED
                        WhatsApp booking, PRP session 4 of 6
                        redeemed (no invoice — package covers).

  3. Vikram Nair      — TODAY 10:00 — IN_PROGRESS
                        Sitting 2 of 3 RCT (sitting 1 done last week,
                        sitting 3 booked +7d). DENTAL + PHOTO consents,
                        composite resin & gloves dispersed.

  4. Sneha Kulkarni   — D-2 NO_SHOW + D+7 CONFIRMED
                        Original appt no-showed; ₹2,360 fee invoice
                        auto-raised (deposit forfeit); rebook +7d.

  Customer-app phones: 9988770001 / 02 / 03 / 04 (+91)
  Patient HAC codes:   HAC00101 / 102 / 103 / 104

  Domain events written:    9 (4 lifecycle for Aarti, 3 for Sneha,
                                1 for Rohan, plus invoice_finalized)
  Follow-ups scheduled:     4 (all for Aarti)
  Consents stored:          5 (across 3 patients)
  Stock dispersals:         2 (Aarti + Vikram)

  ── CRM (Leads + Marketing) ──────────────────────────────────────
  Leads:                    6 (NEW · CONTACTED · QUALIFIED ·
                                CONSULTED/HOT · WON→Aarti · LOST/price)
  Lead activities:          14 (full touch history per lead)
  Marketing segments:       2 (lapsed 90d+, high-value)
  Static lists:             1 (Diwali Promo Blast — 3 members)
  Campaigns:                2 (CRON 2-step win-back, MANUAL Diwali blast)
  Enrollments / sends:      3 / 3  (whatsapp, with delivered/read/clicked)
  Conversions:              1 (Diwali click → invoice, ₹8,260 attributed)
  Preference audits:        2 (Aarti opt-in WA, Sneha opt-out SMS)
""")
    print("═" * 72 + "\n")


if __name__ == "__main__":
    asyncio.run(seed())
