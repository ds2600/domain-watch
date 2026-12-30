"""Pure date-bucketing logic, kept separate from cli.py so it's directly testable."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

EXPIRING_SOON = "expiring_soon"
ALREADY_EXPIRED = "already_expired"
OK = "ok"


def days_remaining(expires_at: datetime, today: date, tz: ZoneInfo) -> int:
    """Calendar-day difference in the given timezone (DST-safe)."""
    expires_local_date = expires_at.astimezone(tz).date()
    return (expires_local_date - today).days


def classify(days: int, threshold_days: int) -> str:
    if days < 0:
        return ALREADY_EXPIRED
    if days <= threshold_days:
        return EXPIRING_SOON
    return OK
