"""Config loading: .env settings + domains.txt watch list."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass
class DomainEntry:
    domain: str
    line_no: int
    ignore_domain: bool = False
    ignore_ssl: bool = False
    parse_error: str = None

    @property
    def fully_ignored(self) -> bool:
        return self.ignore_domain and self.ignore_ssl


@dataclass
class Config:
    chat_webhook_url: str
    warning_threshold_days: int
    timezone: str
    domains_file: str
    rdap_bootstrap_cache_hours: float
    rdap_timeout_seconds: float
    project_root: str
    ignore_domain_checks: bool = False
    ignore_ssl_checks: bool = False
    domains: list = field(default_factory=list)


def _parse_env_file(path: str) -> dict:
    values = {}
    if not os.path.isfile(path):
        return values
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            values[key.strip()] = val.strip()
    return values


def load_config(project_root: str) -> Config:
    """Load settings from .env (falling back to already-exported env vars)."""
    env_path = os.path.join(project_root, ".env")
    file_values = _parse_env_file(env_path)

    def get(key: str, default: str) -> str:
        return os.environ.get(key, file_values.get(key, default))

    def get_bool(key: str, default: bool) -> bool:
        return get(key, str(default)).strip().lower() in ("1", "true", "yes", "on")

    webhook_url = get("CHAT_WEBHOOK_URL", "")
    threshold = int(get("WARNING_THRESHOLD_DAYS", "14"))
    timezone = get("TIMEZONE", "America/New_York")
    domains_file = get("DOMAINS_FILE", "domains.txt")
    bootstrap_cache_hours = float(get("RDAP_BOOTSTRAP_CACHE_HOURS", "24"))
    timeout_seconds = float(get("RDAP_TIMEOUT_SECONDS", "10"))
    ignore_domain_checks = get_bool("IGNORE_DOMAIN_CHECKS", False)
    ignore_ssl_checks = get_bool("IGNORE_SSL_CHECKS", False)

    cfg = Config(
        chat_webhook_url=webhook_url,
        warning_threshold_days=threshold,
        timezone=timezone,
        domains_file=domains_file,
        rdap_bootstrap_cache_hours=bootstrap_cache_hours,
        rdap_timeout_seconds=timeout_seconds,
        project_root=project_root,
        ignore_domain_checks=ignore_domain_checks,
        ignore_ssl_checks=ignore_ssl_checks,
    )
    cfg.domains = load_domains(os.path.join(project_root, domains_file))
    return cfg


# Each maps to (ignore_domain, ignore_ssl) on the parsed entry.
IGNORE_FLAGS = {
    "/ignore": (True, True),
    "/ignore-domain": (True, False),
    "/ignore-ssl": (False, True),
}


def load_domains(path: str) -> list:
    """Parse domains.txt. Returns a list of DomainEntry (ignored entries included).

    Format: one entry per line. Blank lines and lines starting with '#' are
    skipped. Each remaining line is "domain" or "domain <flag>" where <flag>
    (case-insensitive) is one of:
      /ignore          skip both the domain-expiry and SSL checks
      /ignore-domain   skip only the domain-expiry (RDAP) check
      /ignore-ssl      skip only the SSL certificate check
    Any other second token is a parse error for that line, logged by the
    caller, and the line is skipped entirely (both checks disabled).
    """
    entries = []
    if not os.path.isfile(path):
        return entries
    with open(path, "r", encoding="utf-8") as f:
        for line_no, raw_line in enumerate(f, start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            domain = parts[0].lower()

            if len(parts) == 1:
                entries.append(DomainEntry(domain=domain, line_no=line_no))
                continue

            flag = parts[1].lower() if len(parts) == 2 else None
            if flag in IGNORE_FLAGS:
                ignore_domain, ignore_ssl = IGNORE_FLAGS[flag]
                entries.append(
                    DomainEntry(
                        domain=domain, line_no=line_no, ignore_domain=ignore_domain, ignore_ssl=ignore_ssl
                    )
                )
            else:
                entries.append(
                    DomainEntry(
                        domain=domain,
                        line_no=line_no,
                        ignore_domain=True,
                        ignore_ssl=True,
                        parse_error=f"unrecognized trailing token(s): {' '.join(parts[1:])!r}",
                    )
                )
    return entries
