"""Build the daily Google Chat message and send it via a webhook."""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass

logger = logging.getLogger("domain_expiry_watch")


@dataclass
class Row:
    label: str
    status: str
    date: str


def _render_table(rows: list) -> str:
    headers = ("Domain", "Status", "Date")
    data = [(r.label, r.status, r.date) for r in rows]
    widths = [max(len(headers[i]), *(len(row[i]) for row in data)) for i in range(3)]

    def fmt(row):
        return " | ".join(str(row[i]).ljust(widths[i]) for i in range(3))

    sep = "-+-".join("-" * w for w in widths)
    lines = [fmt(headers), sep]
    lines.extend(fmt(row) for row in data)
    return "```\n" + "\n".join(lines) + "\n```"


def build_message(rows: list, failed: list) -> str:
    """rows: list of Row(label, status, date), already in the order they should display.
    failed: list of (label, error_message) for anything that couldn't be checked at all.
    Returns "" if there's nothing to report (caller should skip sending).
    """
    if not rows and not failed:
        return ""

    parts = []
    if rows:
        parts.append(_render_table(rows))
    if failed:
        parts.append("Could not check: " + ", ".join(f"{label} ({err})" for label, err in failed))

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
