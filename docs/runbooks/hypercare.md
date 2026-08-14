# HASTA — Hypercare Playbook (S3.4)

Hypercare is the two-week window after cutover where the engineering
team treats the pilot clinic as a P1 customer at all times. The goal:
catch every problem inside 16 hours and fix the root cause, not patch
the symptom.

Hypercare ends when seven consecutive days pass without a P1 ticket.

## Severity definitions

Used in every ticket. Auto-determines the response SLA below.

| Sev | Meaning | Examples |
|-----|---------|----------|
| P1 — Critical | Clinic cannot operate on the system | Login broken, can't take payments, all bookings failing, data visible to wrong patient |
| P2 — Major   | A core flow is broken but workarounds exist | Invoice PDF missing, WhatsApp delivery delayed >15min, single role hits a 500 |
| P3 — Minor   | Cosmetic / single edge case / annoyance | Wrong label, sort order weird, one staff member confused |

If you're not sure, escalate one level. P3-that-was-actually-P1
discovered next morning is what kills pilots.

## SLA targets

| Sev | First response | Investigation start | Resolution or workaround |
|-----|----------------|---------------------|--------------------------|
| P1  | 15 min         | 30 min              | 4 hours                  |
| P2  | 1 hour         | 4 hours             | 24 hours                 |
| P3  | Next business day | Within the sprint | Backlog                  |

## On-call rota

Two-person rotation, alternating days. Each person has a primary
shift and an evening secondary. Hand-offs at 09:00 IST daily, in a
10-minute Slack or phone call covering: what's open, what's in flight,
what's at risk.

| Day      | Primary  | Secondary (after 18:00 IST) |
|----------|----------|------------------------------|
| Mon, Wed, Fri | Eng A | Eng B |
| Tue, Thu, Sat | Eng B | Eng A |
| Sun (low-traffic) | Whoever is awake — passive monitoring | — |

Holidays: pre-arrange a swap, don't no-show.

## Daily standup format (15 min, 09:00 IST)

Attendees: on-call eng, PM, clinic manager (their participation is the
critical part — they have the ground truth).

1. Clinic manager: "What happened yesterday, in their words." Bookings,
   complaints, anything weird.
2. On-call: every ticket opened, every ticket closed, queue depth.
3. PM: trend over the week so far. Are P1s decreasing? Are the same
   complaints repeating?

Output: written notes in `docs/hypercare/day-N.md`. Even short notes.

## Triage queue

Single Slack channel `#hasta-hypercare`. Every report lands there
regardless of source (clinic-manager call, staff complaint, alert).
On-call eng triages within 15 minutes of post:

1. Acknowledge: thumbs-up the message.
2. Assess severity (P1/P2/P3).
3. If P1: create a Linear/Jira issue, drop link in thread, page the
   second on-call if you need help.
4. If P2: create issue, schedule for today.
5. If P3: create issue with `hypercare-backlog` label, move on.

Templated reply once severity is set:

> Acknowledged. Severity: P1. Issue: HASTA-456. ETA on workaround: 30
> min. Will update in this thread every 15 min until resolved.

## Monitoring

Grafana dashboard `pilot-clinic` (Sprint 3.6) is the single dashboard
to watch. Pin it to a TV or second monitor for the first 5 days.

Specific alerts that should page on-call:

| Alert | Threshold | Why |
|-------|-----------|-----|
| API 5xx rate > 1% | over 5 min | Code error reaching customers |
| Booking failure rate > 5% | over 5 min | Customer-facing breakage |
| Payment capture failure > 2% | over 10 min | Money on the line |
| Celery queue depth > 100 | for 5 min | WhatsApp/Zoho backing up |
| DB connection pool > 80% | for 2 min | Imminent saturation |
| /health returns non-200 | any | Server down |

Quiet alerts (only for the daily review, do not page):
- p95 latency > 2s
- Single-user 4xx storms (probably a bot)
- Low disk warning > 70%

## Bug triage Friday

Every Friday at 16:00 IST, on-call + PM walk the `hypercare-backlog`
label and decide: ship next sprint, defer to backlog, or close as
won't-fix. Communicate the won't-fix decisions to the clinic manager
explicitly — they need to know we heard them and chose not to do it.

## Escalation tree

```
        Clinic staff
             │
             ▼
        Clinic manager  ─────────► Slack #hasta-hypercare
             │                              │
             │                              ▼
             │                       On-call engineer
             │                              │
             │  (if no response in 30m)     │ (if P1, can't resolve in 2h)
             ▼                              ▼
        PM (direct call)               Tech lead / 2nd on-call
                                              │
                                              │ (if P1, lasting >4h)
                                              ▼
                                          Founder / customer
```

The clinic manager has direct phone numbers for: on-call eng, PM,
tech lead. Numbers go on a printed card at the front desk. Update if
on-call changes.

## Two things the team must NOT do

1. **Do not "just push a quick fix" without a PR.** Even at 3am. Every
   change goes through CI, even if CI is "smoke test + one approval".
   The pilot platform is now production. Cowboy patches caused 60% of
   the second-week incidents in every pilot I've seen.

2. **Do not say "the user is wrong."** They might be wrong about the
   solution; they are never wrong about the experience. Log the
   complaint, investigate, then disagree with data. "Works on my
   machine" is not a closing comment.

## Exit criteria — when is hypercare over?

Seven consecutive days with:
- Zero P1 incidents
- Zero unresolved P2 incidents at end-of-day
- Clinic manager saying explicitly "I don't need to call you today"
- DSR + invoice numbers reconcile to clinic's manual count to within 0.1%

When all four hit for a week, hypercare ends. The pilot moves to
standard support: business-hours response, weekly check-in instead of
daily.

## Templates

### P1 incident log entry

```markdown
## YYYY-MM-DD HH:MM — P1 — <short description>

- Reported by: <staff name / "alert at 14:23">
- Detected: <time>
- Triaged: <time>
- Workaround in place: <time> (<what was the workaround>)
- Root cause: <one paragraph>
- Fixed by: <PR link>
- Follow-up actions: <test added, alert added, doc updated>
```

### Day-N standup notes

```markdown
# Hypercare Day N — YYYY-MM-DD

## Clinic manager report
- Bookings yesterday: 14
- Complaints: 1 — a customer didn't receive the reminder WhatsApp
  message (resolved: phone number had a typo, customer corrected in
  app)
- Surprises: none

## Tickets
- Opened: 2 (HASTA-501, HASTA-502)
- Closed: 1 (HASTA-499)
- Open carry-over: 3

## Trends
- P1 count last 7d: 1 (was 3 the week before)
- Avg time-to-acknowledge: 8 min (target: <15)
- DSR vs manual count variance: ₹0 (perfect)

## Risks
- Razorpay webhook retries climbing — investigating later today
```
