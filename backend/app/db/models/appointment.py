"""
Appointment model — 7-state lifecycle + queue token management.

Step 7 additions:
  - room_id      FK → rooms      (optional — enables room conflict check)
  - equipment_id FK → equipment  (optional — enables equipment conflict check)
  - deposit_amount, deposit_paid, deposit_paid_at
"""
import enum

from sqlalchemy import (
    Boolean, Column, Date, DateTime, Enum, ForeignKey,
    Integer, Numeric, String, Text, Time,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


class AppointmentStatus(str, enum.Enum):
    BOOKED      = "BOOKED"
    CONFIRMED   = "CONFIRMED"
    CHECKED_IN  = "CHECKED_IN"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED   = "COMPLETED"
    CANCELLED   = "CANCELLED"
    NO_SHOW     = "NO_SHOW"


class BookingChannel(str, enum.Enum):
    WALK_IN  = "WALK_IN"
    WHATSAPP = "WHATSAPP"
    WEB      = "WEB"
    PHONE    = "PHONE"


class Appointment(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "appointments"

    branch_id  = Column(UUID(as_uuid=True), ForeignKey("branches.id",  ondelete="RESTRICT"),
                        nullable=False, index=True)
    patient_id = Column(UUID(as_uuid=True), ForeignKey("patients.id",  ondelete="RESTRICT"),
                        nullable=False, index=True)
    doctor_id  = Column(UUID(as_uuid=True), ForeignKey("users.id",     ondelete="SET NULL"),
                        nullable=True,  index=True)

    # Step 7 — resource allocation
    room_id      = Column(UUID(as_uuid=True), ForeignKey("rooms.id",     ondelete="SET NULL"),
                          nullable=True, index=True)
    equipment_id = Column(UUID(as_uuid=True), ForeignKey("equipment.id", ondelete="SET NULL"),
                          nullable=True, index=True)

    # Schedule
    appointment_date = Column(Date, nullable=False, index=True)
    start_time       = Column(Time, nullable=False)
    end_time         = Column(Time)
    duration_minutes = Column(Integer, default=30)

    # Queue
    queue_token = Column(Integer)
    queue_date  = Column(Date)

    # Classification
    treatment_type = Column(String(200))
    department     = Column(String(100))
    # S19 (P5-04b) — structured link to the catalogue Service. Nullable:
    # legacy/walk-in/free-text appointments carry only treatment_type. When
    # set, it powers consumable-kit deduction on completion and slot-validated
    # reschedule. ON DELETE SET NULL so deleting a service doesn't orphan history.
    service_id     = Column(UUID(as_uuid=True), ForeignKey("services.id", ondelete="SET NULL"),
                            nullable=True, index=True)
    channel        = Column(Enum(BookingChannel,   name="booking_channel_enum"),
                            nullable=False, default=BookingChannel.WALK_IN)
    status         = Column(Enum(AppointmentStatus, name="appointment_status_enum"),
                            nullable=False, default=AppointmentStatus.BOOKED)

    # Step 7 — deposit
    deposit_amount  = Column(Numeric(10, 2), nullable=False, default=0)
    deposit_paid    = Column(Boolean, nullable=False, default=False)
    deposit_paid_at = Column(DateTime(timezone=True), nullable=True)

    # P2-10 — reminder idempotency flags
    # Set to True once a reminder has been sent so Celery never fires twice,
    # even across Redis restarts or rapid beat runs every 10 min.
    reminder_24h_sent = Column(Boolean, nullable=False, default=False, server_default="false")
    reminder_2h_sent  = Column(Boolean, nullable=False, default=False, server_default="false")

    # P2-12 — service prep instructions snapshot
    # Copied from Service.preparation_notes at booking time so the customer
    # always sees what was relevant when they booked.
    prep_instructions = Column(Text, nullable=True)

    # P2-13: aftercare snapshot — copied from Service.aftercare_notes at booking
    aftercare_notes   = Column(Text, nullable=True)

    # Audit trail
    notes                    = Column(Text)
    arrival_notes            = Column(Text)
    checked_in_at            = Column(DateTime(timezone=True), nullable=True)
    checked_in_by            = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"),
                                      nullable=True)
    consultation_started_at  = Column(DateTime(timezone=True), nullable=True)
    consultation_started_by  = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"),
                                      nullable=True)
    cancellation_reason      = Column(Text)
    rescheduled_from         = Column(UUID(as_uuid=True), ForeignKey("appointments.id"),
                                      nullable=True)

    # Relationships
    branch    = relationship("Branch",   back_populates="appointments")
    patient   = relationship("Patient",  back_populates="appointments")
    doctor    = relationship("User",     back_populates="appointments_handled",
                             foreign_keys=[doctor_id])
    room      = relationship("Room",      back_populates="appointments")      # Step 7
    equipment = relationship("Equipment", back_populates="appointments")      # Step 7
    service   = relationship("Service",   foreign_keys=[service_id], lazy="selectin")  # S19

    checked_in_by_user              = relationship("User", foreign_keys=[checked_in_by])
    consultation_started_by_user    = relationship("User", foreign_keys=[consultation_started_by])
    original                        = relationship("Appointment",
                                                   remote_side="Appointment.id",
                                                   foreign_keys=[rescheduled_from])

    clinical_note   = relationship("ClinicalNote",  back_populates="appointment", uselist=False)
    dental_sittings = relationship("DentalSitting",  back_populates="appointment", lazy="dynamic")
    invoice_items   = relationship("InvoiceItem",    back_populates="appointment", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<Appointment {self.id} [{self.status}] {self.appointment_date}>"
