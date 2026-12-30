import json
from unittest import mock

from domain_expiry_watch import notify


def test_empty_everything_produces_no_message():
    assert notify.build_message([], [], [], []) == ""


def test_table_contains_all_rows_and_failures():
    msg = notify.build_message(
        expiring_soon=[("soon.com", 5, "2026-01-10")],
        already_expired=[("gone.com", -3, "2026-01-01")],
        on_hold=[("held.com", "client hold", "2027-12-29")],
        failed=[("broken.zzz", "unsupported TLD: .zzz")],
    )
    assert "```" in msg  # rendered as a monospace table
    assert "Domain" in msg and "Status" in msg and "Expiration" in msg
    assert "gone.com" in msg and "EXPIRED" in msg
    assert "held.com" in msg and "EXPIRED (client hold)" in msg
    assert "soon.com" in msg and "EXPIRING (5d)" in msg
    assert "Could not check: broken.zzz (unsupported TLD: .zzz)" in msg
    # Urgency ordering: already-expired, then on-hold, then merely-expiring-soon
    assert msg.index("gone.com") < msg.index("held.com") < msg.index("soon.com")
    # No hedging commentary about the listed date
    assert "may not reflect reality" not in msg


def test_single_row_no_failures_no_could_not_check_line():
    msg = notify.build_message(
        expiring_soon=[("soon.com", 1, "2026-01-02")], already_expired=[], on_hold=[], failed=[]
    )
    assert "EXPIRING (1d)" in msg
    assert "Could not check" not in msg


def test_only_failures_no_table():
    msg = notify.build_message(expiring_soon=[], already_expired=[], on_hold=[], failed=[("broken.zzz", "boom")])
    assert "```" not in msg
    assert "Could not check: broken.zzz (boom)" in msg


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
