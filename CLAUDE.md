# domain-expiry-watch — Project CLAUDE.md

## What this is

A single-purpose scheduled check: look up each watched domain's RDAP
expiration date and SSL certificate expiry, and once a day send a Google
Chat webhook notification listing anything expiring soon or already
expired. There is no API, no
server, no web UI, and no database — this project explicitly opts out of
the global CLAUDE.md's API response envelope (§4) and MCP-endpoint (§1)
rules, since those target request/response backends and don't apply to a
oneshot CLI invoked by a systemd timer. Backup/restore, CSV import,
additive-schema, and Tail Modal rules likewise don't apply — there's no
datastore beyond a plain-text `domains.txt`, and the "job" here completes
in seconds, not long enough to need a progress UI.

## Stack

Python 3 (3.9+ for `zoneinfo`), **standard library only at runtime** —
`urllib`, `zoneinfo`, `json`, `datetime`, `logging`, `argparse`. No pip
dependencies ship to production. `pytest` is a dev/test-only dependency
(`requirements-dev.txt`).

## Layout

```
domain_expiry_watch/   the package: cli.py (entry point), config.py,
                        rdap.py, ssl_check.py, notify.py, logging_conf.py,
                        threshold.py
systemd/                .service (oneshot) + .timer unit files
install.sh              idempotent installer, see README
domains.txt             the watch list (not secret, lives in the repo)
.env / .env.example     webhook URL + settings (.env is gitignored)
data/                   runtime: cached RDAP bootstrap file
logs/                   runtime: rotating log file
tests/                  pytest, all network calls mocked
docs/rdap-notes.md       RDAP implementation detail + TLD quirks log
```

## How scheduling works

A systemd **timer**, not cron and not an internal sleep loop: `OnCalendar=
*-*-* 08:00:00 America/New_York` fires a `Type=oneshot` service once a day.
This is DST-aware and independent of the host's `/etc/localtime` — verify
with `systemd-analyze calendar "*-*-* 08:00:00 America/New_York"`.
`Persistent=true` on the timer means a run that was missed because the box
was off still fires once at next boot, rather than silently skipping a
day.

## RDAP lookup design

See `docs/rdap-notes.md` for the full bootstrap-caching and per-domain
lookup flow, including how expiration dates are disambiguated and how
failures are categorized. Summary: IANA's RDAP bootstrap registry maps TLD
→ RDAP server; a cached copy is trusted for up to `RDAP_BOOTSTRAP_CACHE_HOURS`
before refreshing; per-domain failures (unsupported TLD, 404, 429, malformed
response, missing expiration event) are all handled as a reported "could
not check" result, never a crash.

**The expiration date alone is not trustworthy.** Registries commonly
auto-renew a `.com`/`.net` domain at expiration (pushing the listed date a
full year out) while the registrar places it on `client hold` for
non-payment — that domain is expired in every way that matters regardless
of the date RDAP lists. `rdap.py` captures the RDAP `status` array and any
domain carrying a status in `AT_RISK_STATUSES` (`client hold`, `server
hold`, `pending delete`, `redemption period` — deliberately *not*
`client/serverRenewProhibited`, which is a routine anti-hijacking lock on
healthy domains, confirmed against real false positives) is reported as
`EXPIRED (<status>)` in the Chat message, full stop. The date shown next
to it is the registry's listed expiration minus exactly one year
(`threshold.minus_one_year`) — registries renew in whole-year increments,
so that's a reliable estimate of the real lapse date. RDAP's `last
changed` event is deliberately *not* used for this (still logged for
diagnostics): it's just whenever the registry's database was last
touched, and can lag the real expiration by a day or more — confirmed
against breeze-line.com, which actually lapsed a day before its own "last
changed" timestamp. See `docs/rdap-notes.md` for the real examples that
motivated this.

## SSL certificate check

