#!/usr/bin/env bash
# Installs/updates domain-expiry-watch as a systemd timer+oneshot service.
# Safe to re-run after a git pull: never overwrites an existing .env or
# domains.txt, and is idempotent for everything else.
set -euo pipefail

PREFIX="/opt/domain-expiry-watch"
SERVICE_USER="domainwatch"
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --prefix)
      PREFIX="$2"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 1
      ;;
  esac
done

if [[ "$(id -u)" -ne 0 ]]; then
  echo "install.sh must be run as root (e.g. sudo ./install.sh)." >&2
  exit 1
fi

echo "Installing domain-expiry-watch to $PREFIX"

if ! id -u "$SERVICE_USER" &>/dev/null; then
  echo "Creating system user: $SERVICE_USER"
  useradd --system --no-create-home --shell /usr/sbin/nologin "$SERVICE_USER"
fi

mkdir -p "$PREFIX"

if [[ "$SOURCE_DIR" != "$PREFIX" ]]; then
  echo "Syncing source to $PREFIX"
  rsync -a --exclude '.venv' --exclude '.git' --exclude 'logs' --exclude 'data' \
    --exclude '.env' --exclude 'domains.txt' \
    "$SOURCE_DIR"/ "$PREFIX"/
fi

# rsync -a preserves the SOURCE tree's ownership (e.g. whoever `git clone`d
# the repo), which can leave $PREFIX unreadable by the domainwatch service
# user and crash the service at the systemd CHDIR step. None of this is
# secret -- force it back to root-owned and world-readable/traversable so
# any service user can run it, regardless of who owned the source checkout.
# .venv is excluded: it may already exist from a prior run, and this would
# strip the executable bit off its own pip/python3 scripts on every re-run.
chown -R root:root "$PREFIX"
find "$PREFIX" -path "$PREFIX/.venv" -prune -o -type d -exec chmod 755 {} +
find "$PREFIX" -path "$PREFIX/.venv" -prune -o -type f -exec chmod 644 {} +
chmod 755 "$PREFIX/install.sh"

mkdir -p "$PREFIX/data" "$PREFIX/logs"

if [[ ! -f "$PREFIX/.env" ]]; then
  cp "$PREFIX/.env.example" "$PREFIX/.env"
  ENV_JUST_CREATED=1
  echo "Created $PREFIX/.env from template — you MUST edit it (set CHAT_WEBHOOK_URL) before alerts will work."
else
  ENV_JUST_CREATED=0
  echo "$PREFIX/.env already exists — leaving it untouched."
fi

if [[ ! -f "$PREFIX/domains.txt" ]]; then
  cp "$SOURCE_DIR/domains.txt" "$PREFIX/domains.txt"
  echo "Created $PREFIX/domains.txt from the repo's template."
else
  echo "$PREFIX/domains.txt already exists — leaving it untouched."
fi

chown -R "$SERVICE_USER:$SERVICE_USER" "$PREFIX/data" "$PREFIX/logs" "$PREFIX/.env"
chmod 600 "$PREFIX/.env"

echo "Setting up virtualenv"
python3 -m venv "$PREFIX/.venv"
"$PREFIX/.venv/bin/pip" install --quiet --upgrade pip
"$PREFIX/.venv/bin/pip" install --quiet -r "$PREFIX/requirements.txt"

# root's own umask governs what venv/pip just created, and a restrictive
# umask (common on hardened images) leaves it owner-only -- unusable by the
# domainwatch service account. Grant read to everyone and execute to
# everyone on anything that's a directory or already executable for owner
# (a+X), without touching files that were never meant to be executable.
# Purely additive and safe to re-run: never strips a permission bit.
chmod -R a+rX "$PREFIX/.venv"

echo "Checking zoneinfo/tzdata availability"
if ! "$PREFIX/.venv/bin/python3" -c "from zoneinfo import ZoneInfo; ZoneInfo('America/New_York')" 2>/dev/null; then
  echo "WARNING: zoneinfo could not load America/New_York. Install the 'tzdata' system package:" >&2
  echo "  sudo apt install tzdata" >&2
fi

echo "Installing systemd units"
SERVICE_UNIT="/etc/systemd/system/domain-expiry-watch.service"
TIMER_UNIT="/etc/systemd/system/domain-expiry-watch.timer"

if [[ "$PREFIX" == "/opt/domain-expiry-watch" ]]; then
  install -m 644 "$PREFIX/systemd/domain-expiry-watch.service" "$SERVICE_UNIT"
else
  sed "s#/opt/domain-expiry-watch#$PREFIX#g" "$PREFIX/systemd/domain-expiry-watch.service" > "$SERVICE_UNIT"
  chmod 644 "$SERVICE_UNIT"
fi
install -m 644 "$PREFIX/systemd/domain-expiry-watch.timer" "$TIMER_UNIT"

systemctl daemon-reload
systemctl enable --now domain-expiry-watch.timer

echo
echo "Install complete."
systemctl list-timers domain-expiry-watch.timer --no-pager || true
echo
echo "Manual test run:   sudo systemctl start domain-expiry-watch.service"
echo "View logs:         tail -n 50 $PREFIX/logs/domain_expiry_watch.log"
echo "View journal:      journalctl -u domain-expiry-watch.service -n 50 --no-pager"
if [[ "$ENV_JUST_CREATED" -eq 1 ]]; then
  echo
  echo "REMINDER: edit $PREFIX/.env and set a real CHAT_WEBHOOK_URL before relying on this."
fi
