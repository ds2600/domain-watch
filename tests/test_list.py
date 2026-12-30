import json
import os
from datetime import datetime, timedelta, timezone
from unittest import mock

from domain_expiry_watch import cli, rdap
from domain_expiry_watch.ssl_check import SSLResult
from conftest import SAMPLE_BOOTSTRAP


def _write_project(tmp_path, domains_text):
    (tmp_path / ".env").write_text("CHAT_WEBHOOK_URL=https://chat.googleapis.com/fake\n")
    (tmp_path / "domains.txt").write_text(domains_text)
    os.makedirs(tmp_path / "data", exist_ok=True)
    os.makedirs(tmp_path / "logs", exist_ok=True)
    with open(tmp_path / "data" / "rdap_bootstrap_cache.json", "w") as f:
        json.dump(SAMPLE_BOOTSTRAP, f)


def test_list_prints_table_and_never_sends_webhook(tmp_path, capsys):
    _write_project(
        tmp_path,
        "good.com\n"
        "bad.zzz\n"
        "paused.com /ignore\n"
        "no-domain-check.com /ignore-domain\n",
    )

    def fake_lookup(domain, bootstrap, timeout=10.0):
        if domain == "bad.zzz":
            return rdap.DomainResult(domain, error="unsupported TLD: .zzz")
        return rdap.DomainResult(domain, expires_at=datetime.now(timezone.utc) + timedelta(days=100))

    def fake_ssl(domain, timeout=10.0):
        return SSLResult(domain, no_https=True)

    with mock.patch("domain_expiry_watch.cli._project_root", return_value=str(tmp_path)):
        with mock.patch("domain_expiry_watch.cli.lookup_domain", side_effect=fake_lookup):
            with mock.patch("domain_expiry_watch.cli.check_ssl", side_effect=fake_ssl):
                with mock.patch("domain_expiry_watch.cli.send_webhook") as sent:
                    exit_code = cli.main(["--list"])

    sent.assert_not_called()
    assert exit_code == 0

    out = capsys.readouterr().out
    assert "Domain" in out and "Domain Expires" in out and "SSL Expires" in out
    assert "good.com" in out
    assert "bad.zzz" in out and "unsupported TLD" in out
    assert "paused.com" in out
    assert "no-domain-check.com" in out

    # paused.com: both columns "ignored"
    paused_line = next(line for line in out.splitlines() if line.startswith("paused.com"))
    assert paused_line.count("ignored") == 2

    # no-domain-check.com: domain column ignored, SSL column still evaluated (no HTTPS here)
    partial_line = next(line for line in out.splitlines() if line.startswith("no-domain-check.com"))
    assert "ignored" in partial_line
    assert "no HTTPS" in partial_line


def test_list_respects_global_ignore_flags(tmp_path, capsys):
    (tmp_path / ".env").write_text(
        "CHAT_WEBHOOK_URL=https://chat.googleapis.com/fake\nIGNORE_SSL_CHECKS=true\n"
    )
    (tmp_path / "domains.txt").write_text("plain.com\n")
    os.makedirs(tmp_path / "data", exist_ok=True)
    os.makedirs(tmp_path / "logs", exist_ok=True)
    with open(tmp_path / "data" / "rdap_bootstrap_cache.json", "w") as f:
        json.dump(SAMPLE_BOOTSTRAP, f)

    def fake_lookup(domain, bootstrap, timeout=10.0):
        return rdap.DomainResult(domain, expires_at=datetime.now(timezone.utc) + timedelta(days=100))

    with mock.patch("domain_expiry_watch.cli._project_root", return_value=str(tmp_path)):
        with mock.patch("domain_expiry_watch.cli.lookup_domain", side_effect=fake_lookup):
            with mock.patch("domain_expiry_watch.cli.check_ssl") as ssl_mock:
                cli.main(["--list"])

    ssl_mock.assert_not_called()
    out = capsys.readouterr().out
    line = next(line for line in out.splitlines() if line.startswith("plain.com"))
    assert "ignored" in line


def test_list_does_not_require_webhook_url(tmp_path, capsys):
    (tmp_path / "domains.txt").write_text("plain.com\n")
    os.makedirs(tmp_path / "data", exist_ok=True)
    os.makedirs(tmp_path / "logs", exist_ok=True)
    with open(tmp_path / "data" / "rdap_bootstrap_cache.json", "w") as f:
        json.dump(SAMPLE_BOOTSTRAP, f)

    def fake_lookup(domain, bootstrap, timeout=10.0):
        return rdap.DomainResult(domain, expires_at=datetime.now(timezone.utc) + timedelta(days=100))

    def fake_ssl(domain, timeout=10.0):
        return SSLResult(domain, no_https=True)

    with mock.patch("domain_expiry_watch.cli._project_root", return_value=str(tmp_path)):
        with mock.patch("domain_expiry_watch.cli.lookup_domain", side_effect=fake_lookup):
            with mock.patch("domain_expiry_watch.cli.check_ssl", side_effect=fake_ssl):
                exit_code = cli.main(["--list"])

    assert exit_code == 0
