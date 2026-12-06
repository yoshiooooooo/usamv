"""Keeps playlist versions and renders in step with playlists, media and settings."""
import json
import shutil
import time

from . import config, db, specs
from .timeline import cut_n


def sync_playlist(conn, pl_id, settings=None, now=None, priority=6):
    now = now or time.time()
    settings = settings or db.get_settings(conn)
    pl = conn.execute("SELECT * FROM playlists WHERE id=?", (pl_id,)).fetchone()
    if pl is None:
        return "missing"
    spec, h = specs.build_spec(conn, specs.playlist_items(conn, pl, settings), settings)
    if spec is None:
        return h  # reason
    r = conn.execute("SELECT status FROM renders WHERE hash=?", (h,)).fetchone()
    if r is None:
        conn.execute("INSERT INTO renders(hash,spec,status,created) VALUES(?,?,?,?)",
                     (h, json.dumps(spec), "queued", now))
        db.queue_job(conn, "render", h, priority)
    elif r["status"] == "failed":
        pass  # stays failed until content changes or an admin retries
    elif r["status"] in ("queued", "running"):
        db.queue_job(conn, "render", h, priority)
    ready = r is not None and r["status"] == "ready"
    latest = conn.execute("SELECT * FROM playlist_versions WHERE playlist_id=? ORDER BY id DESC LIMIT 1",
                          (pl_id,)).fetchone()
    if latest and latest["render_hash"] == h:
        if ready and latest["ready_n"] is None:
            conn.execute("UPDATE playlist_versions SET ready_n=? WHERE id=?", (cut_n(now), latest["id"]))
        return "ok"
    conn.execute("INSERT INTO playlist_versions(playlist_id,render_hash,created,ready_n) VALUES(?,?,?,?)",
                 (pl_id, h, now, cut_n(now) if ready else None))
    return "ok"


def assigned_playlists(conn):
    return {r[0] for r in conn.execute(
        "SELECT DISTINCT a.playlist_id FROM assignments a JOIN assignment_devices d ON d.assignment_id=a.id "
        "WHERE a.ended=0 AND d.until_n IS NULL")}


def sync_all(conn, now=None):
    settings = db.get_settings(conn)
    busy = assigned_playlists(conn)
    for (pid,) in conn.execute("SELECT id FROM playlists").fetchall():
        prio = 1 if pid == config.DEFAULT_PLAYLIST_ID else (3 if pid in busy else 6)
        if pid.startswith(config.ID_PLAYLIST_PREFIX):
            prio = 1 if (settings.get("test_mode") or {}).get("start_n") is not None and \
                not (settings.get("test_mode") or {}).get("end_n") else 4
        sync_playlist(conn, pid, settings, now, prio)


def mark_render_ready(conn, h, now=None):
    now = now or time.time()
    conn.execute("UPDATE playlist_versions SET ready_n=? WHERE render_hash=? AND ready_n IS NULL",
                 (cut_n(now), h))


def gc(conn, now=None, grace_s=1200):
    """Drop playlist versions/renders nobody can reach any more."""
    now = now or time.time()
    horizon = cut_n(now - grace_s)
    keep_versions = set()
    for (pid,) in conn.execute("SELECT DISTINCT playlist_id FROM playlist_versions").fetchall():
        vs = conn.execute("SELECT * FROM playlist_versions WHERE playlist_id=? ORDER BY id", (pid,)).fetchall()
        if not conn.execute("SELECT 1 FROM playlists WHERE id=?", (pid,)).fetchone():
            # playlist deleted: keep only during grace (devices may still list old segments)
            last_ready = max((v["ready_n"] or 0 for v in vs), default=0)
            if last_ready and now - (config.EPOCH + last_ready * config.SEG_DUR) < grace_s * 2:
                keep_versions.update(v["id"] for v in vs)
            continue
        ready = [v for v in vs if v["ready_n"] is not None]
        keep_versions.add(vs[-1]["id"])
        if ready:
            keep_versions.add(ready[-1]["id"])
            for prev, nxt in zip(ready, ready[1:]):
                if nxt["ready_n"] > horizon:
                    keep_versions.add(prev["id"])
    all_ids = [r[0] for r in conn.execute("SELECT id FROM playlist_versions")]
    for vid in all_ids:
        if vid not in keep_versions:
            conn.execute("DELETE FROM playlist_versions WHERE id=?", (vid,))
    used = {r[0] for r in conn.execute("SELECT DISTINCT render_hash FROM playlist_versions")}
    removed = 0
    for r in conn.execute("SELECT hash,status FROM renders").fetchall():
        if r["hash"] in used or r["status"] == "running":
            continue
        conn.execute("DELETE FROM renders WHERE hash=?", (r["hash"],))
        conn.execute("DELETE FROM jobs WHERE type='render' AND key=? AND status IN ('queued','failed','done')",
                     (r["hash"],))
        shutil.rmtree(config.RENDER_DIR / r["hash"], ignore_errors=True)
        removed += 1
    # assignment rows that ended long ago
    conn.execute("DELETE FROM assignment_devices WHERE until_n IS NOT NULL AND until_n < ?", (horizon,))
    conn.execute("DELETE FROM assignments WHERE id NOT IN (SELECT assignment_id FROM assignment_devices)")
    conn.execute("DELETE FROM jobs WHERE status IN ('done','failed') AND updated < ?", (now - 7 * 86400,))
    conn.execute("DELETE FROM sessions WHERE expires < ?", (now,))
    conn.execute("DELETE FROM enroll_requests WHERE created < ? AND status != 'pending'", (now - 7 * 86400,))
    conn.execute("UPDATE enroll_requests SET status='expired' WHERE status='pending' AND created < ?",
                 (now - 2 * 86400,))
    return removed
