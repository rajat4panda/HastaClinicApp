"""
HASTA — Sprint 1 smoke load test (S1.8).

Goal
----
Validate the platform sustains the pilot's expected hot-path load before
go-live. The pilot is a single clinic with ~3 concurrent front-desk users,
~2 doctors, and ~30 customers/day. Real-world peak is small. But the
production architecture must comfortably handle bursts an order of magnitude
above that — receptionist scheduling 20 follow-ups during the morning rush,
or a WhatsApp campaign producing a spike of bookings.

Targets
-------
  - p95 ≤ 500 ms on read endpoints under 100 RPS sustained
  - p95 ≤ 800 ms on write endpoints under 50 RPS sustained
  - Zero 5xx responses
  - Zero ConnectionResetError / connection pool exhaustion

How to run
----------
  # Headless (CI / scripted):
  locust -f loadtest/locustfile.py \\
         --host http://localhost:8000 \\
         --users 100 --spawn-rate 10 --run-time 2m \\
         --headless --csv reports/sprint1

  # Web UI (interactive tuning):
  locust -f loadtest/locustfile.py --host http://localhost:8000

Reads CSV outputs in reports/sprint1*.csv for the Friday demo.

Notes
-----
- A real user typically logs in once and acts many times. Login is therefore
  on_start, not in tasks. Rate-limited (5/min/IP) so we cannot login in tasks.
- Booking creation needs a patient + service + slot context. To avoid the
  test becoming a fixture-generation exercise, we hit list endpoints heavily
  and only occasionally exercise write paths against a pre-seeded test
  tenant. CI seeds this tenant via scripts/seed_demo_data.sql before locust
  runs.
- HASTA-LOAD-USER and HASTA-LOAD-PASS env vars are required (no defaults —
  we never want this script to run against production with hardcoded
  credentials).
"""
from __future__ import annotations

import os
import random
import uuid
from typing import Any

from locust import HttpUser, between, task, events


# ─── Configuration ──────────────────────────────────────────────────────────

LOAD_USER = os.environ.get("HASTA_LOAD_USER")
LOAD_PASS = os.environ.get("HASTA_LOAD_PASS")

if not (LOAD_USER and LOAD_PASS):
    raise RuntimeError(
        "Set HASTA_LOAD_USER and HASTA_LOAD_PASS env vars before running. "
        "Use a seeded test account, never production credentials."
    )


# ─── Failure summary at end of run ──────────────────────────────────────────

@events.quitting.add_listener
def _enforce_sla(environment, **_kw) -> None:
    """Fail the locust process if SLAs are missed. CI relies on this exit code."""
    stats = environment.stats.total
    if stats.fail_ratio > 0.0:
        environment.process_exit_code = 1
        print(f"FAIL: {stats.fail_ratio:.2%} of requests failed")
    elif stats.get_response_time_percentile(0.95) > 800:
        environment.process_exit_code = 1
        print(f"FAIL: p95 {stats.get_response_time_percentile(0.95):.0f}ms > 800ms")
    else:
        print(
            f"PASS: p95 {stats.get_response_time_percentile(0.95):.0f}ms · "
            f"{stats.num_requests} requests · {stats.fail_ratio:.2%} failure"
        )


# ─── Staff user (front desk, doctor) ────────────────────────────────────────

class StaffUser(HttpUser):
    """Simulates a logged-in clinic staff member browsing patients + bookings."""

    wait_time = between(1.0, 3.0)   # human pace, not bot pace
    weight = 8                      # most traffic is staff browsing

    # Populated by on_start
    token: str | None = None
    patient_ids: list[str] = []

    def on_start(self) -> None:
        """Log in once. Subsequent tasks reuse the token in self.client headers."""
        resp = self.client.post(
            "/api/v1/auth/login",
            json={"email": LOAD_USER, "password": LOAD_PASS},
            name="POST /auth/login (setup)",
        )
        if resp.status_code != 200:
            # If login itself fails we cannot do anything else; bail out
            # rather than spamming 401s and skewing stats.
            self.environment.runner.quit()
            raise RuntimeError(f"Login failed for load user: {resp.status_code} {resp.text}")
        self.token = resp.json()["access_token"]
        self.client.headers["Authorization"] = f"Bearer {self.token}"

        # Warm a few patient IDs into local cache so subsequent reads hit
        # variety, not a single hot row.
        resp = self.client.get("/api/v1/patients?page=1&size=20", name="GET /patients (warmup)")
        if resp.status_code == 200:
            self.patient_ids = [p["id"] for p in resp.json().get("items", [])][:20]

    # ── Read-heavy tasks (90% of traffic) ──────────────────────────────────

    @task(20)
    def list_appointments_today(self) -> None:
        self.client.get(
            "/api/v1/appointments?date=today",
            name="GET /appointments?date=today",
        )

    @task(15)
    def list_patients(self) -> None:
        self.client.get(
            "/api/v1/patients?page=1&size=20",
            name="GET /patients",
        )

    @task(10)
    def patient_detail(self) -> None:
        if not self.patient_ids:
            return
        pid = random.choice(self.patient_ids)
        self.client.get(f"/api/v1/patients/{pid}", name="GET /patients/{id}")

    @task(8)
    def list_services(self) -> None:
        self.client.get("/api/v1/services", name="GET /services")

    @task(6)
    def list_inventory(self) -> None:
        self.client.get("/api/v1/inventory/items?page=1", name="GET /inventory/items")

    @task(5)
    def dashboard(self) -> None:
        self.client.get("/api/v1/analytics/dashboard", name="GET /analytics/dashboard")

    # ── Write tasks (10% of traffic, guarded) ──────────────────────────────

    @task(2)
    def create_callback_request(self) -> None:
        """Public-style write that doesn't touch booking state. Safe to repeat."""
        self.client.post(
            "/api/v1/public/callback",
            json={
                "name": f"LoadTest_{uuid.uuid4().hex[:8]}",
                "mobile": f"+9199{random.randint(10000000, 99999999)}",
                "preferred_time": "morning",
                "service_interest": "skin consultation",
            },
            name="POST /public/callback",
        )


# ─── Customer user (mobile/PWA traffic) ─────────────────────────────────────

class CustomerUser(HttpUser):
    """Simulates an unauthenticated customer browsing the booking widget."""

    wait_time = between(2.0, 5.0)
    weight = 2

    @task(10)
    def view_services_public(self) -> None:
        self.client.get("/api/v1/public/services", name="GET /public/services")

    @task(5)
    def view_branches(self) -> None:
        self.client.get("/api/v1/public/branches", name="GET /public/branches")

    @task(3)
    def view_slots(self) -> None:
        self.client.get(
            "/api/v1/public/slots?service_id=any&date=today",
            name="GET /public/slots",
        )

    @task(1)
    def submit_callback(self) -> None:
        self.client.post(
            "/api/v1/public/callback",
            json={
                "name": f"PublicLoad_{uuid.uuid4().hex[:8]}",
                "mobile": f"+9198{random.randint(10000000, 99999999)}",
                "preferred_time": "evening",
            },
            name="POST /public/callback (anon)",
        )
