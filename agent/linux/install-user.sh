#!/usr/bin/env bash
# Installs, updates or removes the Osmira agent with OsmiraCam for one user
# of a Linux desktop (ADR 0034): pictures in mpv windows (osmiracam-window),
# no root, no service. The agent is started by hand in the desktop session;
# closing a window stops it.
#
# Run as the desktop user (not root), from an extracted copy of the
# repository (no git needed), with uv installed (https://docs.astral.sh/uv/),
# Debian's python3 and mpv (sudo apt install mpv).
#
#   ~/.local/share/osmira/venv        agent and OsmiraCam, non-editable, exactly from uv.lock
#   ~/.local/bin/osmira-agent         launcher (the agent on the settings below)
#   ~/.config/osmira/agent.toml       settings (written at the first install only)
#   ~/.local/state/osmira             node_id, stored configuration, instances, logs/ (kept)
#
# Examples:
#   agent/linux/install-user.sh install --core-url http://10.7.1.211:8000 --label "Laptop 1"
#   agent/linux/install-user.sh update
#   agent/linux/install-user.sh uninstall             # keeps the settings and the state
# Then, in the desktop session: osmira-agent (Ctrl+C or close a window to stop).
set -euo pipefail

DATA_DIR=${XDG_DATA_HOME:-$HOME/.local/share}/osmira
VENV=$DATA_DIR/venv
CONF_DIR=${XDG_CONFIG_HOME:-$HOME/.config}/osmira
SETTINGS=$CONF_DIR/agent.toml
STATE_DIR=${XDG_STATE_HOME:-$HOME/.local/state}/osmira
LAUNCHER=$HOME/.local/bin/osmira-agent

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)

usage() {
    sed -n '2,21p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
    exit "${1:-0}"
}

ACTION=${1:-}
[ -n "$ACTION" ] || usage 1
shift
CORE_URL="" LABEL="" MPV="" UV=""
while [ $# -gt 0 ]; do
    case $1 in
        --core-url) CORE_URL=$2; shift 2 ;;
        --label) LABEL=$2; shift 2 ;;
        # Another mpv than the one in the PATH (written in the settings).
        --mpv) MPV=$2; shift 2 ;;
        --uv) UV=$2; shift 2 ;;
        -h|--help) usage 0 ;;
        *) echo "unknown option: $1" >&2; usage 1 ;;
    esac
done

step() { echo "== $*"; }
die() { echo "error: $*" >&2; exit 1; }

installed() { [ -x "$VENV/bin/osmira-agent" ]; }

find_uv() {
    if [ -n "$UV" ]; then echo "$UV"; return; fi
    if command -v uv >/dev/null; then command -v uv; return; fi
    [ -x "$HOME/.local/bin/uv" ] && { echo "$HOME/.local/bin/uv"; return; }
    die "uv not found: install it (https://docs.astral.sh/uv/) or give --uv"
}

check_mpv() {
    local mpv=${MPV:-mpv}
    command -v "$mpv" >/dev/null || die "$mpv not found: sudo apt install mpv (or give --mpv)"
}

# The venv cannot be replaced under a running agent.
check_not_running() {
    if pgrep -u "$(id -u)" -f "$VENV/bin/osmira-agent" >/dev/null; then
        die "the agent is running: stop it first (Ctrl+C in its terminal, or close its window)"
    fi
}

# Agent and OsmiraCam copied into a virtual environment on Debian's python3,
# exactly as uv.lock says.
install_program() {
    local uv requirements
    uv=$(find_uv)
    step "Agent and OsmiraCam in $VENV (Debian's python3, from uv.lock, not editable)"
    mkdir -p "$DATA_DIR"
    rm -rf "$VENV"
    UV_PYTHON_DOWNLOADS=never "$uv" venv --quiet --python /usr/bin/python3 "$VENV"
    requirements=$(mktemp)
    # From the repository: the list names its packages by relative path (./agent).
    (
        cd "$REPO"
        "$uv" export --quiet --frozen --no-dev --no-editable \
            --package osmiracam --output-file "$requirements"
        # --no-sources: the workspace would install the agent as editable,
        # pointing to this folder instead of a copy.
        UV_LINK_MODE=copy "$uv" pip install --quiet --no-sources --python "$VENV/bin/python" \
            --requirement "$requirements"
    )
    rm -f "$requirements"
    "$VENV/bin/python" -c "import osmira_agent, osmiracam"
}

