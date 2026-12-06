# Backup and restore

## What to back up

Everything lives in `/opt/usamv/data`. `usamv backup` makes a consistent archive of what
cannot be recreated:

* database (online SQLite snapshot): accounts, devices + their credentials and names,
  playlists, schedules, settings
* uploaded media (originals and prepared images)
* `.env`

Renders and the piece cache are **not** included – they are rebuilt automatically after a restore.

```bash
usamv backup                 # -> /opt/usamv/backups/usamv-YYYYMMDD-HHMMSS.tar.gz
usamv backup /mnt/nas/usamv  # other destination
```

Suggested nightly cron (keeps 14 days):
```cron
30 3 * * * /usr/local/bin/usamv backup /opt/usamv/backups >/dev/null && find /opt/usamv/backups -name 'usamv-*.tar.gz' -mtime +14 -delete
```
Copy the archives off the server as well (they contain device credentials: store them privately).

## Restore

```bash
usamv restore /opt/usamv/backups/usamv-20261206-002645.tar.gz
```
Stops the stack, moves the current `data/` aside to `data.before-restore.<time>`, extracts,
starts again. Mini PCs keep working without reinstalling (their credentials are in the DB).
Until playlists are re-rendered (seconds to minutes) the TVs show the default screen.

Restoring on a **new server**: install as in DEPLOYMENT.md, copy the archive, run `usamv restore …`,
point DNS at the new server and obtain the certificate.

## Verified

2026-12-06: backup (155 MB with test media) restored into a separate instance:
`PRAGMA integrity_check = ok`, all users, 14 devices with credentials and names, media,
playlists and schedules present; web health check OK.

## Screen sharing

The sharing history, laptops and their approvals live in the same database and are included in
`usamv backup`. No video is ever stored, so there is nothing else to back up. After a restore,
laptops keep working (their tokens are in the database).
