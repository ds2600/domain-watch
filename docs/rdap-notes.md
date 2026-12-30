# RDAP lookup design notes

## Bootstrap flow

`domain_expiry_watch/rdap.py` locates the right RDAP server for a domain's
TLD using IANA's bootstrap registry: `https://data.iana.org/rdap/dns.json`.

- The bootstrap file is cached at `data/rdap_bootstrap_cache.json`. A run
  reuses the cache if it's younger than `RDAP_BOOTSTRAP_CACHE_HOURS`
  (default 24h); otherwise it fetches fresh and overwrites the cache via a
  write-then-rename (`.tmp` → `os.replace`) so a crash mid-write never
  corrupts it.
- If a fresh fetch fails but a cache (of any age) exists, the stale cache is
  used and a `WARNING` is logged with its age. The bootstrap file changes
  rarely (TLD delegations aren't a daily event), so stale-but-present beats
  failing the whole run.
- If a fresh fetch fails and there's no cache at all (e.g. first-ever run
  with no network), the run logs `CRITICAL`, makes one best-effort attempt
  to tell Google Chat the check was skipped, and exits non-zero.

## Per-domain lookup

For each active (non-`/ignore`d) domain: take the last dot-separated label
as the TLD, look up its RDAP base URL(s) in the bootstrap map, and `GET
{base_url}/domain/{domain}`.

- HTTP 404 → "domain not found in RDAP" (distinct from other failures).
- HTTP 429 → "RDAP server rate-limited the request" (no aggressive retry;
  just fails that domain for today).
- Any other non-2xx, a network error, or malformed JSON → generic failure,
  retried once before giving up.
- Expiration date: scan the `events` array for `eventAction == "expiration"`
  entries and take the **latest** `eventDate` among them — a few registries
  emit more than one expiration-actioned event, and "latest" is the only
  sane tie-break. If there's no `events` array, or no entry with that
  action, that's a failure ("no expiration event in RDAP response"), not a
  crash — some thin/privacy-shielded registries omit it.

A ~1 second delay is inserted between domains in the same run purely as
RDAP politeness (Verisign's `.com`/`.net` RDAP service in particular is
known to be stricter about request rates). No concurrency — a personal
domain list doesn't need it, and serial keeps the implementation and tests
simple.

## RDAP `status` vs the `expiration` event — don't trust the date alone

**This is the reason `rdap.py` tracks `status` at all, not just the
expiration date.** When a `.com`/`.net` domain isn't renewed, Verisign's
registry auto-renews it on the registrant's behalf at the anniversary date
and pushes the RDAP `expiration` event a full year forward — regardless of
whether anyone actually paid. The registrar separately places the domain
on `client hold` (or `server hold`) to stop it resolving, as the signal
that it's actually in trouble. The practical effect: a domain can show
e.g. "364 days until expiration" while it has already stopped resolving
*today*.

Confirmed live against a real domain in this watch list:

```
$ curl -s https://rdap.verisign.com/com/v1/domain/breeze-line.com | jq '.status, .events'
["client hold"]
[
  {"eventAction": "registration", "eventDate": "2020-12-29T20:41:11Z"},
  {"eventAction": "expiration",   "eventDate": "2027-12-29T20:41:11Z"},
  ...
]
```

`AT_RISK_STATUSES` in `rdap.py` is the set of RDAP/EPP status values treated
as expired, full stop, regardless of the listed expiration date: `client
hold`, `server hold`, `pending delete`, `redemption period`, `client renew
prohibited`, `server renew prohibited`. Any domain carrying one of these
shows up in the Chat table as `EXPIRED (<status>)` every day, regardless of
what the date math says — including a far-out "OK" date, which is exactly
the case this was built to catch. There's no separate "at risk" tier and no
hedging about whether it's really expired: a `client hold` domain isn't
resolving, so it's reported as expired. Deliberately *not* flagged: locks
like `client transfer prohibited` / `client update prohibited` / `client
delete prohibited` — those are normal anti-hijacking protections on a
healthy domain, not a problem.

## Other known TLD quirks encountered

_(Add entries here as you discover further TLD-specific RDAP behavior that
doesn't fit the general-case handling above — e.g. a registry that returns
HTML instead of JSON on certain errors, or a ccTLD without RDAP support at
all.)_

Before fully trusting the daily automation for a new domain, it's worth
doing one manual `curl` of its RDAP endpoint to confirm the shape of the
response (and its `status` values) match what's assumed here.
