"""Timestamps as the database stores them: UTC, without an offset."""

from datetime import UTC, datetime


def utc_now() -> datetime:
    """The current time in the naive form that DateTime columns return."""
    return datetime.now(UTC).replace(tzinfo=None)


def to_iso_utc(value: datetime) -> str:
    """Format a stored timestamp with the offset the database dropped."""
    return value.isoformat() + "Z"
