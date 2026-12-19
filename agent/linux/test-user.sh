#!/usr/bin/env bash
# Checks install-user.sh end to end as a normal user (CI: ubuntu-latest, no
# screen). Everything goes in a temporary HOME; mpv is a fake (no window is
# opened: without the Core the agent runs no instance).
#
# refused without mpv -> install (Core unreachable on purpose) -> the
# launcher starts the agent, which writes its state -> Ctrl+C stops it
# cleanly -> update refused while it runs, then keeps settings and node id ->
# uninstall keeps settings and state.
set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
UV=${UV:-$(command -v uv)}
WORK=$(mktemp -d)
trap 'kill "$AGENT" 2>/dev/null || true; rm -rf "$WORK"' EXIT
AGENT=""
# uv keeps its cache in the real home: a temporary one would download all again.
UV_CACHE_DIR=${UV_CACHE_DIR:-$("$UV" cache dir)}
export UV_CACHE_DIR
export HOME=$WORK/home
unset XDG_DATA_HOME XDG_CONFIG_HOME XDG_STATE_HOME
mkdir -p "$HOME"
cd /   # install-user.sh must not depend on the current folder

SETTINGS=$HOME/.config/osmira/agent.toml
STATE=$HOME/.local/state/osmira
LAUNCHER=$HOME/.local/bin/osmira-agent
FAKE_MPV=$WORK/mpv
printf '#!/bin/sh\nexit 0\n' > "$FAKE_MPV"
chmod 755 "$FAKE_MPV"

ok() { echo "ok: $*"; }
fail() {
    echo "FAILED: $*" >&2
    tail -n 40 "$STATE/logs/agent.log" >&2 2>/dev/null || true
    exit 1
}
check() { local what=$1; shift; "$@" || fail "$what"; ok "$what"; }
refused() { local what=$1; shift; if "$@" >/dev/null 2>&1; then fail "$what"; fi; ok "$what"; }
wait_for() {
    local what=$1 seconds=$2; shift 2
    for _ in $(seq $((seconds * 2))); do "$@" && { ok "$what"; return; }; sleep 0.5; done
    fail "$what (after $seconds s)"
}
setting() {
    python3 -c "import tomllib, sys
d = tomllib.load(open(sys.argv[1], 'rb'))
for k in sys.argv[2].split('.'): d = d[k]
print(d)" "$SETTINGS" "$1"
}
start_agent() {
    "$LAUNCHER" > "$WORK/agent.out" 2>&1 &
    AGENT=$!
}
logged() { grep -q "$1" "$STATE/logs/agent.log"; }

refused "refused without mpv" "$HERE/install-user.sh" install --core-url http://127.0.0.1:9 \
    --mpv "$WORK/no-mpv" --uv "$UV"
if sudo -n true 2>/dev/null; then
    refused "refused as root" sudo -n "$HERE/install-user.sh" install --core-url http://127.0.0.1:9
fi

# Port 9 (discard): nothing answers, the agent runs on without the Core.
"$HERE/install-user.sh" install --core-url http://127.0.0.1:9 --label ci-user \
    --mpv "$FAKE_MPV" --uv "$UV"

check "launcher installed" test -x "$LAUNCHER"
check "settings for this user only" test "$(stat -c %a "$SETTINGS")" = 600
check "core_url and label" test "$(setting core_url) $(setting label)" = "http://127.0.0.1:9 ci-user"
check "state in ~/.local/state" test "$(setting state_dir)" = "$STATE"
check "engine osmiracam-window of the venv" \
    test "$(setting osmiracam.player.binary)" = "$HOME/.local/share/osmira/venv/bin/osmiracam-window"
check "engine installed" test -x "$(setting osmiracam.player.binary)"
check "closing a window stops the agent" test "$(setting osmiracam.player.general.quit_parent_on_close)" = 1
check "mpv given" test "$(setting osmiracam.player.general.mpv)" = "$FAKE_MPV"
check "launcher --help" "$LAUNCHER" --help

start_agent
wait_for "status.json written" 60 test -f "$STATE/status.json"
check "Core unreachable reported" python3 -c "import json; assert json.load(open('$STATE/status.json'))['core_reached'] is False"
check "node id drawn" test -s "$STATE/node_id"
node_id=$(cat "$STATE/node_id")
refused "update refused while the agent runs" "$HERE/install-user.sh" update --mpv "$FAKE_MPV" --uv "$UV"

kill -INT "$AGENT"
wait_for "Ctrl+C stops the agent" 20 bash -c "! kill -0 $AGENT 2>/dev/null"
check "stopped cleanly" logged "stopping"
AGENT=""

before=$(sha256sum < "$SETTINGS")
"$HERE/install-user.sh" update --mpv "$FAKE_MPV" --uv "$UV"
check "settings kept by update" test "$(sha256sum < "$SETTINGS")" = "$before"
rm "$STATE/status.json"
start_agent
wait_for "agent started again" 60 test -f "$STATE/status.json"
check "node id kept by update" test "$(cat "$STATE/node_id")" = "$node_id"
kill -INT "$AGENT"
wait_for "agent stopped" 20 bash -c "! kill -0 $AGENT 2>/dev/null"
AGENT=""

"$HERE/install-user.sh" uninstall
check "program removed" test ! -e "$HOME/.local/share/osmira/venv"
check "launcher removed" test ! -e "$LAUNCHER"
check "settings kept" test -f "$SETTINGS"
check "node id kept" test "$(cat "$STATE/node_id")" = "$node_id"
echo "All checks passed."
