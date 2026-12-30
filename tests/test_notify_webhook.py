import json
from unittest import mock

from domain_expiry_watch import notify


def test_empty_everything_produces_no_message():
    assert notify.build_message([], [], [], []) == ""


def test_all_rows_and_failures_as_plain_lines():
    msg = notify.build_message(
        expiring_soon=[("soon.com", 5, "2026-01-10")],
        already_expired=[("gone.com", -3, "2026-01-01")],
        on_hold=[("held.com", "client hold", "2026-12-30")],
        failed=[("broken.zzz", "unsupported TLD: .zzz")],
    )
    # No fixed-width/code-block formatting -- breaks on mobile Chat.
    assert "```" not in msg
    assert "*gone.com*: EXPIRED — 2026-01-01" in msg
    assert "*held.com*: EXPIRED (client hold) — 2026-12-30" in msg
    assert "*soon.com*: EXPIRING (5d) — 2026-01-10" in msg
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


def test_only_failures_no_rows():
    msg = notify.build_message(expiring_soon=[], already_expired=[], on_hold=[], failed=[("broken.zzz", "boom")])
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
