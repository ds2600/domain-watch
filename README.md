# domain-expiry-watch

Watches a list of domains and sends a daily Google Chat alert if any are
expiring within 14 days — or have already expired.

- Runs once a day at **8:00am America/New_York** (DST-aware), via a
  systemd timer. No long-running process.
- Looks up expiration dates via **RDAP** (the modern replacement for
  WHOIS) using only Python's standard library — **zero pip dependencies**
  at runtime.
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
```

**`domains.txt`** — your watch list, one domain per line:
```
mydomain.com
myotherdomain.org

# add /ignore to pause a domain without deleting it:
# some-domain-im-letting-lapse.net /ignore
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

One daily message, one line per domain that's expired, on hold, or
expiring soon, plus a one-line list of anything that couldn't be checked.
Nothing is sent if there's nothing to report. No fixed-width table — it
looks fine on desktop but wraps and breaks alignment on mobile Chat.

```
*gonedomain.com*: EXPIRED — 2026-12-27
*helddomain.com*: EXPIRED (client hold) — 2026-12-30
*mydomain.com*: EXPIRING (5d) — 2027-01-04

Could not check: typo-domain.zzz (unsupported TLD: .zzz)
```

Lines are sorted most urgent first: expired, then on hold, then expiring
soon. **`EXPIRED (client hold)` means exactly that — expired.** For a row
with a status in parentheses, the date shown is when that status last
changed — *not* the registry's listed expiration date, which is exactly
the misleading number that motivated this: Verisign (and some other
`.com`/`.net` registries) auto-renews an unpaid domain at expiration and
pushes its listed expiration a year forward while the registrar holds it
for non-payment, so the real expiration date would just be a confusing
number to show next to "EXPIRED." See `docs/rdap-notes.md` for the exact
status values this checks for, and why `client/serverRenewProhibited`
deliberately isn't one of them — it's a routine anti-hijacking lock
registrars bundle onto perfectly healthy domains, not a sign of trouble.

## 6. Updating

```bash
cd /opt/domain-expiry-watch   # or wherever you cloned it
git pull
sudo ./install.sh             # idempotent — re-applies without touching .env/domains.txt
sudo systemctl daemon-reload  # only needed if systemd/*.service or *.timer changed
```

## 7. Uninstall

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
| Timer never fires | `systemctl status domain-expiry-watch.timer` should say `active (waiting)`; `systemd-analyze calendar` to double check the schedule |

Full architecture notes live in [`CLAUDE.md`](CLAUDE.md) and
[`docs/rdap-notes.md`](docs/rdap-notes.md).

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests/ -q
```
