"""SSL/TLS certificate expiration check. Stdlib-only (ssl, socket)."""
from __future__ import annotations

import socket
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

SSL_PORT = 443


@dataclass
class SSLResult:
    domain: str
    expires_at: Optional[datetime] = None
    error: Optional[str] = None
    # True when there's simply no HTTPS service here at all (connection
    # refused, or the hostname doesn't even resolve) -- not every watched
    # domain runs a web server, and that's not a failure worth reporting.
    # False/error-set means there IS something on port 443, but it's broken
    # (bad cert, verification failure, etc.) -- that's still worth knowing.
    no_https: bool = False


def _parse_not_after(not_after: str) -> datetime:
    # ssl's getpeercert() always renders notAfter like "Jun  1 00:00:00 2027 GMT".
    # Match the literal "GMT" suffix rather than %Z -- %Z's recognized names
    # are platform-dependent, while the ssl module's own output format isn't.
    naive = datetime.strptime(not_after, "%b %d %H:%M:%S %Y GMT")
    return naive.replace(tzinfo=timezone.utc)


def _fetch_peer_cert(domain: str, timeout: float) -> dict:
    context = ssl.create_default_context()
    with socket.create_connection((domain, SSL_PORT), timeout=timeout) as sock:
        with context.wrap_socket(sock, server_hostname=domain) as ssock:
            return ssock.getpeercert()


def check_ssl(domain: str, timeout: float = 10.0) -> SSLResult:
    try:
        cert = _fetch_peer_cert(domain, timeout)
    except ssl.SSLCertVerificationError as exc:
        return SSLResult(domain=domain, error=f"certificate verification failed: {exc.verify_message}")
    except (socket.timeout, TimeoutError):
        # Ambiguous (could be a real outage, could be a firewall) -- unlike
        # a clean refusal or non-resolution, this is still worth reporting.
        return SSLResult(domain=domain, error="connection timed out")
    except ConnectionRefusedError:
        return SSLResult(domain=domain, no_https=True)
    except socket.gaierror:
        return SSLResult(domain=domain, no_https=True)
    except (ssl.SSLError, OSError) as exc:
        return SSLResult(domain=domain, error=f"SSL/connection error: {exc}")

    not_after = cert.get("notAfter")
    if not not_after:
        return SSLResult(domain=domain, error="certificate response had no notAfter field")

    try:
        expires_at = _parse_not_after(not_after)
    except ValueError:
        return SSLResult(domain=domain, error=f"could not parse certificate notAfter: {not_after!r}")

    return SSLResult(domain=domain, expires_at=expires_at)
