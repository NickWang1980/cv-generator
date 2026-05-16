from __future__ import annotations

from ulid import ULID


def new_id() -> str:
    """Return a new ULID as its canonical 26-character string."""
    return str(ULID())
