import json
import logging
import os
from datetime import datetime, timedelta, timezone
from unittest import mock

from domain_expiry_watch import __version__, cli, rdap
from domain_expiry_watch.ssl_check import SSLResult
from conftest import SAMPLE_BOOTSTRAP


def _write_project(tmp_path):
    (tmp_path / ".env").write_text("CHAT_WEBHOOK_URL=https://chat.googleapis.com/fake\n")
    (tmp_path / "domains.txt").write_text("ok.com\n")
    os.makedirs(tmp_path / "data", exist_ok=True)
    os.makedirs(tmp_path / "logs", exist_ok=True)
    with open(tmp_path / "data" / "rdap_bootstrap_cache.json", "w") as f:
        json.dump(SAMPLE_BOOTSTRAP, f)


def _fake_lookup(domain, bootstrap, timeout=10.0):
    return rdap.DomainResult(domain, expires_at=datetime.now(timezone.utc) + timedelta(days=400))


def _no_https(domain, timeout=10.0):
    return SSLResult(domain, no_https=True)


def test_version_line_logged_first(tmp_path):
    _write_project(tmp_path)
    with mock.patch("domain_expiry_watch.cli._project_root", return_value=str(tmp_path)):
        with mock.patch("domain_expiry_watch.cli.lookup_domain", side_effect=_fake_lookup):
            with mock.patch("domain_expiry_watch.cli.check_ssl", side_effect=_no_https):
                with mock.patch("domain_expiry_watch.cli.send_webhook"):
                    cli.main(["--quiet"])

    log_path = tmp_path / "logs" / "domain_expiry_watch.log"
    first_line = log_path.read_text().splitlines()[0]
    assert f"domain-expiry-watch v{__version__}" in first_line


def test_quiet_flag_suppresses_console_handler(tmp_path):
    _write_project(tmp_path)
    with mock.patch("domain_expiry_watch.cli._project_root", return_value=str(tmp_path)):
        with mock.patch("domain_expiry_watch.cli.lookup_domain", side_effect=_fake_lookup):
            with mock.patch("domain_expiry_watch.cli.check_ssl", side_effect=_no_https):
                with mock.patch("domain_expiry_watch.cli.send_webhook"):
                    cli.main(["--quiet"])

    logger = logging.getLogger("domain_expiry_watch")
    assert len(logger.handlers) == 1  # file handler only, no console handler


def test_verbose_flags_raise_handler_levels(tmp_path):
    _write_project(tmp_path)
    with mock.patch("domain_expiry_watch.cli._project_root", return_value=str(tmp_path)):
        with mock.patch("domain_expiry_watch.cli.lookup_domain", side_effect=_fake_lookup):
            with mock.patch("domain_expiry_watch.cli.check_ssl", side_effect=_no_https):
                with mock.patch("domain_expiry_watch.cli.send_webhook"):
                    cli.main(["-vv"])

    logger = logging.getLogger("domain_expiry_watch")
    levels = sorted(h.level for h in logger.handlers)
    assert levels == [logging.DEBUG, logging.DEBUG]


def test_missing_webhook_url_fails_fast(tmp_path):
    (tmp_path / ".env").write_text("CHAT_WEBHOOK_URL=\n")
    (tmp_path / "domains.txt").write_text("ok.com\n")
    os.makedirs(tmp_path / "data", exist_ok=True)
    os.makedirs(tmp_path / "logs", exist_ok=True)

    with mock.patch("domain_expiry_watch.cli._project_root", return_value=str(tmp_path)):
        exit_code = cli.main(["--quiet"])

    assert exit_code == 1
