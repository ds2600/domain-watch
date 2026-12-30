import json
from unittest import mock

from domain_expiry_watch import notify
from domain_expiry_watch.notify import Row


def test_empty_everything_produces_no_message():
    assert notify.build_message([], []) == ""


def test_table_contains_all_rows_and_failures():
    rows = [
        Row("gone.com", "EXPIRED", "2026-01-01"),
        Row("held.com", "HOLD", "2026-12-30"),
        Row("soon.com", "SOON (5d)", "2026-01-10"),
        Row("cert.com", "SSL SOON (3d)", "2026-01-02"),
    ]
    failed = [("broken.zzz", "unsupported TLD: .zzz"), ("nocert.com (SSL)", "connection timed out")]
    msg = notify.build_message(rows, failed)

    assert "```" in msg
    assert "Domain" in msg and "Status" in msg and "Date" in msg
    assert "gone.com" in msg and "EXPIRED" in msg
    assert "held.com" in msg and "HOLD" in msg
    assert "soon.com" in msg and "SOON (5d)" in msg
    assert "cert.com" in msg and "SSL SOON (3d)" in msg
    assert "Could not check: broken.zzz (unsupported TLD: .zzz), nocert.com (SSL) (connection timed out)" in msg
    # Caller controls ordering -- table preserves row order as given.
    assert msg.index("gone.com") < msg.index("held.com") < msg.index("soon.com")
    # No hedging commentary about the listed date
    assert "may not reflect reality" not in msg


def test_single_row_no_failures_no_could_not_check_line():
    msg = notify.build_message([Row("soon.com", "SOON (1d)", "2026-01-02")], [])
    assert "SOON (1d)" in msg
    assert "Could not check" not in msg


def test_only_failures_no_table():
    msg = notify.build_message([], [("broken.zzz", "boom")])
    assert "```" not in msg
    assert msg == "Could not check: broken.zzz (boom)"


def test_send_webhook_success(make_response):
    with mock.patch("urllib.request.urlopen", return_value=make_response(200, {})) as mocked:
        ok = notify.send_webhook("https://chat.googleapis.com/fake", "hello")
    assert ok is True
    request = mocked.call_args[0][0]
    assert request.get_header("Content-type") == "application/json; charset=UTF-8"
    assert json.loads(request.data) == {"text": "hello"}


def test_send_webhook_non_2xx_logged_not_fatal(make_response, caplog):
    with mock.patch("urllib.request.urlopen", return_value=make_response(500, {})):
        with caplog.at_level("ERROR", logger="domain_expiry_watch"):
            ok = notify.send_webhook("https://chat.googleapis.com/fake", "hello")
    assert ok is False
    assert any("500" in r.message for r in caplog.records)
