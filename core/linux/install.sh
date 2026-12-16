#!/usr/bin/env bash
# Installs, updates or removes OsmiraCore as the systemd service
# "osmira-core" (ADR 0028), laid out as the future .deb package will be.
#
# Run as root (sudo), from an extracted copy of the repository (no git
# needed), with uv installed (https://docs.astral.sh/uv/) and Debian's python3.
#
#   /opt/osmira/core-venv          the Core, non-editable, exactly from core/uv.lock
#   /etc/osmira/core.env           settings (written at the first install only)
#   /var/lib/osmira-core           SQLite database (kept), backups/ (one per update, 5 kept),
#                                  measures database (kept, never backed up, ADR 0033)
#   journalctl -u osmira-core      log
#
# Examples:
#   sudo core/linux/install.sh install
#   sudo core/linux/install.sh install --import-from ~/osmira/core   # Core started by hand
#   sudo core/linux/install.sh update
#   sudo core/linux/install.sh status
#   sudo core/linux/install.sh uninstall                              # keeps /etc and /var/lib
set -euo pipefail

SERVICE=osmira-core
USER_NAME=osmira
PROGRAM_DIR=/opt/osmira
VENV=$PROGRAM_DIR/core-venv
CONF_DIR=/etc/osmira
SETTINGS=$CONF_DIR/core.env
STATE_DIR=/var/lib/osmira-core
BACKUP_DIR=$STATE_DIR/backups
BACKUPS_KEPT=5
UNIT=/usr/lib/systemd/system/$SERVICE.service
SYSUSERS=/usr/lib/sysusers.d/osmira-core.conf

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
CORE=$(cd "$HERE/.." && pwd)

usage() {
    sed -n '2,19p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
    exit "${1:-0}"
}

ACTION=${1:-}
[ -n "$ACTION" ] || usage 1
shift
IMPORT_FROM="" UV=""
while [ $# -gt 0 ]; do
    case $1 in
        # A folder holding osmiracore.db, or the database file itself.
        --import-from) IMPORT_FROM=$2; shift 2 ;;
        --uv) UV=$2; shift 2 ;;
        -h|--help) usage 0 ;;
        *) echo "unknown option: $1" >&2; usage 1 ;;
    esac
done

step() { echo "== $*"; }
die() { echo "error: $*" >&2; exit 1; }

installed() { [ -f "$UNIT" ]; }

find_uv() {
    if [ -n "$UV" ]; then echo "$UV"; return; fi
    if command -v uv >/dev/null; then command -v uv; return; fi
    local home
    home=$(getent passwd "${SUDO_USER:-root}" | cut -d: -f6)
    [ -x "$home/.local/bin/uv" ] && { echo "$home/.local/bin/uv"; return; }
    die "uv not found: install it (https://docs.astral.sh/uv/) or give --uv"
}

# A Core started by hand (uv run uvicorn ...) would hold the port and write
# the same database.
check_no_hand_started_core() {
    local service_pid
    service_pid=$(systemctl show -p MainPID --value $SERVICE 2>/dev/null || echo 0)
    if pgrep -f "[u]vicorn osmiracore.main:app" | grep -qv "^${service_pid}$"; then
        die "a Core started by hand is running: stop it first (pkill -INT -f 'uvicorn osmiracore.main:app')"
    fi
}

# The Core and the drivers of the release copied into a virtual environment
# on Debian's python3, exactly as core/uv.lock says.
install_program() {
    local uv requirements
    uv=$(find_uv)
    step "OsmiraCore (Debian's python3, from core/uv.lock, not editable)"
    mkdir -p "$PROGRAM_DIR"
    rm -rf "$VENV"
    UV_PYTHON_DOWNLOADS=never "$uv" venv --quiet --python /usr/bin/python3 "$VENV"
    requirements=$(mktemp)
    # From core/: the list names the Core and the drivers by relative path
    # (., ../drivers).
    (
        cd "$CORE"
        "$uv" export --quiet --frozen --no-dev --no-editable --output-file "$requirements"
        # --no-sources: the drivers would be installed as editable, pointing
        # to this folder instead of a copy.
        UV_LINK_MODE=copy "$uv" pip install --quiet --no-sources --python "$VENV/bin/python" \
            --requirement "$requirements"
    )
    rm -f "$requirements"
    "$VENV/bin/python" -c "import osmiracore.main, osmira_drivers"
}

install_system_files() {
    step "User $USER_NAME, service"
    install -D -m 644 "$HERE/osmira-core.sysusers" "$SYSUSERS"
    systemd-sysusers "$SYSUSERS"
    install -D -m 644 "$HERE/osmira-core.service" "$UNIT"
    systemctl daemon-reload
}

# The value of a variable in core.env (the database path may be changed there).
setting() {
    sed -n "s/^[[:space:]]*$1=//p" "$SETTINGS" | tail -n 1
}

