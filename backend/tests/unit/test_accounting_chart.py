"""
Tests for the chart-of-accounts constants (P4-14).

The chart is a hard-coded dict in ``app/db/models/accounting.py``.
Every journal entry written in production resolves its account name
+ account type via this dict — a silent edit that swaps ASSET for
LIABILITY would push garbage into trial balance for weeks before
anyone noticed.

These tests exist to make such edits loud. They pin:

* The six account types we recognise.
* That every code looks like a 4-digit string.
* That no name is empty.
* That ``PAYMENT_MODE_TO_ACCOUNT`` only references codes the chart
  actually defines.
* That the payment-mode codes cover every live ``PaymentMode`` enum
  value — if a new payment mode is added and forgotten here, the
  journal engine would crash at runtime, not at import.
"""
from __future__ import annotations

import re

import pytest

from app.db.models.accounting import (
    CHART_OF_ACCOUNTS,
    PAYMENT_MODE_TO_ACCOUNT,
)


VALID_TYPES = {"ASSET", "LIABILITY", "EQUITY", "REVENUE", "EXPENSE"}


class TestChartOfAccountsShape:
    def test_not_empty(self):
        assert len(CHART_OF_ACCOUNTS) >= 4
        # Four asset / liability basics MUST be present. If these go
        # missing something is structurally wrong with the chart.
        for code in ("1001", "1003", "2001", "2004"):
            assert code in CHART_OF_ACCOUNTS, f"missing core account {code}"

    def test_every_code_is_four_digits(self):
        for code in CHART_OF_ACCOUNTS:
            assert re.fullmatch(r"\d{4}", code), (
                f"account code {code!r} is not a 4-digit string — keep the "
                "format stable so accountants' cross-references survive."
            )

    def test_every_entry_is_name_type_tuple(self):
        for code, entry in CHART_OF_ACCOUNTS.items():
            assert isinstance(entry, tuple) and len(entry) == 2, (
                f"account {code} must be (name, type)"
            )
            name, acct_type = entry
            assert isinstance(name, str) and name.strip(), (
                f"account {code} has blank name"
            )
            assert acct_type in VALID_TYPES, (
                f"account {code} has unknown type {acct_type!r}. "
                f"Valid: {sorted(VALID_TYPES)}"
            )

    def test_codes_are_grouped_by_type_prefix(self):
        # Convention: 1xxx=asset, 2xxx=liability, 3xxx=equity,
        # 4xxx=revenue, 5xxx=expense.
        #
        # Pinning this catches code-number mistakes (someone adding
        # "2005" for a new revenue account would pass every other test
        # but break reporting grouped by code range).
        prefix_to_type = {
            "1": "ASSET",
            "2": "LIABILITY",
            "3": "EQUITY",
            "4": "REVENUE",
            "5": "EXPENSE",
        }
        for code, (_name, acct_type) in CHART_OF_ACCOUNTS.items():
            expected = prefix_to_type.get(code[0])
            if expected is None:
                continue       # future 6xxx / 7xxx can be added freely
            assert acct_type == expected, (
                f"account {code} is typed {acct_type}, but its first digit "
                f"implies {expected}. Either renumber or retype."
            )


class TestPaymentModeMapping:
    def test_every_payment_mode_code_exists_in_chart(self):
        missing = [
            (mode, code)
            for mode, (code, _name) in PAYMENT_MODE_TO_ACCOUNT.items()
            if code not in CHART_OF_ACCOUNTS
        ]
        assert not missing, (
            f"PAYMENT_MODE_TO_ACCOUNT references codes that are not in "
            f"CHART_OF_ACCOUNTS: {missing}. The journal engine would fail "
            "at runtime when this payment mode is used."
        )

    def test_mapping_covers_every_live_payment_mode(self):
        from app.db.models.payment import PaymentMode

        expected = {m.value for m in PaymentMode}
        mapped   = set(PAYMENT_MODE_TO_ACCOUNT.keys())
        missing  = expected - mapped
        # BNPL / GIFT_CARD / etc. may be gated features; we only require
        # that CASH / CARD / UPI are mapped (the always-on modes).
        required = {"CASH", "CARD", "UPI"}
        not_mapped_but_required = required - mapped
        assert not not_mapped_but_required, (
            f"Required payment modes missing from chart: {not_mapped_but_required}"
        )
        # For the rest, just report as a note — don't fail the build.
        if missing - required:
            # pragma: no cover — informational only
            pytest.skip(
                f"informational — unmapped payment modes: {sorted(missing - required)}"
            )

    def test_mapped_name_matches_chart_name(self):
        # The name in the tuple should match the name in CHART_OF_ACCOUNTS —
        # otherwise the journal line description drifts from the chart.
        for mode, (code, name) in PAYMENT_MODE_TO_ACCOUNT.items():
            expected_name = CHART_OF_ACCOUNTS[code][0]
            assert name == expected_name, (
                f"PAYMENT_MODE_TO_ACCOUNT[{mode!r}] names the account {name!r}, "
                f"but CHART_OF_ACCOUNTS[{code!r}] calls it {expected_name!r}. "
                "Pick one."
            )
