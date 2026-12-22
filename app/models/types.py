"""Small helpers shared by ORM models."""

from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import Enum


def utcnow() -> datetime:
    """Timestamps are set in Python (unique per row even inside one transaction, where
    Postgres now() returns the same value); server defaults cover raw SQL inserts."""
    return datetime.now(UTC)


def str_enum(enum_cls: type[StrEnum]) -> Enum:
    """Store enums as VARCHAR + CHECK constraint instead of a native Postgres ENUM type,
    so adding a value later is a simple migration."""
    return Enum(
        enum_cls,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )
