# domain-expiry-watch

Watches a list of domains and sends a daily Google Chat alert if any
domain registration or SSL certificate is expiring within 14 days — or
has already expired.

- Runs once a day at **8:00am America/New_York** (DST-aware), via a
  systemd timer. No long-running process.
- Checks domain registration expiry via **RDAP** (the modern replacement
  for WHOIS) and SSL certificate expiry via a direct TLS handshake on port
  443 — both using only Python's standard library, **zero pip
  dependencies** at runtime.
- No secrets in the code or in git — the Google Chat webhook URL lives in
  a local `.env` file that's never committed.

## 1. Requirements

- Ubuntu (or any systemd-based Linux) with `python3` (3.9+) and `python3-venv`.
- A Google Chat space with an **incoming webhook** set up:
  open the space → **Apps & integrations** → **Webhooks** → **Add webhook**
  → copy the generated URL. You'll paste this into `.env` in step 3.

## 2. Install

```bash
git clone <this-repo-url> domain-expiry-watch
cd domain-expiry-watch
sudo ./install.sh
```

`install.sh` is safe to re-run any time (e.g. after a `git pull`) — it
never overwrites an existing `.env` or `domains.txt`. It:

- creates a dedicated unprivileged `domainwatch` system user
- copies the project to `/opt/domain-expiry-watch`
- creates a Python virtualenv there (nothing to install at runtime today,
  but the step exists so this doesn't silently change behavior later)
- creates `.env` from `.env.example` **if `.env` doesn't already exist**
- installs and enables the systemd timer + oneshot service

## 3. Configure

Edit the real config files it just created at `/opt/domain-expiry-watch/`.
Everything under that path is root-owned (`install.sh` enforces this on
every run, so the service account can always read it regardless of who
ran the install) — use `sudo` to edit these:

**`.env`** — set your webhook URL:
```ini
CHAT_WEBHOOK_URL=https://chat.googleapis.com/v1/spaces/AAAA.../messages?key=...&token=...
WARNING_THRESHOLD_DAYS=14          # optional, defaults to 14
TIMEZONE=America/New_York          # optional, defaults to America/New_York
IGNORE_DOMAIN_CHECKS=false         # optional -- true disables RDAP checks for every domain
IGNORE_SSL_CHECKS=false            # optional -- true disables SSL checks for every domain
```
The two `IGNORE_*_CHECKS` settings are global kill switches for an entire
check type, on top of (not instead of) the per-domain `/ignore*` flags
below — e.g. useful if you temporarily don't care about SSL at all and
don't want to add `/ignore-ssl` to every line in `domains.txt`.

**`domains.txt`** — your watch list, one domain per line. A flag after the
domain pauses part or all of its checks without deleting the line:
```
mydomain.com
myotherdomain.org

some-domain-im-letting-lapse.net /ignore           # skip both checks entirely
registrar-only-no-website.com /ignore-ssl          # skip only the SSL check
third-party-managed-renewal.com /ignore-domain     # skip only the domain-expiry check
```

## 4. Verify it works

Don't wait for 8am — trigger a run manually and check the result:

```bash
# run it right now
sudo systemctl start domain-expiry-watch.service

# see what it did
sudo systemctl status domain-expiry-watch.service
journalctl -u domain-expiry-watch.service -n 50 --no-pager
tail -n 50 /opt/domain-expiry-watch/logs/domain_expiry_watch.log

# confirm the daily schedule itself is correct
systemctl list-timers domain-expiry-watch.timer
systemd-analyze calendar "*-*-* 08:00:00 America/New_York"
```

If nothing in your domain list is within the warning window, **no message
is sent** — that's expected, not a bug. To force a test alert, temporarily
set `WARNING_THRESHOLD_DAYS` very high in `.env` (e.g. `9999`) so every
domain triggers, run the manual command above, check your Chat space, then
set it back to `14`.

## 5. What a Chat alert looks like

One daily message: a compact table of every domain or SSL certificate
that's expired, on hold, or expiring soon, plus a one-line list of
anything that couldn't be checked. Nothing is sent if there's nothing to
report.

```
Domain          | Status         | Date
----------------+----------------+-----------
breeze-line.com | HOLD           | 2026-12-30
gonedomain.com  | EXPIRED        | 2026-12-27
ishiganto.com   | SSL SOON (50d) | 2027-02-18
mydomain.com    | SOON (5d)      | 2027-01-04

Could not check: typo-domain.zzz (unsupported TLD: .zzz)
```

Rows are sorted most urgent first: domain expired, then on hold, then SSL
cert expired, then domain expiring soon, then SSL cert expiring soon.
`SSL` prefixes a status when it's about the certificate, not the domain
registration — both are checked for every watched domain, every day.

**`HOLD` means expired, full stop** — even though the `Date` column shows
an *earlier* date than the registry's own listed expiration. Verisign
(and some other `.com`/`.net` registries) auto-renews an unpaid domain at
expiration and pushes its listed expiration a year forward while the
registrar holds it for non-payment, so the date shown for a `HOLD` row is
the registry's listed expiration minus exactly one year — registries
renew in whole-year increments, so that's a reliable estimate of when it
actually lapsed, unlike the real listed expiration which would just be a
confusing future-looking number next to "EXPIRED." See `docs/rdap-notes.md`
for the exact status values this checks for, and why `client/serverRenewProhibited` deliberately isn't
one of them — it's a routine anti-hijacking lock registrars bundle onto
perfectly healthy domains, not a sign of trouble.

A domain with no web server at all (parked, registrar-only, etc.) is
silently skipped for the SSL check, and so is *any* SSL check failure —
a timeout, a verification failure, whatever. Only a certificate that was
actually read and parsed gets evaluated for expiry; nothing about the SSL
check ever shows up under "Could not check," by design.

## 6. See every domain's status, not just the problems

The daily alert only shows domains inside the warning window. To see
every watched domain's actual domain-expiry and SSL-cert dates right now
— including the healthy ones — run:

```bash
sudo -u domainwatch /opt/domain-expiry-watch/.venv/bin/python3 -m domain_expiry_watch.cli --list
```

This prints a table to the terminal and exits — it never sends anything
to Chat, and doesn't require `CHAT_WEBHOOK_URL` to be set at all:

```
Domain          | Domain Expires            | SSL Expires
----------------+---------------------------+------------
breeze-line.com | 2026-12-29 (client hold)  | no HTTPS
ishiganto.com   | 2027-07-31                | 2027-02-18
metrocast.com   | 2028-02-01                | ignored
```

A domain flagged `/ignore`, `/ignore-domain`, or `/ignore-ssl` (or
covered by a global `IGNORE_DOMAIN_CHECKS`/`IGNORE_SSL_CHECKS` in `.env`)
shows `ignored` in the corresponding column instead of a date.

## 7. Updating

```bash
cd /opt/domain-expiry-watch   # or wherever you cloned it
git pull
sudo ./install.sh             # idempotent — re-applies without touching .env/domains.txt
sudo systemctl daemon-reload  # only needed if systemd/*.service or *.timer changed
```

## 8. Uninstall

```bash
sudo systemctl disable --now domain-expiry-watch.timer
sudo rm /etc/systemd/system/domain-expiry-watch.{service,timer}
sudo systemctl daemon-reload
sudo rm -rf /opt/domain-expiry-watch
```

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| No alert ever arrives, even for a known-expiring domain | Check `.env` has a real `CHAT_WEBHOOK_URL` (not the placeholder) and `logs/domain_expiry_watch.log` for `Failed to send notification` |
| `unsupported TLD` for a domain you know exists | That TLD's registry doesn't support RDAP yet — not fixable without a WHOIS fallback (not implemented; see `docs/rdap-notes.md`) |
| `domain not found in RDAP` | Check for typos in `domains.txt` |
| `RDAP server rate-limited the request` | Rare for a short personal domain list; will just retry next day |
| `SSL ... connection timed out` for a domain that's clearly up | Check a firewall isn't blocking outbound connections from this box on port 443 |
| `SSL ... certificate verification failed` | A real problem with that site's HTTPS setup (expired chain, wrong hostname, self-signed) — not a bug here |
| Timer never fires | `systemctl status domain-expiry-watch.timer` should say `active (waiting)`; `systemd-analyze calendar` to double check the schedule |

Full architecture notes live in [`CLAUDE.md`](CLAUDE.md) and
[`docs/rdap-notes.md`](docs/rdap-notes.md).

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests/ -q
```
