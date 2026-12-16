#!/usr/bin/env bash
# Checks install.sh end to end on a machine with systemd and no Core
# installed (CI: ubuntu-latest). Run as root. Leaves /etc/osmira and
# /var/lib/osmira-core.
#
# install --import-from (a database made by a Core started by hand) -> the
# API answers, as osmira, with the imported data -> killed, systemd starts
# it again -> update backs the database up and keeps it -> uninstall keeps
# the data.
set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
UV=${UV:-$(command -v uv)}
STATE=/var/lib/osmira-core
DB=$STATE/osmiracore.db
API=http://127.0.0.1:8000/api
cd /   # install.sh must not depend on the current folder

ok() { echo "ok: $*"; }
fail() {
    echo "FAILED: $*" >&2
    journalctl -u osmira-core -n 40 --no-pager >&2 || true
    exit 1
}
check() { local what=$1; shift; "$@" || fail "$what"; ok "$what"; }
wait_for() {
    local what=$1 seconds=$2; shift 2
    for _ in $(seq $((seconds * 2))); do "$@" && { ok "$what"; return; }; sleep 0.5; done
    fail "$what (after $seconds s)"
}
main_pid() { systemctl show -p MainPID --value osmira-core; }
get() { python3 -c "import sys, urllib.request; sys.stdout.write(urllib.request.urlopen('$API/$1', timeout=2).read().decode())"; }
answers() { get health >/dev/null 2>&1; }
has_node() { get nodes | grep -q '"node-c2test"'; }

# A database made by a Core started by hand, with one node announced.
hand=$(mktemp -d)
(
    cd "$HERE/.."
    OSMIRACORE_DB_PATH=$hand/osmiracore.db OSMIRACORE_SRT_COLLECTOR=0 "$UV" run --frozen python - <<'PY'
from fastapi.testclient import TestClient
from osmiracore.main import create_app

with TestClient(create_app()) as client:
    client.post("/api/nodes/node-c2test/announce", json={"label": "ci-node"}).raise_for_status()
PY
)
check "database made by hand" test -s "$hand/osmiracore.db"

"$HERE/install.sh" install --import-from "$hand" --uv "$UV"

check "service active" systemctl is-active --quiet osmira-core
check "service enabled at boot" systemctl is-enabled --quiet osmira-core
check "runs as osmira" test "$(ps -o user= -p "$(main_pid)")" = osmira
check "settings readable by osmira only" test "$(stat -c %U:%G:%a /etc/osmira/core.env)" = root:osmira:640
check "database owned by osmira" test "$(stat -c %U "$DB")" = osmira
wait_for "API answers" 30 answers
check "imported node served" has_node
check "measures file made by the Core" test "$(stat -c %U "$STATE/osmiracore-measures.db")" = osmira

first=$(main_pid)
kill -9 "$first"
wait_for "Core killed, started again by systemd" 30 \
    bash -c "p=\$(systemctl show -p MainPID --value osmira-core); [ \"\$p\" != 0 ] && [ \"\$p\" != $first ]"
wait_for "API answers again" 30 answers

"$HERE/install.sh" update --uv "$UV"
check "active after update" systemctl is-active --quiet osmira-core
check "one backup made by update" test "$(find "$STATE/backups" -name 'osmiracore-*.db' | wc -l)" = 1
check "measures not backed up" test -z "$(find "$STATE/backups" -name '*measures*')"
check "backup holds the node" python3 -c "
import glob, sqlite3, sys
db = sqlite3.connect(glob.glob('$STATE/backups/osmiracore-*.db')[0])
sys.exit(0 if any('node-c2test' in str(row) for row in db.execute('select * from nodes')) else 1)"
wait_for "API answers after update" 30 answers
check "node kept by update" has_node

"$HERE/install.sh" uninstall
check "service removed" test ! -f /usr/lib/systemd/system/osmira-core.service
check "program removed" test ! -d /opt/osmira/core-venv
check "database kept by uninstall" test -s "$DB"
check "settings kept by uninstall" test -f /etc/osmira/core.env
echo "All checks passed."
