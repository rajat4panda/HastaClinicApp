# HASTA — Pilot UAT Scripts (S2.6)

These scripts cover the 20+ scenarios required for sign-off before the pilot
clinic goes live in Sprint 3. Each scenario has explicit pre-conditions,
steps, and pass criteria. UAT is run with the pilot clinic's actual staff
on the staging environment seeded with a representative dataset.

## How to use

1. Stage data: `docker compose run --rm backend python scripts/seed_uat_dataset.py`
2. Walk each scenario with the responsible role.
3. For each scenario: mark ✅ pass / ❌ fail and capture screenshot evidence
   in `docs/uat/evidence/<scenario-id>/`.
4. UAT is signed off when every scenario passes once consecutively in
   staging — that becomes the green-light for production cutover (S3).

---

## A. Booking & scheduling

### A1. Walk-in patient registration → same-day booking
**Role:** Front Desk

1. Customer arrives without an appointment.
2. Front Desk: Patients → New → fill demographics + mobile.
3. System assigns HAC code automatically (`HAC-2026-NNNNN`).
4. Front Desk: New Appointment → today, any available slot.
5. Patient receives WhatsApp confirmation within 60 s.

**Pass:** HAC code unique, appointment confirmed, WhatsApp delivered.

### A2. Booking with package redemption
**Role:** Front Desk

1. Patient has an active package with sessions remaining.
2. Book an appointment.
3. POS shows "Redeemable from package: 4 sessions left" badge.
4. Confirm booking → package counter decrements by 1.

**Pass:** Counter decrement reflected in patient detail; audit log shows redemption.

### A3. Reschedule with 4-hour notice
**Role:** Patient via WhatsApp link OR Front Desk

1. Patient has appointment in 3 hours.
2. Reschedule to next-day slot.
3. Old slot freed; new slot locked.
4. Patient receives reschedule confirmation.

**Pass:** Two WhatsApp messages received (cancellation + new confirmation).

### A4. Double-booking attempt is blocked
**Role:** Front Desk

1. Try to book Dr. A at 10:00 when Dr. A already has a 10:00 booking.
2. Expect: 409 Conflict with structured error naming Dr. A's existing slot.

**Pass:** No second booking is created.

### A5. No-show with deposit
**Role:** Front Desk (system observes)

1. Patient with ₹500 deposit doesn't arrive within 15 min of slot start.
2. Front Desk marks NO_SHOW.
3. System: credit-note for 50% of deposit (₹250) auto-created.
4. WhatsApp with rebook link sent to patient.

**Pass:** Credit note in patient record + WhatsApp delivered.

---

## B. Clinical workflow

### B1. SOAP note with treatment plan
**Role:** Doctor

1. Open today's first patient in calendar.
2. Write SOAP note using laser-skin template.
3. Attach a before-photo from mobile capture.
4. Build a 3-session treatment plan.
5. Save.

**Pass:** Plan visible on patient timeline; consumables auto-estimated in inventory.

### B2. Dental course scheduling
**Role:** Doctor

1. Open dental patient.
2. Schedule 5-sitting Root Canal course.
3. Assign sittings to dates 1 week apart.

**Pass:** All 5 sittings visible on calendar; patient receives summary WhatsApp.

### B3. Consumable dispersal during treatment
**Role:** Doctor / Therapist

1. Complete a Botox session.
2. Mark Botox SKU as consumed (5 units).
3. Inventory dispersal screen → FEFO picks earliest-expiry batch.
4. Stock-on-hand decrements; patient-batch trace updated.

**Pass:** Ops can answer "which patients got batch BX-2026-04?" in <30 s.

---

## C. Billing & payments

### C1. Cash invoice with package mix
**Role:** Cashier

1. Patient finishes consultation + 1 product purchase.
2. POS: add consultation service + product.
3. Apply 10% discount (within band, no approval).
4. Take payment in cash; print receipt.

**Pass:** Invoice GST split is correct (5/12/18/28%); cash matches POS total.

### C2. Split tender (card + UPI)
**Role:** Cashier

1. Patient pays ₹15,000 with ₹10,000 on card + ₹5,000 UPI.
2. POS records both methods on the same invoice.
3. End-of-day DSR reflects both tenders correctly.

**Pass:** DSR sum of tenders = invoice total.

### C3. Refund on package with sessions used
**Role:** Cashier (Manager-approved)

1. Patient bought 6-session laser package, 2 sessions consumed.
2. Refund request approved.
3. Refund calculator computes: (4/6 × price) - discount lock - any payment fees.
4. Credit note created; Zoho reflects within 60 s.

**Pass:** Customer receives WhatsApp confirmation with breakdown.

### C4. Discount above ceiling triggers approval
**Role:** Cashier

1. Try 25% discount when service ceiling is 15%.
2. Manager-approval prompt appears.
3. Manager approves on their device.
4. Discount saves.

