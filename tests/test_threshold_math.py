from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from domain_expiry_watch import threshold

NY = ZoneInfo("America/New_York")


def test_exactly_threshold_days_is_expiring_soon():
    today = date(2026, 1, 1)
    expires = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)  # 14 days out
    days = threshold.days_remaining(expires, today, NY)
    assert days == 14
    assert threshold.classify(days, 14) == threshold.EXPIRING_SOON


def test_threshold_plus_one_day_is_ok():
    today = date(2026, 1, 1)
    expires = datetime(2026, 1, 16, 12, 0, tzinfo=timezone.utc)  # 15 days out
    days = threshold.days_remaining(expires, today, NY)
    assert days == 15
    assert threshold.classify(days, 14) == threshold.OK


def test_zero_days_is_expiring_soon_not_expired():
    today = date(2026, 1, 1)
    expires = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    days = threshold.days_remaining(expires, today, NY)
    assert days == 0
    assert threshold.classify(days, 14) == threshold.EXPIRING_SOON


def test_negative_one_day_is_already_expired():
    today = date(2026, 1, 2)
    expires = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    days = threshold.days_remaining(expires, today, NY)
    assert days == -1
    assert threshold.classify(days, 14) == threshold.ALREADY_EXPIRED


def test_dst_spring_forward_boundary():
    # DST starts 2026-03-08 in America/New_York (2am -> 3am).
    today = date(2026, 3, 1)
    expires = datetime(2026, 3, 15, 6, 0, tzinfo=timezone.utc)  # straddles the DST change
    days = threshold.days_remaining(expires, today, NY)
    assert days == 14  # clean calendar-day count, not skewed by the 1-hour gap


def test_dst_fall_back_boundary():
    # DST ends 2026-11-01 in America/New_York (2am -> 1am).
    today = date(2026, 10, 25)
    expires = datetime(2026, 11, 8, 6, 0, tzinfo=timezone.utc)
    days = threshold.days_remaining(expires, today, NY)
    assert days == 14
