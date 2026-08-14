"""Unit tests for ``app.events.types`` (P5-01).

These pin two invariants:

1. Every ``EventName`` has a ``REQUIRED_PAYLOAD_KEYS`` entry. A new
   event without required keys is a footgun — the publisher would
   accept an empty payload silently. The test catches that at CI time.
2. Required-key sets are subsets of the documented payload shapes
   (sanity check; the docstring is the contract).
"""
from __future__ import annotations

import pytest

from app.events.types import (
    EventName,
    LEGACY_SWEEP_DUPLICATES,
    REQUIRED_PAYLOAD_KEYS,
)


def test_every_event_has_required_keys_entry():
    """No EventName may be missing from REQUIRED_PAYLOAD_KEYS."""
    missing = [name for name in EventName if name not in REQUIRED_PAYLOAD_KEYS]
    assert missing == [], (
        f"EventName members without REQUIRED_PAYLOAD_KEYS entry: {missing}. "
        "Add them to types.py."
    )


def test_legacy_sweep_duplicates_are_real_events():
    """LEGACY_SWEEP_DUPLICATES must reference declared EventName members."""
    for ev in LEGACY_SWEEP_DUPLICATES:
        assert isinstance(ev, EventName)


def test_required_keys_always_includes_branch_id_for_business_events():
    """Every business event names a branch (audit & multi-tenancy invariant)."""
    # The whitelist below names the only events that may legitimately be
    # cross-branch. Today there are none, but the test is structured to
    # let us add one without ripping the assertion apart.
    cross_branch_whitelist: set[EventName] = set()
    for name, required in REQUIRED_PAYLOAD_KEYS.items():
        if name in cross_branch_whitelist:
            continue
        assert "branch_id" in required, (
            f"Event {name.value!r} should require branch_id "
            "(or be added to cross_branch_whitelist with a comment)"
        )


def test_event_name_string_values_use_dotted_namespace():
    """Naming convention check — ``entity.verb_past_tense``."""
    for name in EventName:
        assert "." in name.value, f"Event {name.name} value must use dotted form"
        # Two parts only — entity then verb. ``a.b.c`` is rejected so
        # we don't drift into deeper namespaces.
        parts = name.value.split(".")
        assert len(parts) == 2, (
            f"Event {name.name} value {name.value!r} must have exactly one dot"
        )
