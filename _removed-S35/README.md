# Removed in S35-BRAND

These three files formed an unrouted public-booking flow that called
`bookingApi.getBranches()` / `.getStaff()` — methods that do not exist.

Their backend counterpart, `app/api/v1/public/booking.py`, imports
`app.models.branch` (the `app/models/` directory is empty), is not mounted in
`main.py`, and declares `id: int` while the real models use UUID primary keys.

Kept here only for reference. They are also present at their original paths in
`hasta-platform-1408-3.zip`.

- BookingPage.tsx    (was src/pages/)
- StepBranch.tsx     (was src/components/booking/)
- StepStaff.tsx      (was src/components/booking/)
