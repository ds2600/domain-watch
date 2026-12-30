"""Build the daily Google Chat message and send it via a webhook."""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

logger = logging.getLogger("domain_expiry_watch")


def build_message(expiring_soon: list, already_expired: list, on_hold: list, failed: list) -> str:
    """Each item in expiring_soon/already_expired is (domain, days_remaining, expires_at_str).
    Each item in on_hold is (domain, status_description, listed_expires_at_str) -- flagged because
    its RDAP status (e.g. client hold) means it may already be in trouble regardless of that date.
    Each item in failed is (domain, error_message).
    Returns "" if there's nothing to report (caller should skip sending).
    """
    if not expiring_soon and not already_expired and not on_hold and not failed:
        return ""

    sections = []

    if already_expired:
        lines = [f"- *{d}* expired {abs(days)} day(s) ago (on {exp})" for d, days, exp in already_expired]
        sections.append("*Already expired:*\n" + "\n".join(lines))

    if on_hold:
        lines = [
            f"- *{d}*: status is {status} (listed expiration {exp} may not reflect reality)"
            for d, status, exp in on_hold
        ]
        sections.append("*On hold / renewal at risk:*\n" + "\n".join(lines))

    if expiring_soon:
        lines = [f"- *{d}* expires in {days} day(s) (on {exp})" for d, days, exp in expiring_soon]
        sections.append("*Expiring soon:*\n" + "\n".join(lines))

    if failed:
        lines = [f"- *{d}*: {err}" for d, err in failed]
        sections.append("*Could not check:*\n" + "\n".join(lines))

    header = "*Domain Expiry Watch*"
    return header + "\n\n" + "\n\n".join(sections)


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
