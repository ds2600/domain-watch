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

## Known TLD quirks encountered

_(Add entries here as you discover TLD-specific RDAP behavior that doesn't
fit the general-case handling above — e.g. a registry that returns HTML
instead of JSON on certain errors, or a ccTLD without RDAP support at all.)_

None recorded yet. Before fully trusting the daily automation for a new
domain, it's worth doing one manual `curl` of its RDAP endpoint to confirm
the shape of the response matches what's assumed here.