# The venv first in the PATH: a bare "osmiracam-window" in the settings is
# found there.
install_launcher() {
    step "Launcher $LAUNCHER"
    mkdir -p "$(dirname "$LAUNCHER")"
    cat > "$LAUNCHER" <<EOF
#!/bin/sh
# Osmira agent of this desktop (agent/linux/install-user.sh).
PATH="$VENV/bin:\$PATH" exec "$VENV/bin/osmira-agent" -c "$SETTINGS" "\$@"
EOF
    chmod 755 "$LAUNCHER"
    case ":$PATH:" in
        *":$(dirname "$LAUNCHER"):"*) ;;
        *) echo "note: $(dirname "$LAUNCHER") is not in your PATH: start $LAUNCHER" ;;
    esac
}

set_toml() { python3 "$HERE/set_toml.py" "$SETTINGS" "$@"; }

# agent.toml is only written at the first install. Not agent.toml.example:
# its [osmiracam.player.general] keys are the C player's.
install_data() {
    mkdir -p "$CONF_DIR" "$STATE_DIR"
    if [ ! -f "$SETTINGS" ]; then
        [ -n "$CORE_URL" ] || die "first install: give --core-url"
        step "New settings in $SETTINGS"
        cat > "$SETTINGS" <<'EOF'
# Osmira agent of a Linux desktop (agent/linux/install-user.sh, ADR 0034).
# All settings: agent/agent.toml.example and modules/osmiracam/desktop.md.
# After a change: stop the agent, start it again.

# Address of OsmiraCore (through NetBird if remote).
core_url = ""
# Name of this node in the Core, unique among nodes (default: the hostname).
# label = ""
state_dir = ""
log_dir = ""

[osmiracam.control]
enabled = true
# A long press on a preset button stores the preset: it OVERWRITES the
# camera's preset.
allow_preset_store = false

[osmiracam.player]
# One mpv window per output (modules/osmiracam/desktop.md).
binary = ""
slots = 4
http_port = 8081

[osmiracam.player.general]
# Closing a window stops the agent (cameras stopped first, then the windows).
quit_parent_on_close = "1"
# Extra mpv options, e.g. "--fullscreen --screen=1".
# mpv_options = ""
EOF
        set_toml "" core_url "$CORE_URL"
        [ -z "$LABEL" ] || set_toml "" label "$LABEL"
        set_toml "" state_dir "$STATE_DIR"
        set_toml "" log_dir "$STATE_DIR/logs"
        set_toml osmiracam.player binary "$VENV/bin/osmiracam-window"
        [ -z "$MPV" ] || set_toml osmiracam.player.general mpv "$MPV"
    elif [ -n "$CORE_URL$LABEL$MPV" ]; then
        echo "warning: $SETTINGS exists: --core-url, --label and --mpv are ignored (edit it)" >&2
    fi
    chmod 700 "$CONF_DIR"
    chmod 600 "$SETTINGS"
}

[ "$(id -u)" -ne 0 ] || die "run as the desktop user, not root (install.sh is the service install)"

case $ACTION in
    install)
        installed && die "already installed in $VENV: use update"
        check_mpv
        install_program
        install_launcher
        install_data
        ;;
    update)
        installed || die "not installed: use install"
        check_not_running
        check_mpv
        install_program
        install_launcher
        install_data
        ;;
    uninstall)
        check_not_running
        step "Removing $VENV and $LAUNCHER"
        rm -rf "$VENV" "$LAUNCHER"
        rmdir --ignore-fail-on-non-empty "$DATA_DIR" 2>/dev/null || true
        echo "$CONF_DIR and $STATE_DIR are kept (settings, node id)."
        exit 0
        ;;
    *) usage 1 ;;
esac
echo "Done. Start the agent in the desktop session: osmira-agent"