`ssl_check.py` does a direct TLS handshake to each active domain on port
443 (stdlib `ssl`/`socket`, zero deps) and reads the peer certificate's
`notAfter`. Reuses `RDAP_TIMEOUT_SECONDS` and the same
`WARNING_THRESHOLD_DAYS`/urgency-bucketing logic (`threshold.py`) as the
domain check — same watch list, same daily run, same message. **Any** SSL
check failure — nothing on port 443, DNS didn't resolve, a timeout, TLS/
cert verification failure, anything — is logged at DEBUG and never
surfaces to Chat or affects the exit code. Not every watched domain has a
meaningfully checkable HTTPS setup, and a flaky timeout or a mismatched
cert isn't actionable for the person getting paged; only a certificate
that was actually read and parsed gets evaluated for expiry.

## Message format

`notify.py`'s `Row(label, status, date)` + `build_message(rows, failed)`
renders one compact table (code block, `|`-separated, short status words
like `EXPIRED`, `HOLD`, `SOON (5d)`, `SSL SOON (5d)`) plus a one-line
"Could not check" list. `cli.py` builds `rows` in priority order (domain
expired, on hold, SSL expired, domain soon, SSL soon) before calling
`build_message` — `notify.py` itself doesn't know or care whether a row is
about a domain or a certificate, it just renders what it's given.

## Inspection mode (`--list`)

`cli.py --list` is a separate code path (`_run_list`) that prints every
`domains.txt` entry's current domain-expiry and SSL-cert dates as a plain
table via `print()`, then exits. It does not go through the
threshold/bucketing logic or `notify.py` at all — no Chat message is ever
sent, `CHAT_WEBHOOK_URL` isn't required, and the exit code is always 0.
It's for a human running it directly to see the full picture (including
domains that are perfectly fine), not for automation. Respects the same
per-entry and global ignore flags as the normal run, showing `ignored` in
whichever column that disables.

## Config & secrets

`domains.txt` (not secret — just a list of domains you own, committed to
the repo) holds the watch list, one domain per line. A line can end with
`/ignore` (both checks), `/ignore-domain` (RDAP only), or `/ignore-ssl`
(SSL only) to pause part or all of that domain's checks without deleting
it from the file — `config.DomainEntry.ignore_domain`/`ignore_ssl` drive
which checks `cli.py` actually runs per entry. `IGNORE_DOMAIN_CHECKS`/
`IGNORE_SSL_CHECKS` in `.env` are global kill switches for an entire check
type across every domain, ORed into the per-entry flags via
`cli._effective_ignores()` rather than replacing them — a domain is only
actually checked if neither its own flag nor the global switch disables
that check. `.env` (gitignored, never committed) holds the one real
secret — `CHAT_WEBHOOK_URL` — plus non-secret tunables
(`WARNING_THRESHOLD_DAYS`, `TIMEZONE`, cache/timeout overrides, the two
`IGNORE_*_CHECKS` switches). `.env.example` is the committed
template; `.gitignore` covers `.env*` broadly and un-ignores just the
template.

## Logging

Syslog-style format, explicit UTC (`logging.Formatter.converter =
time.gmtime`, ISO 8601 `datefmt`), size-based rotation (`RotatingFileHandler`,
1MB/5 backups — a daily oneshot run produces too little output per day for
time-based rotation to make sense). `-q/--quiet` suppresses console output
only; `-v`/`-vv` raise file/console verbosity respectively. The very first
thing `cli.py:main()` logs on every invocation is the version line
(`domain-expiry-watch v<version>`) — there's exactly one entry point, so
no risk of this being duplicated or skipped elsewhere.

## Conventions

- Bump `domain_expiry_watch/__init__.py`'s `__version__` (SemVer) on every
  functional change.
- Every new feature ships with pytest coverage (all HTTP calls mocked —
  tests never touch the real network). Run with `.venv/bin/python -m
  pytest tests/ -q`.
- No `--dry-run` flag needed: this tool doesn't mutate shared state in
  bulk, it only reads RDAP and sends one notification per run.

## Setup / local dev

```
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests/ -q

cp .env.example .env   # fill in a real CHAT_WEBHOOK_URL to test end-to-end
.venv/bin/python -m domain_expiry_watch.cli -v
```
