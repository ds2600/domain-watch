import socket
import ssl
from unittest import mock

from domain_expiry_watch import ssl_check


def test_happy_path():
    cert = {"notAfter": "Jun  1 00:00:00 2027 GMT"}
    with mock.patch("domain_expiry_watch.ssl_check._fetch_peer_cert", return_value=cert):
        result = ssl_check.check_ssl("example.com")

    assert result.error is None
    assert result.no_https is False
    assert result.expires_at.year == 2027
    assert result.expires_at.month == 6
    assert result.expires_at.day == 1


def test_connection_refused_is_no_https_not_an_error():
    with mock.patch(
        "domain_expiry_watch.ssl_check._fetch_peer_cert", side_effect=ConnectionRefusedError()
    ):
        result = ssl_check.check_ssl("example.com")

    assert result.no_https is True
    assert result.error is None


def test_dns_failure_is_no_https_not_an_error():
    with mock.patch(
        "domain_expiry_watch.ssl_check._fetch_peer_cert", side_effect=socket.gaierror("not found")
    ):
        result = ssl_check.check_ssl("example.com")

    assert result.no_https is True
    assert result.error is None


def test_timeout_is_reported_as_a_real_failure():
    with mock.patch("domain_expiry_watch.ssl_check._fetch_peer_cert", side_effect=socket.timeout()):
        result = ssl_check.check_ssl("example.com")

    assert result.no_https is False
    assert "timed out" in result.error


def test_cert_verification_failure_is_reported():
    exc = ssl.SSLCertVerificationError()
    exc.verify_message = "hostname mismatch"
    with mock.patch("domain_expiry_watch.ssl_check._fetch_peer_cert", side_effect=exc):
        result = ssl_check.check_ssl("example.com")

    assert result.no_https is False
    assert "hostname mismatch" in result.error


def test_missing_not_after_is_reported():
    with mock.patch("domain_expiry_watch.ssl_check._fetch_peer_cert", return_value={}):
        result = ssl_check.check_ssl("example.com")

    assert "notAfter" in result.error


def test_unparseable_not_after_is_reported():
    with mock.patch(
        "domain_expiry_watch.ssl_check._fetch_peer_cert", return_value={"notAfter": "garbage"}
    ):
        result = ssl_check.check_ssl("example.com")

    assert "could not parse" in result.error
