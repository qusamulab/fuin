"""Translate failed writes into HTTP responses."""

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import HTTPException


@contextmanager
def conflict_on(*errors: type[Exception], detail: str) -> Iterator[None]:
    """Answer 409 when a concurrent change makes the enclosed write fail."""
    try:
        yield
    except errors as exc:
        raise HTTPException(status_code=409, detail=detail) from exc
