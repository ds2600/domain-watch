"""Build the daily Google Chat message and send it via a webhook."""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

logger = logging.getLogger("domain_expiry_watch")


def _render_table(rows: list) -> str:
    """rows: list of (domain, status, expiration). Fixed-width columns in a
    code block so Chat renders it monospaced."""
    headers = ("Domain", "Status", "Expiration")
    widths = [max(len(headers[i]), *(len(r[i]) for r in rows)) for i in range(3)]

    def fmt(row):
        return "  ".join(str(row[i]).ljust(widths[i]) for i in range(3))

    lines = [fmt(headers), fmt(tuple("-" * w for w in widths))]
    lines.extend(fmt(r) for r in rows)
    return "```\n" + "\n".join(lines) + "\n```"


def build_message(expiring_soon: list, already_expired: list, on_hold: list, failed: list) -> str:
    """Each item in expiring_soon/already_expired is (domain, days_remaining, expires_at_str).
    Each item in on_hold is (domain, status_description, listed_expires_at_str) -- a registry
    status (e.g. client hold) means the domain is expired in every way that matters, regardless
    of what date RDAP currently lists.
    Each item in failed is (domain, error_message).
    Returns "" if there's nothing to report (caller should skip sending).
    """
    rows = []
    rows.extend((d, "EXPIRED", exp) for d, _days, exp in already_expired)
    rows.extend((d, f"EXPIRED ({status})", exp) for d, status, exp in on_hold)
    rows.extend((d, f"EXPIRING ({days}d)", exp) for d, days, exp in expiring_soon)

    if not rows and not failed:
        return ""

    parts = []
    if rows:
        parts.append(_render_table(rows))
    if failed:
        parts.append("Could not check: " + ", ".join(f"{d} ({err})" for d, err in failed))

    return "\n\n".join(parts)


def send_webhook(webhook_url: str, text: str, timeout: float = 10.0) -> bool:
    """Returns True on a successful (2xx) post, False otherwise. Never raises."""
    payload = json.dumps({"text": text}).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json; charset=UTF-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if 200 <= status < 300:
                return True
            logger.error("Google Chat webhook returned HTTP %s", status)
            return False
    except urllib.error.HTTPError as e:
        logger.error("Google Chat webhook returned HTTP %s: %s", e.code, e.reason)
        return False
    except (urllib.error.URLError, OSError) as e:
        logger.error("Failed to POST Google Chat webhook: %s", e)
        return False
