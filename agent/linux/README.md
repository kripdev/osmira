# The agent as a systemd service

Decision: [ADR 0026](../../docs/decisions/0026-agent-systemd-service.md).
For a Linux node: the Pi of an OsmiraCam position (Raspberry Pi OS Trixie),
or a Linux MediaMTX machine. Same layout as the future `.deb` package.

`install.sh` installs the agent as the service **osmira-agent**: started at
boot after the network, as the system user `osmira` (groups `video`,
`render`, `input`), restarted 5 s after a failure. A stop sends SIGTERM to
the agent only: it stops its instances itself (OsmiraCam: cameras first,
then the player).

| Path | Content | Update | Uninstall |
|---|---|---|---|
| `/opt/osmira/venv` | the agent and the module, copied exactly from `uv.lock`, on Debian's `python3` | rebuilt | removed |
| `/opt/osmira/bin/osmiracam-player` | the player, built on the node (or `--player`) | rebuilt | removed |
| `/etc/osmira/agent.toml` | settings (root, readable by `osmira`) | kept | **kept** |
| `/var/lib/osmira` | `node_id`, stored configuration, instances | kept | **kept** |
| journal | `journalctl -u osmira-agent` (in memory on Raspberry Pi OS: lost at reboot) | | |

Losing `/var/lib/osmira/node_id` would make the machine a new node in the
Core (ADR 0023).

## Install

Needs: `sudo`, [uv](https://docs.astral.sh/uv/), Debian's `python3` (and
`python3-dev`, `gcc` for the gamepad library), internet, and for OsmiraCam
the player's build packages (see its README). From a copy of the repository
(a tarball of a release is enough, no git):

```bash
sudo agent/linux/install.sh install --core-url http://10.7.1.211:8000 --label "Pi control 1"
```

An agent started by hand until now: stop it first, then take its settings
and state (the node keeps its id):

```bash
pkill -INT -f 'bin/osmira-agent'
sudo agent/linux/install.sh install --import-from ~/osmira/agent
```

`agent.toml` is only written at the first install (`state_dir` and the
player's `binary` set to the paths above). Later, `sudo nano
/etc/osmira/agent.toml`, then `sudo systemctl restart osmira-agent`.

Options: `--package` chooses the modules, separated by commas: default
`osmiracam`, `osmira-mediamtx` on a MediaMTX machine, several on one node
(`--package osmira-mediamtx,osmirabars`, ADR 0029); kept for the updates
(`/opt/osmira/package`), give it again to change the list. `--player
<file>` gives a player already built; `--uv <file>` if uv is not found.

## Use

```bash
sudo agent/linux/install.sh status         # service, Core reached, last log lines
sudo systemctl restart osmira-agent
journalctl -u osmira-agent -f
```

## Update and uninstall

```bash
sudo agent/linux/install.sh update         # from a newer copy of the repository
sudo agent/linux/install.sh uninstall      # /etc/osmira and /var/lib/osmira are kept
```

## Good to know

- **No stop is sent from outside after a brutal death of the agent**
  (killed, out of memory): it would cut another operator driving the same
  camera. The camera keeps moving (FR7, CR-N300: no watchdog) until someone
  takes it back; the agent runs again ~5 s later, and moving then releasing
  the stick sends the stop.
- A cloned SD card copies `/var/lib/osmira/node_id`: delete it on the clone
  before its first start.
- CI: job `linux-service` runs `test-service.sh` on `ubuntu-latest` with the
  mediamtx module (install, runs as `osmira`, SIGTERM stop, restart after a
  kill, update, uninstall). The Pi with OsmiraCam is checked on the bench.

## On a Linux desktop, for one user (no root)

Decision: [ADR 0034](../../docs/decisions/0034-osmiracam-window-engine.md).
A computer with a desktop (tested on Debian 13, X11) becomes an OsmiraCam
node: pictures in mpv windows (`osmiracam-window`,
[desktop.md](../../modules/osmiracam/desktop.md)). No service: the agent is
started by hand in the desktop session, and closing a window stops it.

Needs: [uv](https://docs.astral.sh/uv/), Debian's `python3` (and
`python3-dev`, `gcc` for the gamepad library), `mpv` (`sudo apt install mpv`).
As the desktop user, not root:

```bash
agent/linux/install-user.sh install --core-url http://10.7.1.211:8000 --label "Laptop 1"
osmira-agent        # in the desktop session; Ctrl+C or close a window to stop
agent/linux/install-user.sh update       # agent stopped first
agent/linux/install-user.sh uninstall    # settings and state are kept
```

| Path | Content | Update | Uninstall |
|---|---|---|---|
| `~/.local/share/osmira/venv` | the agent and OsmiraCam, copied exactly from `uv.lock` | rebuilt | removed |
| `~/.local/bin/osmira-agent` | launcher: the agent on the settings below | rewritten | removed |
| `~/.config/osmira/agent.toml` | settings (this user only), with `quit_parent_on_close = "1"` | kept | **kept** |
| `~/.local/state/osmira` | `node_id`, stored configuration, instances, `logs/agent.log` | kept | **kept** |

`agent.toml` is only written at the first install (`--core-url`, `--label`,
`--mpv`): an existing one is kept as it is. The gamepad LED rule (udev) is
not installed: it needs root, the LEDs simply stay as they are. CI: job
`linux-user` runs `test-user.sh` on `ubuntu-latest` (fake mpv, temporary
home).
