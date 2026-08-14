"""
ServiceConsumable — the per-service "treatment kit" (S19 / P5-04b).

Each row says: performing service X consumes `quantity` of inventory item Y.
On `appointment.completed`, the treatment-completed fan-out reads the kit for
the appointment's `service_id` and FEFO-deducts those items from the branch's
stock (see TreatmentCompletedService.deduct_consumables).

Branch scoping
--------------
Both `services` and `inventory_items` are branch-scoped. A kit row links a
service to an item; the item is expected to belong to the same branch as the
service. The kit-management endpoint validates this on write, and the
deduction path deducts from the appointment's branch — so a kit referencing a
foreign-branch item simply won't deduct (logged as a shortfall) rather than
silently draining another branch's stock.

quantity is Numeric(12,2) to match inventory units (some consumables are
fractional — "0.5 vial", "2.5 ml").
"""
from __future__ import annotations

from sqlalchemy import Column, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


class ServiceConsumable(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "service_consumables"
    __table_args__ = (
        UniqueConstraint("service_id", "inventory_item_id",
                         name="uq_service_consumable_item"),
    )

    service_id        = Column(UUID(as_uuid=True),
                               ForeignKey("services.id", ondelete="CASCADE"),
                               nullable=False, index=True)
    inventory_item_id = Column(UUID(as_uuid=True),
                               ForeignKey("inventory_items.id", ondelete="RESTRICT"),
                               nullable=False, index=True)
    quantity          = Column(Numeric(12, 2), nullable=False)

    service = relationship("Service", back_populates="consumables")
    item    = relationship("InventoryItem", lazy="selectin")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ServiceConsumable svc={self.service_id} item={self.inventory_item_id} qty={self.quantity}>"
