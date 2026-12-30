from unittest import mock

from domain_expiry_watch import rdap
from conftest import SAMPLE_BOOTSTRAP, sample_rdap_response


def test_happy_path(make_response):
    resp = sample_rdap_response(["2026-06-15T00:00:00Z"])
    with mock.patch("urllib.request.urlopen", return_value=make_response(200, resp)):
        result = rdap.lookup_domain("example.com", SAMPLE_BOOTSTRAP_MAP())

    assert result.error is None
    assert result.expires_at.year == 2026
    assert result.expires_at.month == 6
    assert result.expires_at.day == 15


def test_multiple_expiration_events_picks_max(make_response):
    resp = sample_rdap_response(["2026-01-01T00:00:00Z", "2026-06-15T00:00:00Z"])
    with mock.patch("urllib.request.urlopen", return_value=make_response(200, resp)):
        result = rdap.lookup_domain("example.com", SAMPLE_BOOTSTRAP_MAP())

    assert result.error is None
    assert result.expires_at.month == 6


def test_missing_events_key(make_response):
    resp = {"objectClassName": "domain", "ldhName": "example.com"}
    with mock.patch("urllib.request.urlopen", return_value=make_response(200, resp)):
        result = rdap.lookup_domain("example.com", SAMPLE_BOOTSTRAP_MAP())

    assert result.error == "no expiration event in RDAP response"


def test_no_expiration_action_present(make_response):
    resp = {"events": [{"eventAction": "registration", "eventDate": "2020-01-01T00:00:00Z"}]}
    with mock.patch("urllib.request.urlopen", return_value=make_response(200, resp)):
        result = rdap.lookup_domain("example.com", SAMPLE_BOOTSTRAP_MAP())

    assert result.error == "no expiration event in RDAP response"


def test_unsupported_tld():
    result = rdap.lookup_domain("example.zzz", SAMPLE_BOOTSTRAP_MAP())
    assert "unsupported TLD" in result.error


def test_404_not_found(make_response):
    with mock.patch("urllib.request.urlopen", return_value=make_response(404, {})):
        result = rdap.lookup_domain("example.com", SAMPLE_BOOTSTRAP_MAP())
    assert result.error == "domain not found in RDAP"


def test_429_rate_limited(make_response):
    with mock.patch("urllib.request.urlopen", return_value=make_response(429, {})):
        result = rdap.lookup_domain("example.com", SAMPLE_BOOTSTRAP_MAP())
    assert "rate-limited" in result.error


def test_malformed_json(make_response):
    with mock.patch("urllib.request.urlopen", return_value=make_response(200, raw_body=b"not json")):
        result = rdap.lookup_domain("example.com", SAMPLE_BOOTSTRAP_MAP())
    assert "malformed JSON" in result.error


def test_status_captured_and_normal_status_not_at_risk(make_response):
    resp = sample_rdap_response(["2026-06-15T00:00:00Z"], status=["active"])
    with mock.patch("urllib.request.urlopen", return_value=make_response(200, resp)):
        result = rdap.lookup_domain("example.com", SAMPLE_BOOTSTRAP_MAP())

    assert result.status == ["active"]
    assert result.at_risk_statuses == []


def test_client_hold_flagged_as_at_risk(make_response):
    # This is the real-world quirk that motivated this check: a registry can
    # auto-renew a .com domain at expiration (pushing the listed expiration a
    # full year out) while the registrar places it on "client hold" for
    # non-payment -- so the domain can be in active trouble *right now* while
    # its expiration date alone says there's a year of runway left.
    resp = sample_rdap_response(["2027-12-29T20:41:11Z"], status=["client hold"])
    with mock.patch("urllib.request.urlopen", return_value=make_response(200, resp)):
        result = rdap.lookup_domain("example.com", SAMPLE_BOOTSTRAP_MAP())

    assert result.error is None
    assert result.at_risk_statuses == ["client hold"]


def test_multiple_statuses_only_at_risk_ones_surfaced(make_response):
    resp = sample_rdap_response(["2026-06-15T00:00:00Z"], status=["client transfer prohibited", "server hold"])
    with mock.patch("urllib.request.urlopen", return_value=make_response(200, resp)):
        result = rdap.lookup_domain("example.com", SAMPLE_BOOTSTRAP_MAP())

    assert result.at_risk_statuses == ["server hold"]


def test_renew_prohibited_bundle_is_not_at_risk(make_response):
    # Regression: verified live against metrocast.com/.net, both locked since
    # 2023 with exactly this four-status bundle and perfectly healthy --
    # client/serverRenewProhibited is a routine anti-hijacking lock, not a
    # sign of trouble, and must never be flagged on its own.
    resp = sample_rdap_response(
        ["2028-02-01T05:00:00Z"],
        status=[
            "client delete prohibited",
            "client renew prohibited",
            "client transfer prohibited",
            "client update prohibited",
        ],
    )
    with mock.patch("urllib.request.urlopen", return_value=make_response(200, resp)):
        result = rdap.lookup_domain("example.com", SAMPLE_BOOTSTRAP_MAP())

    assert result.at_risk_statuses == []


def test_last_changed_captured_for_at_risk_domain(make_response):
    resp = sample_rdap_response(
        ["2027-12-29T20:41:11Z"], status=["client hold"], last_changed="2026-12-30T08:38:30Z"
    )
    with mock.patch("urllib.request.urlopen", return_value=make_response(200, resp)):
        result = rdap.lookup_domain("example.com", SAMPLE_BOOTSTRAP_MAP())

    assert result.last_changed is not None
    assert result.last_changed.year == 2026
    assert result.last_changed.month == 12
    assert result.last_changed.day == 30


def test_last_changed_absent_when_not_in_response(make_response):
    resp = sample_rdap_response(["2026-06-15T00:00:00Z"])
    with mock.patch("urllib.request.urlopen", return_value=make_response(200, resp)):
        result = rdap.lookup_domain("example.com", SAMPLE_BOOTSTRAP_MAP())

    assert result.last_changed is None


def test_retry_then_succeed(make_response):
    resp = sample_rdap_response(["2026-06-15T00:00:00Z"])
    good = make_response(200, resp)
    with mock.patch("urllib.request.urlopen", side_effect=[OSError("transient"), good]):
        with mock.patch("time.sleep"):
            result = rdap.lookup_domain("example.com", SAMPLE_BOOTSTRAP_MAP())
    assert result.error is None


def SAMPLE_BOOTSTRAP_MAP():
    out = {}
    for tlds, urls in SAMPLE_BOOTSTRAP["services"]:
        for t in tlds:
            out[t] = urls
    return out
