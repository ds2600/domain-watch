import json
from unittest import mock

from domain_expiry_watch import notify


def test_empty_everything_produces_no_message():
    assert notify.build_message([], [], [], []) == ""


def test_all_four_sections_present():
    msg = notify.build_message(
        expiring_soon=[("soon.com", 5, "2026-01-10")],
        already_expired=[("gone.com", -3, "2026-01-01")],
        on_hold=[("held.com", "client hold", "2027-12-29")],
        failed=[("broken.zzz", "unsupported TLD: .zzz")],
    )
    assert "Already expired" in msg
    assert "On hold" in msg
    assert "Expiring soon" in msg
    assert "Could not check" in msg
    assert "gone.com" in msg
    assert "held.com" in msg
    assert "client hold" in msg
    assert "soon.com" in msg
    assert "broken.zzz" in msg
    # Urgency ordering: already-expired, then on-hold, then merely-expiring-soon
    assert msg.index("Already expired") < msg.index("On hold")
    assert msg.index("On hold") < msg.index("Expiring soon")


def test_single_section_only():
    msg = notify.build_message(
        expiring_soon=[("soon.com", 1, "2026-01-02")], already_expired=[], on_hold=[], failed=[]
    )
    assert "Expiring soon" in msg
    assert "Already expired" not in msg
    assert "On hold" not in msg
    assert "Could not check" not in msg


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
