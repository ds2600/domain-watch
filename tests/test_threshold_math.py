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


def test_minus_one_year_real_world_case():
    # breeze-line.com: registry lists expiration 2027-12-29T20:41:11Z after
    # an unpaid auto-renewal, but it actually lapsed on 2026-12-29.
    listed = datetime(2027, 12, 29, 20, 41, 11, tzinfo=timezone.utc)
    lapsed = threshold.minus_one_year(listed)
    assert lapsed == datetime(2026, 12, 29, 20, 41, 11, tzinfo=timezone.utc)


def test_minus_one_year_leap_day_lands_on_feb_28():
    listed = datetime(2028, 2, 29, 12, 0, tzinfo=timezone.utc)  # 2028 is a leap year
    lapsed = threshold.minus_one_year(listed)
    assert lapsed == datetime(2027, 2, 28, 12, 0, tzinfo=timezone.utc)  # 2027 is not
