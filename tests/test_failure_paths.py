import json
import os
from datetime import datetime, timedelta, timezone
from unittest import mock

from domain_expiry_watch import cli, rdap
from domain_expiry_watch.ssl_check import SSLResult
from conftest import SAMPLE_BOOTSTRAP


def _no_https(domain, timeout=10.0):
    return SSLResult(domain, no_https=True)


def _write_project(tmp_path, domains_text, webhook_url="https://chat.googleapis.com/fake"):
    (tmp_path / ".env").write_text(f"CHAT_WEBHOOK_URL={webhook_url}\nWARNING_THRESHOLD_DAYS=14\n")
    (tmp_path / "domains.txt").write_text(domains_text)
    os.makedirs(tmp_path / "data", exist_ok=True)
    os.makedirs(tmp_path / "logs", exist_ok=True)
    with open(tmp_path / "data" / "rdap_bootstrap_cache.json", "w") as f:
        json.dump(SAMPLE_BOOTSTRAP, f)


def _rdap_response_for(domain, days_from_now):
    expires = datetime.now(timezone.utc) + timedelta(days=days_from_now)
    return {
        "events": [{"eventAction": "expiration", "eventDate": expires.isoformat().replace("+00:00", "Z")}]
    }


def test_mixed_run_produces_all_sections_and_skips_ignored(tmp_path, caplog):
    _write_project(
        tmp_path,
        "ok.com\n"
        "soon.com\n"
        "gone.com\n"
        "held.com\n"
        "broken.zzz\n"
        "paused.com /ignore\n",
    )

    def fake_lookup(domain, bootstrap, timeout=10.0):
        if domain == "ok.com":
            return rdap.DomainResult(domain, expires_at=datetime.now(timezone.utc) + timedelta(days=400))
        if domain == "soon.com":
            return rdap.DomainResult(domain, expires_at=datetime.now(timezone.utc) + timedelta(days=5))
        if domain == "gone.com":
            return rdap.DomainResult(domain, expires_at=datetime.now(timezone.utc) - timedelta(days=3))
        if domain == "held.com":
            # Listed expiration looks fine (a year out), but status says otherwise.
            return rdap.DomainResult(
                domain,
                expires_at=datetime.now(timezone.utc) + timedelta(days=365),
                status=["client hold"],
            )
        if domain == "broken.zzz":
            return rdap.DomainResult(domain, error="unsupported TLD: .zzz")
        raise AssertionError(f"should not look up ignored domain {domain}")

    with mock.patch("domain_expiry_watch.cli._project_root", return_value=str(tmp_path)):
        with mock.patch("domain_expiry_watch.cli.lookup_domain", side_effect=fake_lookup):
            with mock.patch("domain_expiry_watch.cli.check_ssl", side_effect=_no_https):
                with mock.patch("domain_expiry_watch.cli.send_webhook", return_value=True) as sent:
                    with mock.patch("time.sleep"):
                        exit_code = cli.main([])

    assert exit_code == 1  # nonzero because broken.zzz failed
    message = sent.call_args[0][1]
    assert "soon.com" in message
    assert "gone.com" in message
    assert "held.com" in message
    assert "HOLD" in message
    assert "broken.zzz" in message
    assert "paused.com" not in message


def test_ignore_domain_and_ignore_ssl_flags_are_independent(tmp_path):
    _write_project(
        tmp_path,
        "domain-only.com /ignore-domain\n"
        "ssl-only.com /ignore-ssl\n",
    )

    lookup_calls = []
    ssl_calls = []

    def fake_lookup(domain, bootstrap, timeout=10.0):
        lookup_calls.append(domain)
        # Expiring soon, well within WARNING_THRESHOLD_DAYS=14.
        return rdap.DomainResult(domain, expires_at=datetime.now(timezone.utc) + timedelta(days=5))

    def fake_ssl(domain, timeout=10.0):
        ssl_calls.append(domain)
        return SSLResult(domain, expires_at=datetime.now(timezone.utc) + timedelta(days=5))

    with mock.patch("domain_expiry_watch.cli._project_root", return_value=str(tmp_path)):
        with mock.patch("domain_expiry_watch.cli.lookup_domain", side_effect=fake_lookup):
            with mock.patch("domain_expiry_watch.cli.check_ssl", side_effect=fake_ssl):
                with mock.patch("domain_expiry_watch.cli.send_webhook", return_value=True) as sent:
                    cli.main([])

    # /ignore-domain: no RDAP lookup, but SSL still checked.
    assert "domain-only.com" not in lookup_calls
    assert "domain-only.com" in ssl_calls
    # /ignore-ssl: RDAP still checked, but no SSL check.
    assert "ssl-only.com" in lookup_calls
    assert "ssl-only.com" not in ssl_calls

    message = sent.call_args[0][1]
    assert "domain-only.com" in message and "SSL SOON (5d)" in message
    assert "ssl-only.com" in message and "SOON (5d)" in message


