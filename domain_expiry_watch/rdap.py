"""RDAP bootstrap + per-domain expiration lookup. Stdlib-only (urllib)."""
from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

BOOTSTRAP_URL = "https://data.iana.org/rdap/dns.json"
USER_AGENT = "domain-expiry-watch/0.1 (+https://github.com/; contact admin)"

logger = logging.getLogger("domain_expiry_watch")

# RDAP/EPP domain status values that mean the domain is in real trouble right
# now, independent of what its listed expiration date says. Registries
# commonly auto-renew a .com/.net domain at expiration (pushing the RDAP
# "expiration" event a full year out) while the registrar places it on
# clientHold/serverHold for non-payment -- so a domain can show a year of
# runway while already not resolving. See docs/rdap-notes.md.
# Normalized (lowercased, spaces/hyphens stripped) for comparison.
#
# clientRenewProhibited/serverRenewProhibited are deliberately NOT included:
# verified live that registrars commonly bundle it with
# client{Delete,Transfer,Update}Prohibited as a routine anti-hijacking lock
# on a perfectly healthy domain (e.g. metrocast.com/.net, locked since 2023),
# unrelated to expiration. Only statuses that mean the domain is actually
# down or being deleted right now belong here.
AT_RISK_STATUSES = {
    "clienthold",
    "serverhold",
    "pendingdelete",
    "redemptionperiod",
}


def _normalize_status(status: str) -> str:
    return status.lower().replace(" ", "").replace("-", "").replace("_", "")


class BootstrapUnavailableError(Exception):
    """Raised when the RDAP bootstrap registry can't be loaded at all (no fresh fetch, no cache)."""


@dataclass
class DomainResult:
    domain: str
    expires_at: Optional[datetime] = None
    error: Optional[str] = None
    status: list = None
    last_changed: Optional[datetime] = None

    def __post_init__(self):
        if self.status is None:
            self.status = []

    @property
    def at_risk_statuses(self) -> list:
        return [s for s in self.status if _normalize_status(s) in AT_RISK_STATUSES]


def _http_get_json(url: str, timeout: float, retries: int = 1):
    last_exc = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = getattr(resp, "status", 200)
                body = resp.read()
                return status, body
        except urllib.error.HTTPError as e:
            return e.code, e.read() if e.fp else b""
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_exc = e
            if attempt < retries:
                time.sleep(2)
                continue
    raise last_exc


def _write_cache(path: str, data: bytes) -> None:
    tmp_path = path + ".tmp"
    with open(tmp_path, "wb") as f:
        f.write(data)
    os.replace(tmp_path, path)


def load_bootstrap(cache_path: str, cache_hours: float, timeout: float) -> dict:
    """Return a {tld: [base_urls]} dict, using a cached copy when fresh enough."""
    use_cache = False
    if os.path.isfile(cache_path):
        age_hours = (time.time() - os.path.getmtime(cache_path)) / 3600.0
        if age_hours < cache_hours:
            use_cache = True

    if not use_cache:
        try:
            status, body = _http_get_json(BOOTSTRAP_URL, timeout=timeout, retries=1)
            if status != 200:
                raise urllib.error.URLError(f"bootstrap fetch returned HTTP {status}")
            _write_cache(cache_path, body)
            logger.debug("Fetched fresh RDAP bootstrap registry")
        except Exception as exc:
            if os.path.isfile(cache_path):
                age_hours = (time.time() - os.path.getmtime(cache_path)) / 3600.0
                logger.warning(
                    "RDAP bootstrap fetch failed (%s); using stale cache (%.1fh old)",
                    exc, age_hours,
                )
            else:
                raise BootstrapUnavailableError(
                    f"RDAP bootstrap unreachable and no cache present: {exc}"
                ) from exc

    with open(cache_path, "rb") as f:
        raw = json.load(f)

    tld_map: dict = {}
    for entry in raw.get("services", []):
        if len(entry) != 2:
            continue
        tlds, base_urls = entry
        for tld in tlds:
            tld_map[tld.lower()] = base_urls
    return tld_map


def _extract_event_date(rdap_json: dict, action: str) -> Optional[datetime]:
    """Latest eventDate among events matching the given eventAction, or None."""
    events = rdap_json.get("events") or []
    dates = []
    for event in events:
        if event.get("eventAction") == action:
            raw_date = event.get("eventDate")
            if not raw_date:
                continue
            normalized = raw_date.replace("Z", "+00:00")
            try:
                dates.append(datetime.fromisoformat(normalized))
            except ValueError:
                continue
    return max(dates) if dates else None


def _extract_expiration(rdap_json: dict) -> Optional[datetime]:
    return _extract_event_date(rdap_json, "expiration")


def lookup_domain(domain: str, bootstrap: dict, timeout: float = 10.0) -> DomainResult:
    tld = domain.rsplit(".", 1)[-1].lower()
    base_urls = bootstrap.get(tld)
    if not base_urls:
        return DomainResult(domain=domain, error=f"unsupported TLD: .{tld}")

    last_error = None
    for base_url in base_urls:
        url = base_url.rstrip("/") + "/domain/" + domain
        try:
            status, body = _http_get_json(url, timeout=timeout, retries=1)
        except Exception as exc:
            last_error = f"network error: {exc}"
            continue

        if status == 404:
            return DomainResult(domain=domain, error="domain not found in RDAP")
        if status == 429:
            return DomainResult(domain=domain, error="RDAP server rate-limited the request")
        if status != 200:
            last_error = f"RDAP server returned HTTP {status}"
            continue

        try:
            rdap_json = json.loads(body)
        except ValueError:
            last_error = "malformed JSON in RDAP response"
            continue

        expires_at = _extract_expiration(rdap_json)
        if expires_at is None:
            return DomainResult(domain=domain, error="no expiration event in RDAP response")
        domain_status = [str(s) for s in (rdap_json.get("status") or [])]
        last_changed = _extract_event_date(rdap_json, "last changed")
        return DomainResult(
            domain=domain, expires_at=expires_at, status=domain_status, last_changed=last_changed
        )

    return DomainResult(domain=domain, error=last_error or "RDAP lookup failed")
