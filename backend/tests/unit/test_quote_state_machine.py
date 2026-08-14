"""
Unit tests for the Quote state machine (S7).

These tests verify that the ALLOWED_TRANSITIONS map matches the documented
state machine in app/db/models/quote.py and that terminal states stay
terminal. No DB or async work involved — pure function tests on
_can_transition.
"""
import pytest

from app.db.models.quote import QuoteStatus
from app.services.quote_service import ALLOWED_TRANSITIONS, _can_transition


ALL_STATUSES = list(QuoteStatus)
TERMINAL = {QuoteStatus.DECLINED, QuoteStatus.EXPIRED, QuoteStatus.CANCELLED}


# ─── Allowed transitions ────────────────────────────────────────────────────


class TestAllowed:
    def test_draft_can_go_to_sent(self):
        assert _can_transition(QuoteStatus.DRAFT, QuoteStatus.SENT)

    def test_draft_can_be_cancelled(self):
        assert _can_transition(QuoteStatus.DRAFT, QuoteStatus.CANCELLED)

    def test_sent_can_be_viewed(self):
        assert _can_transition(QuoteStatus.SENT, QuoteStatus.VIEWED)

    def test_sent_can_be_accepted(self):
        assert _can_transition(QuoteStatus.SENT, QuoteStatus.ACCEPTED)

    def test_sent_can_be_declined(self):
        assert _can_transition(QuoteStatus.SENT, QuoteStatus.DECLINED)

    def test_sent_can_expire(self):
        assert _can_transition(QuoteStatus.SENT, QuoteStatus.EXPIRED)

    def test_viewed_can_be_accepted(self):
        assert _can_transition(QuoteStatus.VIEWED, QuoteStatus.ACCEPTED)

    def test_viewed_can_be_declined(self):
        assert _can_transition(QuoteStatus.VIEWED, QuoteStatus.DECLINED)

    def test_accepted_can_be_cancelled(self):
        """Only before invoice conversion — the service layer adds an
        additional check via converted_invoice_id."""
        assert _can_transition(QuoteStatus.ACCEPTED, QuoteStatus.CANCELLED)


# ─── Forbidden transitions ─────────────────────────────────────────────────


class TestForbidden:
    def test_draft_cannot_jump_to_accepted(self):
        """DRAFT must go DRAFT → SENT → (VIEWED?) → ACCEPTED."""
        assert not _can_transition(QuoteStatus.DRAFT, QuoteStatus.ACCEPTED)

    def test_draft_cannot_go_backwards_to_draft(self):
        """No self-loops."""
        assert not _can_transition(QuoteStatus.DRAFT, QuoteStatus.DRAFT)

    def test_accepted_cannot_revert_to_viewed(self):
        """Acceptance is one-way."""
        assert not _can_transition(QuoteStatus.ACCEPTED, QuoteStatus.VIEWED)

    def test_accepted_cannot_revert_to_sent(self):
        assert not _can_transition(QuoteStatus.ACCEPTED, QuoteStatus.SENT)

    def test_viewed_cannot_go_back_to_sent(self):
        assert not _can_transition(QuoteStatus.VIEWED, QuoteStatus.SENT)

    def test_viewed_cannot_go_back_to_draft(self):
        assert not _can_transition(QuoteStatus.VIEWED, QuoteStatus.DRAFT)


# ─── Terminal states ───────────────────────────────────────────────────────


class TestTerminal:
    @pytest.mark.parametrize("terminal", list(TERMINAL))
    @pytest.mark.parametrize("target", ALL_STATUSES)
    def test_no_transitions_out_of_terminal(self, terminal, target):
        """DECLINED, EXPIRED, CANCELLED must accept zero target states."""
        assert not _can_transition(terminal, target), (
            f"Terminal state {terminal.value} unexpectedly allows -> {target.value}"
        )


# ─── Map completeness ──────────────────────────────────────────────────────


class TestMapShape:
    def test_every_status_has_an_entry(self):
        """Every QuoteStatus enum value must appear as a key in
        ALLOWED_TRANSITIONS — otherwise _can_transition silently returns
        False for any source state we forgot."""
        for s in ALL_STATUSES:
            assert s in ALLOWED_TRANSITIONS, f"Missing entry for {s.value}"

    def test_no_unknown_targets(self):
        """Every target in the map must also be a real QuoteStatus."""
        for src, targets in ALLOWED_TRANSITIONS.items():
            for tgt in targets:
                assert isinstance(tgt, QuoteStatus), (
                    f"{src.value} -> non-QuoteStatus target {tgt}"
                )

    def test_terminal_sets_are_empty(self):
        """The terminal markers in the docstring must match the empty
        target sets in the map."""
        for s in TERMINAL:
            assert ALLOWED_TRANSITIONS[s] == set(), (
                f"Terminal state {s.value} has non-empty targets: "
                f"{ALLOWED_TRANSITIONS[s]}"
            )