def test_global_ignore_ssl_checks_overrides_every_domain(tmp_path):
    # A domain with no per-line flag at all should still skip SSL entirely
    # when IGNORE_SSL_CHECKS is set globally in .env.
    (tmp_path / ".env").write_text(
        "CHAT_WEBHOOK_URL=https://chat.googleapis.com/fake\n"
        "WARNING_THRESHOLD_DAYS=14\n"
        "IGNORE_SSL_CHECKS=true\n"
    )
    (tmp_path / "domains.txt").write_text("plain.com\n")
    os.makedirs(tmp_path / "data", exist_ok=True)
    os.makedirs(tmp_path / "logs", exist_ok=True)
    with open(tmp_path / "data" / "rdap_bootstrap_cache.json", "w") as f:
        json.dump(SAMPLE_BOOTSTRAP, f)

    def fake_lookup(domain, bootstrap, timeout=10.0):
        return rdap.DomainResult(domain, expires_at=datetime.now(timezone.utc) + timedelta(days=5))

    with mock.patch("domain_expiry_watch.cli._project_root", return_value=str(tmp_path)):
        with mock.patch("domain_expiry_watch.cli.lookup_domain", side_effect=fake_lookup):
            with mock.patch("domain_expiry_watch.cli.check_ssl") as ssl_mock:
                with mock.patch("domain_expiry_watch.cli.send_webhook", return_value=True) as sent:
                    cli.main([])

    ssl_mock.assert_not_called()
    assert "SOON (5d)" in sent.call_args[0][1]


def test_clean_run_exit_code_zero(tmp_path):
    _write_project(tmp_path, "ok.com\n")

    def fake_lookup(domain, bootstrap, timeout=10.0):
        return rdap.DomainResult(domain, expires_at=datetime.now(timezone.utc) + timedelta(days=400))

    with mock.patch("domain_expiry_watch.cli._project_root", return_value=str(tmp_path)):
        with mock.patch("domain_expiry_watch.cli.lookup_domain", side_effect=fake_lookup):
            with mock.patch("domain_expiry_watch.cli.check_ssl", side_effect=_no_https):
                with mock.patch("domain_expiry_watch.cli.send_webhook") as sent:
                    exit_code = cli.main([])

    assert exit_code == 0
    sent.assert_not_called()  # nothing to report


def test_ssl_expiring_soon_surfaced_but_ssl_failures_stay_silent(tmp_path):
    # Any SSL check failure -- timeout, verification failure, whatever --
    # must never appear in the Chat message or affect the exit code. Only
    # a cert that was actually readable gets evaluated/reported.
    _write_project(tmp_path, "cert-soon.com\ntimeout.com\nmismatch.com\n")

    def fake_lookup(domain, bootstrap, timeout=10.0):
        return rdap.DomainResult(domain, expires_at=datetime.now(timezone.utc) + timedelta(days=400))

    def fake_ssl(domain, timeout=10.0):
        if domain == "cert-soon.com":
            return SSLResult(domain, expires_at=datetime.now(timezone.utc) + timedelta(days=5))
        if domain == "timeout.com":
            return SSLResult(domain, error="connection timed out")
        return SSLResult(domain, error="certificate verification failed: Hostname mismatch")

    with mock.patch("domain_expiry_watch.cli._project_root", return_value=str(tmp_path)):
        with mock.patch("domain_expiry_watch.cli.lookup_domain", side_effect=fake_lookup):
            with mock.patch("domain_expiry_watch.cli.check_ssl", side_effect=fake_ssl):
                with mock.patch("domain_expiry_watch.cli.send_webhook", return_value=True) as sent:
                    exit_code = cli.main([])

    assert exit_code == 0  # SSL failures never make the run "fail"
    message = sent.call_args[0][1]
    assert "cert-soon.com" in message and "SSL SOON (5d)" in message
    assert "Could not check" not in message
    assert "timeout.com" not in message
    assert "mismatch.com" not in message
    assert "Hostname mismatch" not in message


def test_bootstrap_unavailable_no_cache_sends_best_effort_notice(tmp_path, caplog):
    (tmp_path / ".env").write_text("CHAT_WEBHOOK_URL=https://chat.googleapis.com/fake\n")
    (tmp_path / "domains.txt").write_text("ok.com\n")
    os.makedirs(tmp_path / "data", exist_ok=True)
    os.makedirs(tmp_path / "logs", exist_ok=True)

    with mock.patch("domain_expiry_watch.cli._project_root", return_value=str(tmp_path)):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("down")):
            with mock.patch("domain_expiry_watch.cli.send_webhook", return_value=True) as sent:
                with mock.patch("time.sleep"):
                    with caplog.at_level("CRITICAL", logger="domain_expiry_watch"):
                        exit_code = cli.main([])

    assert exit_code == 1
    assert any("bootstrap" in r.message.lower() for r in caplog.records)
    sent.assert_called_once()
