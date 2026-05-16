from __future__ import annotations

from datetime import UTC, datetime


def utc_now_iso() -> str:
    """Return the current UTC time as an ISO 8601 string with offset."""
    return datetime.now(UTC).isoformat()


def parse_iso(s: str) -> datetime:
    """Parse an ISO 8601 timestamp.

    Accepts both the trailing-Z RFC 3339 form (``2025-01-02T03:04:05Z``)
    and ``datetime.fromisoformat``'s native offset form.
    """
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    return datetime.fromisoformat(s)