**Pass:** Audit log captures requester + approver + amount.

---

## D. Day-end / Finance

### D1. Daily Sales Report email at 21:00 IST
**Role:** Branch Manager (system runs)

1. Day's transactions complete.
2. At 21:00 IST, Celery Beat job emails owner the DSR PDF.
3. PDF balances to POS to the rupee.

**Pass:** Tender breakdown + refunds + discounts + cancellations all visible.

### D2. End-of-day cash reconciliation
**Role:** Cashier

1. Cashier counts cash drawer; enters total.
2. Reconciliation screen shows expected vs actual variance.
3. Variance under ₹100 auto-passes; above triggers manager note requirement.

**Pass:** Variance recorded; reconciliation report exports.

### D3. GST summary at month-end
**Role:** Accounts

1. Month ends.
2. Export GSTR-1 compatible XLSX from /reports/gst.
3. Totals match invoice_items.cgst/sgst/igst sum.

**Pass:** Accountant files GSTR-1 without manual editing.

---

## E. Inventory

### E1. GRN with batch + expiry
**Role:** Inventory Manager

1. Goods arrive — 100 units of Botox at ₹1,500/unit, batch BX-2026-04, expiry 2027-04-30.
2. Create GRN with all fields.
3. Stock ledger shows +100; valuation updates.

**Pass:** Patient-batch trace works downstream; expiry alerts will fire at T-30d.

### E2. Stocktake variance
**Role:** Inventory Manager

1. Counted stock for 10 SKUs.
2. Enter counts; 1 SKU shows -2 unit variance.
3. Manager approves with reason "discarded — broken vial".

**Pass:** Wastage logged; ledger reconciles.

### E3. Reorder alert fires
**Role:** System (Inventory Manager observes)

1. SKU drops below par level after dispersal.
2. Beat sweep at 08:00 IST creates draft PurchaseOrder.
3. Manager gets WhatsApp + dashboard alert.

**Pass:** PO appears in queue, prefilled with supplier + quantities.

---

## F. GDPR & Compliance (S2)

### F1. Customer requests data export
**Role:** Patient (customer app)

1. Sign in to customer app.
2. Settings → Privacy → Download my data.
3. Confirm.
4. Receive JSON export within 60 s.

**Pass:** Export includes profile, appointments, invoices, packages, wallet.

### F2. Customer requests account deletion
**Role:** Patient

1. Settings → Privacy → Delete my account.
2. Type the exact phrase `DELETE MY ACCOUNT`.
3. Confirm.
4. Receive email confirming 30-day window.

**Pass:** Account status shows "Scheduled for deletion in 30 days".

### F3. Customer cancels deletion before window closes
**Role:** Patient

1. Within 30 days of F2, sign in.
2. App shows "Account scheduled for deletion — cancel?"
3. Tap cancel.

**Pass:** Status reverts to active; subsequent logins normal.

### F4. Anonymization runs at 30 days
**Role:** System (Manager observes)

1. F2 was 30 days ago.
2. Hourly sweep at any time after T+30d picks up the row.
3. Customer record has name "Deleted User", phone `+91DELETED-XXXX`,
   medical_history empty.
4. Appointments and invoices remain (financial retention).

**Pass:** PII gone; audit retains the request row.

### F5. Database snapshot is encrypted at rest
**Role:** DevOps

1. Take a pg_dump of staging.
2. Grep the dump for known plaintext medical-history string.
3. Should NOT be found.
4. The dump should show Fernet tokens (`gAAAAA...`) instead.

**Pass:** No plaintext PII in dump.

---

## G. Multi-branch / Tenant safety

### G1. Branch Manager cannot see other branch data
**Role:** Branch Manager (Branch A)

1. Sign in.
2. Open Patients list.
3. Should show ONLY Branch A patients.
4. Direct URL access to Branch B patient → 403.

**Pass:** Branch isolation enforced.

### G2. Super Admin can switch branches
**Role:** Super Admin

1. Sign in.
2. Header → Branch switcher → select Branch B.
3. All dashboards refetch with B's data.

**Pass:** Context cleanly switches.

---

## Sign-off

| Section | Scenarios | Pass | Fail | Owner |
|---|---|---|---|---|
| A. Booking          | 5 | ☐ | ☐ | Front Desk Lead |
| B. Clinical         | 3 | ☐ | ☐ | Lead Doctor |
| C. Billing          | 4 | ☐ | ☐ | Cashier Lead |
| D. Day-end          | 3 | ☐ | ☐ | Branch Manager |
| E. Inventory        | 3 | ☐ | ☐ | Inventory Manager |
| F. GDPR             | 5 | ☐ | ☐ | DPO / Platform Lead |
| G. Multi-branch     | 2 | ☐ | ☐ | Platform Lead |
| **Total**           | **25** | | | |

UAT signed off by: __________________________  Date: __________
