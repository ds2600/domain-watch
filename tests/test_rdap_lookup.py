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
