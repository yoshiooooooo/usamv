"""SQLite storage (WAL). One connection per process; all calls are short."""
import json
import sqlite3
import time

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, pw_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'admin', created REAL, pw_changed REAL);
CREATE TABLE IF NOT EXISTS sessions(
  id_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created REAL, last_seen REAL,
  expires REAL, ip TEXT, ua TEXT);
CREATE TABLE IF NOT EXISTS login_attempts(
  key TEXT PRIMARY KEY, fails INTEGER, lock_until REAL, last REAL);
CREATE TABLE IF NOT EXISTS devices(
  id TEXT PRIMARY KEY, num INTEGER, name TEXT, location TEXT, token_hash TEXT,
  enrolled_at REAL, hostname TEXT, machine_id TEXT, last_seen REAL, last_ip TEXT,
  health TEXT, player_version TEXT);
CREATE TABLE IF NOT EXISTS enroll_requests(
  id TEXT PRIMARY KEY, device_id TEXT, hostname TEXT, machine_id TEXT, secret_hash TEXT,
  ip TEXT, code TEXT, created REAL, status TEXT, note TEXT, decided REAL);
CREATE TABLE IF NOT EXISTS media(
  id TEXT PRIMARY KEY, kind TEXT, name TEXT, orig_name TEXT, ext TEXT, size INTEGER,
  status TEXT, error TEXT, width INTEGER, height INTEGER, duration REAL, fps REAL,
  has_audio INTEGER, hdr INTEGER, sha256 TEXT, created REAL);
CREATE TABLE IF NOT EXISTS uploads(
  id TEXT PRIMARY KEY, name TEXT, mime TEXT, size INTEGER, received INTEGER, created REAL);
CREATE TABLE IF NOT EXISTS playlists(
  id TEXT PRIMARY KEY, name TEXT, items TEXT, created REAL, updated REAL, system INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS renders(
  hash TEXT PRIMARY KEY, spec TEXT, status TEXT, progress REAL DEFAULT 0, error TEXT,
  segments INTEGER, seg_frames INTEGER, fps INTEGER, init_key TEXT, deltas TEXT,
  meta TEXT, created REAL, ready_at REAL);
CREATE TABLE IF NOT EXISTS playlist_versions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, playlist_id TEXT, render_hash TEXT,
  created REAL, ready_n INTEGER);
CREATE INDEX IF NOT EXISTS pv_pl ON playlist_versions(playlist_id);
CREATE TABLE IF NOT EXISTS assignments(
  id TEXT PRIMARY KEY, playlist_id TEXT, mode TEXT, from_date TEXT, to_date TEXT,
  days TEXT, start_time TEXT, end_time TEXT, created REAL, seq INTEGER, ended INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS assignment_devices(
  assignment_id TEXT, device_id TEXT, from_n INTEGER, until_n INTEGER,
  PRIMARY KEY(assignment_id, device_id));
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT, key TEXT, status TEXT, progress REAL DEFAULT 0,
  error TEXT, attempts INTEGER DEFAULT 0, priority INTEGER DEFAULT 5, created REAL, updated REAL);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status, priority, id);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, level TEXT, source TEXT, device_id TEXT, message TEXT);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT, updated REAL);
