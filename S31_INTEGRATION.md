# S31 INTEGRATION — HGPP Doctor Pay

## 1. Migrate

```powershell
docker compose exec backend alembic upgrade head   # applies 077_hgpp_doctor_pay
docker compose restart backend
```

No new env vars. No Celery changes.

## 2. Redeploy frontend

```powershell
cd frontend
npm run build
# redeploy the WHOLE dist/ folder (hashed asset names change), then hard-refresh (Ctrl+Shift+R)
```

## 3. First-time setup (in the UI, ~2 minutes)

Settings → Incentives → **Doctor pay (HGPP)** tab:

1. **Rate card & doctors** → add each doctor from the dropdown with their
   monthly base salary (₹35,000 / ₹10,000 per the workbook).
2. Review the pre-filled scheme (it ships with the workbook's exact
   values: ₹350/package, ₹250/procedure, the five revenue slabs, etc.).
   Adjust if needed → **Save rate card**.
3. **Monthly worksheet** → collected/packages/procedures populate
   automatically from real payments. Enter the manual columns
   (consults, conversion %, repeats, reviews, videos, camps,
   satisfaction %, responses) as the month progresses.
4. At payroll time: **Payout statement** → verify → lock each doctor's
   month in the worksheet. Locked = frozen forever.

## 4. Data prerequisites for correct numbers

- Invoices must carry `doctor_id` for revenue to attribute to a doctor;
  unattributed invoices roll into "Clinic (shared)" (correct for
  pharmacy walk-ins, wrong if front-desk forgets to pick the doctor).
- Payments must be SUCCESS with a `business_date` (the POS sets this).
- Package sales must be billed as `PACKAGE_PURCHASE` line items.
- Consultation services should have "consult" in their name/code to be
  excluded from the procedure count.

## 5. API surface (for reference)

```
GET  /api/v1/branches/{bid}/hgpp/rate-card
PUT  /api/v1/branches/{bid}/hgpp/rate-card
GET  /api/v1/branches/{bid}/hgpp/participants
PUT  /api/v1/branches/{bid}/hgpp/participants
GET  /api/v1/branches/{bid}/hgpp/eligible-staff
GET  /api/v1/branches/{bid}/hgpp/worksheet?fy_start=YYYY-04-01
PUT  /api/v1/branches/{bid}/hgpp/months/{staff_id}/{YYYY-MM-01}
POST /api/v1/branches/{bid}/hgpp/months/{staff_id}/{YYYY-MM-01}/lock
POST /api/v1/branches/{bid}/hgpp/months/{staff_id}/{YYYY-MM-01}/unlock   (SUPER_ADMIN)
GET  /api/v1/branches/{bid}/hgpp/statement?month=YYYY-MM-01
GET  /api/v1/branches/{bid}/hgpp/year-summary?fy_start=YYYY-04-01
```

Auth: BRANCH_MGR (own branch) or SUPER_ADMIN; unlock SUPER_ADMIN only.
