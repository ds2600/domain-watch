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

Edit the real config files it just created at `/opt/domain-expiry-watch/`:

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

A single daily message, with only the sections that currently apply:

```
Domain Expiry Watch

Already expired:
- gonedomain.com expired 3 day(s) ago (on 2026-12-27)

On hold / renewal at risk:
- helddomain.com: status is client hold (listed expiration 2027-12-29 may not reflect reality)

Expiring soon:
- mydomain.com expires in 5 day(s) (on 2027-01-04)

Could not check:
- typo-domain.zzz: unsupported TLD: .zzz
```

Each section only appears if something belongs in it. "Already expired"
and "Expiring soon" are always separated — an already-expired domain is a
more urgent, qualitatively different problem than one that's merely
approaching its renewal date.

**"On hold / renewal at risk" is important and easy to miss**: some
registries (notably Verisign for `.com`/`.net`) auto-renew a domain at
expiration and push its listed expiration date a full year forward *even
if nobody paid*, while the registrar separately puts it on `client hold`
(stops it resolving) for non-payment. That means a domain can show "365
days left" while it's already down today. This tool checks the domain's
RDAP status flags independently of the date for exactly this reason — see
`docs/rdap-notes.md` for the full list of status values treated as "at
risk."

"Could not check" covers lookup failures (bad TLD, network error,
unexpected RDAP response) so a broken check doesn't just silently
disappear.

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