# core.env and the database are only written at the first install.
install_data() {
    mkdir -p "$CONF_DIR" "$STATE_DIR"
    if [ ! -f "$SETTINGS" ]; then
        step "New settings in $SETTINGS"
        install -m 640 "$HERE/core.env" "$SETTINGS"
    fi
    chown root:"$USER_NAME" "$CONF_DIR" "$SETTINGS"
    chmod 750 "$CONF_DIR"
    chmod 640 "$SETTINGS"
    if [ -n "$IMPORT_FROM" ]; then
        import_database
    fi
    chown -R "$USER_NAME":"$USER_NAME" "$STATE_DIR"
}

# Copies a database (with its journal, if any) to the path of core.env.
# The measures file is not imported (ADR 0033): the Core starts it empty.
import_database() {
    local source db
    source=$IMPORT_FROM
    [ -d "$source" ] && source=$source/osmiracore.db
    [ -f "$source" ] || die "no database at $source"
    db=$(setting OSMIRACORE_DB_PATH)
    [ -n "$db" ] || die "OSMIRACORE_DB_PATH is not set in $SETTINGS"
    [ ! -e "$db" ] || die "$db exists already: not overwritten"
    step "Database taken from $source"
    mkdir -p "$(dirname "$db")"
    cp "$source" "$db"
    for suffix in -journal -wal -shm; do
        [ ! -f "$source$suffix" ] || cp "$source$suffix" "$db$suffix"
    done
}

# A consistent copy of the database (the measures file is not copied,
# ADR 0033) (SQLite backup API: a journal left by a
# crash is taken into account), before an update.
backup_database() {
    local db target
    db=$(setting OSMIRACORE_DB_PATH)
    [ -n "$db" ] && [ -f "$db" ] || { echo "No database to back up yet."; return 0; }
    mkdir -p "$BACKUP_DIR"
    target=$BACKUP_DIR/osmiracore-$(date +%Y%m%d-%H%M%S).db
    step "Backup of the database: $target"
    python3 - "$db" "$target" <<'PY'
import sqlite3, sys
source, target = sqlite3.connect(sys.argv[1]), sqlite3.connect(sys.argv[2])
with target:
    source.backup(target)
source.close()
target.close()
PY
    # The newest ones are kept.
    ls -1t "$BACKUP_DIR"/osmiracore-*.db | tail -n +$((BACKUPS_KEPT + 1)) | xargs -r rm -f
    chown -R "$USER_NAME":"$USER_NAME" "$BACKUP_DIR"
}

# Waits until the API answers.
check_health() {
    local host port url
    host=$(setting UVICORN_HOST)
    port=$(setting UVICORN_PORT)
    [ -z "$host" ] || [ "$host" = 0.0.0.0 ] && host=127.0.0.1
    url="http://$host:${port:-8000}/api/health"
    for _ in $(seq 30); do
        if python3 -c "import urllib.request; urllib.request.urlopen('$url', timeout=2)" 2>/dev/null; then
            echo "API answers: $url"
            return 0
        fi
        sleep 1
    done
    echo "warning: no answer from $url after 30 s" >&2
    return 1
}

show_status() {
    if ! installed; then echo "$SERVICE is not installed."; return; fi
    systemctl --no-pager --lines=0 status "$SERVICE" || true
    check_health || true
    journalctl -u "$SERVICE" -n 10 --no-pager -o cat || true
}

[ "$ACTION" = status ] && { show_status; exit 0; }
[ "$(id -u)" -eq 0 ] || die "run as root (sudo)"

case $ACTION in
    install)
        installed && die "$SERVICE is already installed: use update"
        check_no_hand_started_core
        install_program
        install_system_files
        install_data
        step "Starting $SERVICE"
        systemctl enable --now "$SERVICE"
        ;;
    update)
        installed || die "$SERVICE is not installed: use install"
        [ -z "$IMPORT_FROM" ] || die "--import-from is for the first install only"
        step "Stopping $SERVICE"
        systemctl stop "$SERVICE"
        backup_database
        install_program
        install_system_files
        install_data
        step "Starting $SERVICE"
        systemctl start "$SERVICE"
        ;;
    uninstall)
        if installed; then
            step "Removing $SERVICE"
            systemctl disable --now "$SERVICE" || true
            rm -f "$UNIT"
            systemctl daemon-reload
        fi
        # Only the Core's files: the agent may be installed in /opt/osmira too.
        rm -rf "$VENV"
        rmdir --ignore-fail-on-non-empty "$PROGRAM_DIR" 2>/dev/null || true
        echo "$CONF_DIR and $STATE_DIR are kept (settings, database, backups). The user $USER_NAME is kept."
        exit 0
        ;;
    *) usage 1 ;;
esac
show_status