-- screen sharing from professors' laptops (metadata only: no video, audio or images are stored)
CREATE TABLE IF NOT EXISTS laptops(
  id TEXT PRIMARY KEY, num INTEGER, name TEXT, hostname TEXT, win_user TEXT, machine_id TEXT,
  token_hash TEXT, created REAL, last_seen REAL, last_ip TEXT, version TEXT, revoked INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS laptop_requests(
  id TEXT PRIMARY KEY, hostname TEXT, win_user TEXT, machine_id TEXT, secret_hash TEXT, ip TEXT,
  code TEXT, created REAL, status TEXT, note TEXT, decided REAL, laptop_id TEXT);
CREATE TABLE IF NOT EXISTS share_sessions(
  id TEXT PRIMARY KEY, client_req TEXT, laptop_id TEXT, laptop_name TEXT, hostname TEXT, win_user TEXT,
  ip TEXT, app_version TEXT, status TEXT, outcome TEXT, created REAL, started REAL, ended REAL,
  last_seen REAL, end_reason TEXT, ended_by TEXT, errors TEXT, stats TEXT, bytes_in INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS share_sessions_created ON share_sessions(created);
CREATE UNIQUE INDEX IF NOT EXISTS share_sessions_req ON share_sessions(laptop_id, client_req);
CREATE TABLE IF NOT EXISTS share_session_devices(
  session_id TEXT, device_id TEXT, device_name TEXT, released REAL, first_connected REAL,
  last_disconnected REAL, connected_s REAL DEFAULT 0, PRIMARY KEY(session_id, device_id));
CREATE INDEX IF NOT EXISTS ssd_device ON share_session_devices(device_id);
CREATE TABLE IF NOT EXISTS share_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, device_id TEXT, ts REAL, event TEXT,
  detail TEXT, username TEXT);
CREATE INDEX IF NOT EXISTS share_events_session ON share_events(session_id);
"""


def connect():
    config.ensure_dirs()
    conn = sqlite3.connect(str(config.DB_PATH), timeout=10, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(sessions)")}
    if "admin_until" not in cols:  # separate Administrare unlock (added in 1.1)
        conn.execute("ALTER TABLE sessions ADD COLUMN admin_until REAL")
    mcols = {r[1] for r in conn.execute("PRAGMA table_info(media)")}
    if "sound" not in mcols:  # per-clip sound switch (2026-12-07): clips already uploaded keep their sound
        conn.execute("ALTER TABLE media ADD COLUMN sound INTEGER")
        conn.execute("UPDATE media SET sound=1")
    seed(conn)
    return conn


def seed(conn):
    now = time.time()
    for i, did in enumerate(config.DEVICE_IDS, start=1):
        conn.execute("INSERT OR IGNORE INTO devices(id,num,name,location) VALUES(?,?,?,?)",
                     (did, i, f"PC {i}", ""))
        # migrate the first default naming ("Ecran 01") to "PC 1"
        conn.execute("UPDATE devices SET name=? WHERE id=? AND name=?", (f"PC {i}", did, f"Ecran {i:02d}"))
        # identification screen used by test mode: one still image + one-item system playlist
        mid = config.ID_MEDIA_PREFIX + did
        conn.execute("INSERT OR IGNORE INTO media(id,kind,name,status,created,width,height,sha256) "
                     "VALUES(?,?,?,?,?,1920,1080,'id-pending')", (mid, "image", f"Identificare {did}", "processing", now))
        conn.execute("INSERT OR IGNORE INTO playlists(id,name,items,created,updated,system) VALUES(?,?,?,?,?,1)",
                     (config.ID_PLAYLIST_PREFIX + did, f"Identificare {did}",
                      json.dumps([{"k": "id", "mid": mid, "dur": 10}]), now, now))
    for k, v in config.DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, json.dumps(v)))
    conn.execute("INSERT OR IGNORE INTO media(id,kind,name,status,created,width,height,sha256) "
                 "VALUES(?,?,?,?,?,1920,1080,'slate-v1')",
                 (config.SLATE_MEDIA_ID, "image", "Ecran implicit", "processing", now))
    conn.execute("INSERT OR IGNORE INTO playlists(id,name,items,created,updated,system) VALUES(?,?,?,?,?,1)",
                 (config.DEFAULT_PLAYLIST_ID, "Ecran implicit",
                  json.dumps([{"k": "d", "mid": config.SLATE_MEDIA_ID, "dur": 10}]), now, now))


def get_settings(conn):
    s = dict(config.DEFAULT_SETTINGS)
    for r in conn.execute("SELECT key,value FROM settings"):
        s[r["key"]] = json.loads(r["value"])
    return s


def set_setting(conn, key, value):
    conn.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, json.dumps(value)))


def kv_set(conn, key, value):
    conn.execute("INSERT INTO kv(key,value,updated) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET "
                 "value=excluded.value, updated=excluded.updated", (key, json.dumps(value), time.time()))


def kv_get(conn, key, default=None):
    r = conn.execute("SELECT value, updated FROM kv WHERE key=?", (key,)).fetchone()
    if not r:
        return default, 0
    return json.loads(r["value"]), r["updated"]


def log_event(conn, level, source, message, device_id=None):
    conn.execute("INSERT INTO events(ts,level,source,device_id,message) VALUES(?,?,?,?,?)",
                 (time.time(), level, source, device_id, str(message)[:500]))
    # keep the log bounded
    conn.execute("DELETE FROM events WHERE id < (SELECT COALESCE(MAX(id),0) - 2000 FROM events)")


def queue_job(conn, typ, key, priority=5):
    r = conn.execute("SELECT id FROM jobs WHERE type=? AND key=? AND status IN ('queued','running')",
                     (typ, key)).fetchone()
    if r:
        return r["id"]
    now = time.time()
    cur = conn.execute("INSERT INTO jobs(type,key,status,priority,created,updated) VALUES(?,?,?,?,?,?)",
                       (typ, key, "queued", priority, now, now))
    return cur.lastrowid


def data_version(conn):
    return conn.execute("PRAGMA data_version").fetchone()[0]
