# OsmiraCore as a systemd service

Decision: [ADR 0028](../../docs/decisions/0028-core-systemd-service.md).
For the machine of the Core (Debian or Ubuntu with systemd). Same layout as
the future `.deb` package and Docker image.

`install.sh` installs the Core as the service **osmira-core**: started at
boot after the network, as the system user `osmira` (the agent's, without
its groups), restarted 5 s after a failure.

| Path | Content | Update | Uninstall |
|---|---|---|---|
| `/opt/osmira/core-venv` | the Core and the drivers, copied exactly from `core/uv.lock`, on Debian's `python3` | rebuilt | removed |
| `/etc/osmira/core.env` | settings (root, readable by `osmira`) | kept | **kept** |
| `/var/lib/osmira-core/osmiracore.db` | the database | backed up; recreated by hand when the model changes (no migrations) | **kept** |
| `/var/lib/osmira-core/osmiracore-measures.db` | the measurements: SRT, nodes, instances (ADR 0033) | **not** backed up; deleted, the Core starts it empty | **kept** |
| `/var/lib/osmira-core/backups/` | one copy before each update, the 5 newest kept | | **kept** |
| journal | `journalctl -u osmira-core` | | |

The agent may be installed on the same machine (`/opt/osmira/venv`,
`/var/lib/osmira`): each installer touches only its own files.

## Install

Needs: `sudo`, [uv](https://docs.astral.sh/uv/), Debian's `python3`,
internet. From a copy of the repository (no git needed on the server). From
your PC, `git archive` packs `main` as it is on GitHub:

```bash
git fetch && git archive --format=tar.gz -o osmira.tar.gz origin/main
scp osmira.tar.gz osmiracore-dev:
ssh osmiracore-dev
rm -rf ~/osmira-release && mkdir ~/osmira-release && tar -xzf osmira.tar.gz -C ~/osmira-release
sudo ~/osmira-release/core/linux/install.sh install
```

A Core started by hand until now: stop it first, then take its database
(nodes, sources, rights… are kept; agents reconnect by themselves):

```bash
pkill -INT -f 'uvicorn osmiracore.main:app'
sudo ~/osmira-release/core/linux/install.sh install --import-from ~/osmira/core
```

`--import-from` takes a folder holding `osmiracore.db` or the file itself,
and never overwrites a database already installed.

`core.env` is only written at the first install: database path, listening
address and port (`0.0.0.0:8000` by default), timings. Later, `sudo nano
/etc/osmira/core.env`, then `sudo systemctl restart osmira-core`. Option:
`--uv <file>` if uv is not found.

## Use

```bash
sudo ~/osmira-release/core/linux/install.sh status   # service, API answer, last log lines
sudo systemctl restart osmira-core
journalctl -u osmira-core -f
```

## Update and uninstall

Send a newer copy as above, then:

```bash
sudo ~/osmira-release/core/linux/install.sh update      # stop, backup, rebuild, start
sudo ~/osmira-release/core/linux/install.sh uninstall   # /etc/osmira and /var/lib/osmira-core are kept
```

To go back to a backup: `sudo systemctl stop osmira-core`, copy the file
from `backups/` over `osmiracore.db` (as `osmira`), install the matching
older copy of the repository with `update`.

## Good to know

- No strong authentication: on `0.0.0.0` the Core must stay on a private
  network or a VPN.
- CI: job `core-service` runs `test-service.sh` on `ubuntu-latest`
  (install with an imported database, runs as `osmira`, restart after a
  kill, update with backup, uninstall keeps the data).
