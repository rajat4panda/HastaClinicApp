"""HASTA — Shared Pydantic schemas used across all modules."""
from __future__ import annotations

import math
from typing import Generic, List, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class HastaBase(BaseModel):
    """Base config for all HASTA schemas."""
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PagedResponse(HastaBase, Generic[T]):
    """Standard paginated list response wrapper."""
    items: List[T]
    total: int
    page: int
    size: int
    pages: int

    @classmethod
    def build(cls, items: list, total: int, page: int, size: int) -> "PagedResponse":
        pages = math.ceil(total / size) if size > 0 else 0
        return cls(items=items, total=total, page=page, size=size, pages=pages)


class MessageResponse(HastaBase):
    """Generic success message."""
    message: str


class ErrorResponse(HastaBase):
    """Standard error response body."""
    detail: str
    code: str | None = None
