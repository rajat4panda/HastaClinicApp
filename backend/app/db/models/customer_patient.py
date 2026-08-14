"""
CustomerPatient association — P1-07.

Models the many-to-many relationship between customers (phone-based
app identity) and patients (branch-scoped clinical record). See
migration ``033_customer_patient_links`` for the rationale.

Deliberately NOT adding ``relationship()`` attributes to Customer or
Patient here — those would pull this model into the import graph of
every service that touches either side, and the services that need
the link query it directly via ``select(CustomerPatient)``. Keeping
this model self-contained reduces import-cycle surface area.
"""
from sqlalchemy import Column, DateTime, ForeignKey, PrimaryKeyConstraint, String, text
from sqlalchemy.dialects.postgresql import UUID

from app.db.models.base import Base


class CustomerPatient(Base):
    __tablename__ = "customer_patients"

    customer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
    )
    patient_id = Column(
        UUID(as_uuid=True),
        ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=False,
    )
    linked_at = Column(
        DateTime(timezone=True),
        server_default=text("now()"),
        nullable=False,
    )
    # Values: 'phone_backfill' | 'otp_verification' | 'booking_flow'
    link_source = Column(
        String(20),
        nullable=False,
        server_default="phone_backfill",
    )

    __table_args__ = (
        PrimaryKeyConstraint("customer_id", "patient_id", name="pk_customer_patients"),
    )

    def __repr__(self) -> str:
        return (
            f"<CustomerPatient customer={self.customer_id} "
            f"patient={self.patient_id} via={self.link_source}>"
        )
