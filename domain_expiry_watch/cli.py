"""Entry point: python3 -m domain_expiry_watch.cli"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from . import __version__
from .config import Config, load_config
from .logging_conf import setup_logging
from .notify import Row, build_message, send_webhook
from .rdap import BootstrapUnavailableError, load_bootstrap, lookup_domain
from .ssl_check import check_ssl
from .threshold import (
    ALREADY_EXPIRED,
    EXPIRING_SOON,
    classify,
    days_remaining as compute_days_remaining,
    minus_one_year,
)

INTER_DOMAIN_DELAY_SECONDS = 1.0
LIST_FIELD_LIMIT = 40


def _project_root() -> str:
    # domain_expiry_watch/cli.py -> domain_expiry_watch/ -> project root
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _effective_ignores(entry, config: Config) -> tuple:
    """(ignore_domain, ignore_ssl) after folding in the global .env switches."""
    return (
        entry.ignore_domain or config.ignore_domain_checks,
        entry.ignore_ssl or config.ignore_ssl_checks,
    )


def _truncate(s: str, limit: int = LIST_FIELD_LIMIT) -> str:
    return s if len(s) <= limit else s[: limit - 1] + "…"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Check watched domains' RDAP expiration and SSL certificate expiry, and notify Google Chat."
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="suppress console output (file log still written)")
    parser.add_argument("-v", "--verbose", action="count", default=0, help="increase verbosity (-v file debug, -vv console debug)")
    parser.add_argument(
        "--list", action="store_true",
        help="print every domain's current domain/SSL expiration as a table and exit -- does not send a Chat alert",
    )
    args = parser.parse_args(argv)

    root = _project_root()
    logger = setup_logging(os.path.join(root, "logs"), verbose=args.verbose, quiet=args.quiet)
    logger.info("domain-expiry-watch v%s", __version__)

    config = load_config(root)

    if args.list:
        return _run_list(config, root, logger)

    if not config.chat_webhook_url:
        logger.critical("CHAT_WEBHOOK_URL is not set in .env — cannot send notifications")
        return 1

    active_entries = []
    for entry in config.domains:
        if entry.parse_error:
            logger.warning("domains.txt line %d: %s (skipping)", entry.line_no, entry.parse_error)
            continue
        ignore_domain, ignore_ssl = _effective_ignores(entry, config)
        if ignore_domain and ignore_ssl:
            logger.debug("Skipping fully ignored domain: %s", entry.domain)
        else:
            active_entries.append(entry)

    cache_path = os.path.join(root, "data", "rdap_bootstrap_cache.json")
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    try:
        bootstrap = load_bootstrap(
            cache_path,
            cache_hours=config.rdap_bootstrap_cache_hours,
            timeout=config.rdap_timeout_seconds,
        )
    except BootstrapUnavailableError as exc:
        logger.critical("%s", exc)
        send_webhook(
            config.chat_webhook_url,
            "*Domain Expiry Watch*\n\nCheck skipped: the RDAP bootstrap registry could not be loaded "
            "(no network and no cached copy).",
        )
        return 1

    tz = ZoneInfo(config.timezone)
    today = datetime.now(tz).date()

    already_expired = []
    on_hold = []
    expiring_soon = []
    ssl_already_expired = []
    ssl_expiring_soon = []
    failed = []

    rdap_calls_made = 0
    for entry in active_entries:
        domain = entry.domain
        ignore_domain, ignore_ssl = _effective_ignores(entry, config)

        if ignore_domain:
            logger.debug("Skipping domain-expiry check for %s", domain)
        else:
            if rdap_calls_made > 0:
                time.sleep(INTER_DOMAIN_DELAY_SECONDS)
            rdap_calls_made += 1
            result = lookup_domain(domain, bootstrap, timeout=config.rdap_timeout_seconds)

            if result.error:
                logger.warning("Lookup failed for %s: %s", domain, result.error)
                failed.append((domain, result.error))
            else:
                days = compute_days_remaining(result.expires_at, today, tz)
                exp_str = result.expires_at.astimezone(tz).date().isoformat()
                bucket = classify(days, config.warning_threshold_days)
                risk_statuses = result.at_risk_statuses

                if risk_statuses:
                    # A registry can auto-renew a domain at expiration
                    # (pushing the listed date a year out) while the
                    # registrar holds it for non-payment. That's still
                    # expired in every way that matters, so it's reported
                    # as expired, not a softer bucket. The listed
                    # expiration date is the misleading part here --
                    # registries renew in whole-year increments, so
                    # subtracting exactly one year from it is a reliable
                    # estimate of when it actually lapsed. RDAP's "last
                    # changed" event is NOT used for this: it's just
                    # whenever the registry's database was last touched,
                    # which can lag the real expiration by a day or more.
                    lapsed_at = minus_one_year(result.expires_at)
                    status_date = lapsed_at.astimezone(tz).date().isoformat()
                    last_changed_str = (
                        result.last_changed.astimezone(tz).date().isoformat() if result.last_changed else "unknown"
                    )
                    logger.warning(
                        "%s is EXPIRED (status: %s; est. lapsed %s; registry lists %s; last changed %s)",
                        domain, ", ".join(risk_statuses), status_date, exp_str, last_changed_str,
                    )
                    on_hold.append(Row(domain, "HOLD", status_date))
                elif bucket == ALREADY_EXPIRED:
                    logger.info("%s already expired %d day(s) ago (%s)", domain, abs(days), exp_str)
                    already_expired.append(Row(domain, "EXPIRED", exp_str))
                elif bucket == EXPIRING_SOON:
                    logger.info("%s expires in %d day(s) (%s)", domain, days, exp_str)
                    expiring_soon.append(Row(domain, f"SOON ({days}d)", exp_str))
                else:
                    logger.info("%s OK, expires in %d day(s) (%s)", domain, days, exp_str)

        if ignore_ssl:
            logger.debug("Skipping SSL check for %s", domain)
        else:
            ssl_result = check_ssl(domain, timeout=config.rdap_timeout_seconds)
            if ssl_result.error or ssl_result.no_https:
                # Any SSL check failure -- no server there, DNS didn't
                # resolve, a timeout, a verification failure, anything --
                # is logged for troubleshooting but never surfaced to
                # Chat. Not every watched domain runs a verifiable HTTPS
                # site, and that's not a failure worth an alert; only a
                # cert we *could* read gets evaluated.
                logger.debug("SSL check skipped for %s: %s", domain, ssl_result.error or "no HTTPS service")
            else:
                ssl_days = compute_days_remaining(ssl_result.expires_at, today, tz)
                ssl_exp_str = ssl_result.expires_at.astimezone(tz).date().isoformat()
                ssl_bucket = classify(ssl_days, config.warning_threshold_days)

                if ssl_bucket == ALREADY_EXPIRED:
                    logger.info(
                        "%s SSL cert already expired %d day(s) ago (%s)", domain, abs(ssl_days), ssl_exp_str
                    )
                    ssl_already_expired.append(Row(domain, "SSL EXPIRED", ssl_exp_str))
                elif ssl_bucket == EXPIRING_SOON:
                    logger.info("%s SSL cert expires in %d day(s) (%s)", domain, ssl_days, ssl_exp_str)
                    ssl_expiring_soon.append(Row(domain, f"SSL SOON ({ssl_days}d)", ssl_exp_str))
                else:
                    logger.info("%s SSL cert OK, expires in %d day(s) (%s)", domain, ssl_days, ssl_exp_str)

    rows = already_expired + on_hold + ssl_already_expired + expiring_soon + ssl_expiring_soon
    message = build_message(rows, failed)
    if message:
        sent = send_webhook(config.chat_webhook_url, message)
        if sent:
            logger.info("Notification sent to Google Chat")
        else:
            logger.error("Failed to send notification to Google Chat")
    else:
        logger.info("No warnings or failures today — nothing to send")

    return 1 if failed else 0


def _run_list(config: Config, root: str, logger) -> int:
    """--list: print every domain's current expiration dates. Local inspection
    only -- never sends anything to Chat, and always exits 0."""
    cache_path = os.path.join(root, "data", "rdap_bootstrap_cache.json")
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    try:
        bootstrap = load_bootstrap(
            cache_path, cache_hours=config.rdap_bootstrap_cache_hours, timeout=config.rdap_timeout_seconds
        )
    except BootstrapUnavailableError as exc:
        logger.critical("%s", exc)
        print(f"Could not load RDAP bootstrap registry: {exc}", file=sys.stderr)
        return 1

    tz = ZoneInfo(config.timezone)
    rows = []
    rdap_calls_made = 0

    for entry in config.domains:
        domain = entry.domain
        if entry.parse_error:
            rows.append((domain, "PARSE ERROR", "PARSE ERROR"))
            continue

        ignore_domain, ignore_ssl = _effective_ignores(entry, config)

        if ignore_domain:
            domain_display = "ignored"
        else:
            if rdap_calls_made > 0:
                time.sleep(INTER_DOMAIN_DELAY_SECONDS)
            rdap_calls_made += 1
            result = lookup_domain(domain, bootstrap, timeout=config.rdap_timeout_seconds)
            if result.error:
                domain_display = _truncate(f"error: {result.error}")
            else:
                exp_str = result.expires_at.astimezone(tz).date().isoformat()
                if result.at_risk_statuses:
                    lapsed_str = minus_one_year(result.expires_at).astimezone(tz).date().isoformat()
                    domain_display = _truncate(f"{lapsed_str} ({', '.join(result.at_risk_statuses)})")
                else:
                    domain_display = exp_str

        if ignore_ssl:
            ssl_display = "ignored"
        else:
            ssl_result = check_ssl(domain, timeout=config.rdap_timeout_seconds)
            if ssl_result.no_https:
                ssl_display = "no HTTPS"
            elif ssl_result.error:
                ssl_display = _truncate(f"error: {ssl_result.error}")
            else:
                ssl_display = ssl_result.expires_at.astimezone(tz).date().isoformat()

        rows.append((domain, domain_display, ssl_display))

    _print_table(("Domain", "Domain Expires", "SSL Expires"), rows)
    return 0


def _print_table(headers: tuple, rows: list) -> None:
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def fmt(row):
        return " | ".join(str(row[i]).ljust(widths[i]) for i in range(len(headers)))

    print(fmt(headers))
    print("-+-".join("-" * w for w in widths))
    for row in rows:
        print(fmt(row))


if __name__ == "__main__":
    sys.exit(main())
