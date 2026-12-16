# 0033 — Measurements in their own SQLite file

- Status: Accepted
- Date: 2026-12-16
- Partly supersedes [ADR 0028](0028-core-systemd-service.md) (decision 5:
  the backup at each update no longer holds the measurements)

## Context
The Core keeps three tables of measurements: `srt_samples` (ADR 0010),
`instance_samples` and `node_metrics`, one row per link, instance or node
every 5 s, kept 7 days. They shared `osmiracore.db` with the configuration
(the audit of 2026-12-14, point B2):

- each `install.sh update` copied them into `backups/` (5 copies kept):
  large copies of data nobody restores;
- each status (every 5 s per node) wrote into the same file as the
  configuration edits, in SQLite's default journal mode: one writer at a
  time, readers waiting for it;
- the purge of old rows ran inside the SRT collector, only when a media
  server read directly by the Core gave samples: with servers read through
  their agent only (the bench), nothing was ever deleted.

## Decision
1. The measurements go to **`osmiracore-measures.db`**, next to the
   database (`OSMIRACORE_MEASURES_PATH` to put it elsewhere). The Core uses
   one session for both files (SQLAlchemy `binds`): no code reading or
   writing the tables changes, except a query that mixed both files.
2. The measures file is **neither backed up nor imported** by
   `install.sh`. Lost or deleted, the Core creates it empty at its next
   start: the history starts again, nothing else is lost.
3. **WAL** journal mode (`synchronous=NORMAL`) on both files: readers no
   longer wait for the writer.
4. **One purge task** of its own, at start then every hour, deletes the rows
   older than `OSMIRACORE_SRT_RETENTION_DAYS` (7 by default; the name is
   kept, it covers every measurement) from the three tables, whatever reads
   the media servers.
5. **No migration** (ADR 0008): at its first start, the new Core drops the
   three tables from `osmiracore.db` if they are there, then compacts the
   file (`VACUUM`), and says so in its log. The history kept before is lost
   (decision of 2026-12-16).

## Options set aside
- **Copy the old rows** into the new file: a migration for at most 7 days
  of history; dropped (decision of 2026-12-16).
- **One file, `ATTACH`**: one connection would hold both files; the writes
  of the statuses would still lock the configuration in the same
  transaction.
- **Rename the retention setting** (`…_MEASURES_RETENTION_DAYS`): kept as it
  is, its comment in `core.env` says it covers every measurement.

## Consequences
- `/var/lib/osmira-core` holds `osmiracore.db`, `osmiracore-measures.db`
  and their `-wal` / `-shm` files while the Core runs.
- The backups of `install.sh update` are small again.
- A future table joining configuration and measurements needs two queries
  (no join across the files).
