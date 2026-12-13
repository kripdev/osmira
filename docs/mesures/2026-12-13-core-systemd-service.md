# Measurements — the Core as a systemd service on osmiracore-dev (2026-12-13)

First run of `core/linux/install.sh` (ADR 0028) on the dev Core, after
PR #111 was merged (main `1e0d051`).

## Setup

- osmiracore-dev: Debian VM (amd64), Debian's Python 3.13.5, uv 0.13.13.
- Before: the Core started by hand (`nohup uv run uvicorn …`) from a copy of
  the repository in the home folder, database in `~/osmira/core`, log in
  `~/osmira/core.log`. The VM had rebooted the same day and the Core had
  stayed down until started again by hand.
- Code sent with `git archive` of `main`, extracted in `~/osmira-release`.
- Safety copy of the database first (SQLite backup API, 36.6 MB), then the
  hand-started Core stopped (SIGINT), then
  `sudo core/linux/install.sh install --import-from ~/osmira/core`.

## Results

| Check | Result |
|---|---|
| Install (venv on Debian's python3, user `osmira` created, unit, `core.env`) | OK, API answering right after the start |
| Data taken over | OK: 3 nodes, 10 sources, 3 instances, as before |
| Agent of win10gpu (`node-shp4mu`) | reconnected by itself (events, config `304`, status) |
| Process | `uvicorn` from `/opt/osmira/core-venv`, as `osmira` |
| `/etc/osmira/core.env` | `root:osmira 640` |
| `/var/lib/osmira-core/osmiracore.db` | owned by `osmira` |
| Reboot | VM up at 16:15:21, service active at 16:15:22 without any login, API answering, agent reconnected |

## Left

- The copy `~/osmira` on osmiracore-dev is no longer used (kept for now,
  with the safety copy `~/osmira-core-20261213-before-service.db`).
- First `update` with its backup: at the next deployment.
