"""Patch instructions: ``PurchaseOrder.created_via`` (P5-05).

Add the field below to the ``PurchaseOrder`` ORM class in
``backend/app/db/models/inventory.py``. The migration
``051_po_created_via`` adds the column at the DB level; this is the
matching application-side declaration.
"""

# In backend/app/db/models/inventory.py, inside the
# ``class PurchaseOrder(UUIDMixin, TimestampMixin, Base):`` block,
# alongside the other Column declarations (e.g. after ``status``):
"""
    created_via      = Column(String(20), nullable=False, default=\"manual\")
    # P5-05: 'manual' (default) for staff-created POs via the inventory router;
    # 'auto_reorder' for POs the daily sweep drafts. Future P5-05b adds
    # 'auto_expiry' for batch-expiry-driven drafts.
"""

# No changes to the existing PurchaseOrder methods or relationships
# — the column is additive.
