# 0028 — The Core as a systemd service, laid out like the future .deb and Docker image

- Status: Accepted, partly superseded by [ADR 0033](0033-measures-database.md)
  (the backup no longer holds the measurements)
- Date: 2026-12-13

## Context
The Core is started by hand (`uv run uvicorn …`) from a copy of the
repository in a person's home, its database next to the code, its log in a
file of that copy: it does not start again after a reboot (the dev Core
stayed down after one) or a crash, and each update means copying the
database by hand first. The Core will later be shipped as a `.deb` package,
then as a Docker image: what is chosen now must lead to both without a
second migration. The agent already has its service (ADR 0026).

## Decision
1. **systemd service `osmira-core`**, started at boot after the network,
   restarted 5 s after a failure, run as the **system user `osmira`**, the
   agent's (ADR 0026) but without its groups: the Core uses no device. The
   Core and an agent may run on the same machine.
2. **Layout (FHS), next to the agent's without touching it**:
   - `/opt/osmira/core-venv`: virtual environment on **Debian's `python3`**,
     the Core and `osmira-drivers` installed non-editable exactly from
     `core/uv.lock`;
   - `/etc/osmira/core.env` (root, readable by `osmira`; a conffile of the
     package: never overwritten by an update);
   - `/var/lib/osmira-core` (`StateDirectory`): the SQLite database,
     `backups/`;
   - log: the journal (`journalctl -u osmira-core`);
   - unit in `/usr/lib/systemd/system`, user in
     `/usr/lib/sysusers.d/osmira-core.conf`.
   Each installer removes only its own files from `/opt/osmira`.
3. **Settings are environment variables only**, in `core.env` read by
   systemd (`EnvironmentFile`): `OSMIRACORE_*` (already read by the Core)
   and `UVICORN_HOST`, `UVICORN_PORT` (read by uvicorn itself). No settings
   file format of our own: Docker takes the same file (`env_file`).
   Default: listen on `0.0.0.0:8000`, as before.
4. **One data folder**: everything the Core writes is in
   `/var/lib/osmira-core`; in Docker it becomes one volume.
5. **Backup at each update**: the service is stopped, the database copied
   with SQLite's backup API to `backups/osmiracore-<date>.db` (the 5 newest
   kept), then the new version starts on it. No migrations: when the model
   changes, the database is recreated (ADR 0008).
6. **Until the package: `core/linux/install.sh`** (`install`, `update`,
   `uninstall`, `status`), run from a copy of the repository (`git archive`
   of `main` sent to the server; no git nor GitHub access there);
   `--import-from` takes the database of a Core started by hand. Checked in
   CI (job `core-service`).

## Toward the package and the image
| Now (script) | `.deb` | Docker |
|---|---|---|
| venv built on the server from `core/uv.lock` | same venv, built in CI | same venv in a Debian slim image |
| `/etc/osmira/core.env` written once | conffile | `env_file:` |
| `/var/lib/osmira-core` | same | volume at the same path |
| `osmira-core.service` | shipped as is | `CMD uvicorn osmiracore.main:app` |
| steps of `install.sh` | `postinst` (user, enable) | `Dockerfile` |
| backup in `update` | `preinst` on upgrade | before pulling a new image (documented) |

## Rejected options
- **A TOML settings file like the agent's**: one format for both, but code
  to add in the Core, and Docker would still want environment variables.
- **A tree of its own (`/opt/osmiracore`, user `osmiracore`)**: fully
  separate, but two conventions to keep, and two users on a machine running
  both.
- **`git clone` on the server**: easy updates, but the server needs access
  to the repository, and it leads away from the package.
- **No backup, by hand**: an update may need a database recreated; the old
  one must be at hand without having thought of it before.

## Consequences
- The dev Core moves from `~/osmira/core` to the service, its database
  imported.
- HTTPS, a reverse proxy and authentication stay out of scope: on
  `0.0.0.0` the Core must stay on a private network or a VPN.
- Debian's `python3` changes only with a Debian release: the environment is
  rebuilt then (`install.sh update`).
