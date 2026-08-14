"""
HASTA — SQLAlchemy ORM Base.
All model imports are added here as migrations are built (Step 2+).
Importing this module is enough for Alembic autogenerate to discover all tables.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Common base for all HASTA ORM models."""

    # Timestamp columns shared by all tables
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    def __repr__(self) -> str:
        pk_cols = [c.name for c in self.__table__.primary_key.columns]
        pk_vals = {c: getattr(self, c, "?") for c in pk_cols}
        return f"<{self.__class__.__name__} {pk_vals}>"


# ── Model imports (populated as each step adds models) ────────────────────────
# Step 2 will add:
# from app.db._models.branch   import Branch      # noqa: F401
# from app.db._models.user     import User        # noqa: F401
# from app.db._models.patient  import Patient     # noqa: F401
# ... etc
