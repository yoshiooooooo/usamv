"""USAMV web server: control panel API, device API and the live HLS endpoints.

Streaming involves no encoding: each request resolves which pre-rendered
segment a device shows at grid position n and shifts its timestamps.
"""
import asyncio
import json
import logging
import mimetypes
import os
import re
import shutil
import time
from collections import OrderedDict
from datetime import datetime, timezone

from aiohttp import web

from . import config, content, db, fmp4, monitor, security, share, specs, timeline
from .timeline import cut_n, seg_index, seg_start

log = logging.getLogger("usamv.web")
IMAGE_EXT = {"jpg", "jpeg", "png", "webp", "gif", "bmp", "tif", "tiff", "heic", "heif", "avif"}
VIDEO_EXT = {"mp4", "m4v", "mov", "mkv", "webm", "avi", "wmv", "mpg", "mpeg", "ts", "mts", "m2ts", "3gp", "flv", "ogv"}
DUR_ALLOWED = {3, 5, 8, 10, 15, 20, 30, 45, 60, 90, 120, 300}


class Ctx:
    def __init__(self):
        self.conn = db.connect()
        self.local_rev = 0
        self._built = None
        self.state = None
        self.seg_cache = OrderedDict()
        self.seg_cache_bytes = 0
        self.seg_cache_max = 96 * 1024 * 1024
        self.stream = {d: {"playlist": 0, "segment": 0, "bytes": 0, "errors": 0, "ip": None}
                       for d in config.DEVICE_IDS}
        self.served_bytes = 0
        self.mon = monitor.Monitor(str(config.DATA))
        self.token_cache = {}
        self.online_prev = {}
        self.enroll_rate = {}

    # any write through this connection must call touch()
    def touch(self):
        self.local_rev += 1
        if share.MGR:          # names, test mode, … may change what laptops and TVs see
            share.MGR.bump()

    def get_state(self):
        key = (db.data_version(self.conn), self.local_rev)
        if key != self._built:
            self.state = timeline.State(self.conn)
            self.token_cache = {r["token_hash"]: r["id"] for r in
                                self.conn.execute("SELECT id, token_hash FROM devices WHERE token_hash IS NOT NULL")}
            self._built = key
        return self.state


CTX: Ctx = None


def J(data, status=200):
    return web.json_response(data, status=status, dumps=lambda o: json.dumps(o, ensure_ascii=False))


def err(msg, status=400, **extra):
    return J(dict({"error": msg}, **extra), status)


def client_ip(request):
    return request.headers.get("X-Client-IP") or request.remote or "?"


# --------------------------------------------------------------------------- auth
def session_user(request):
    tok = request.cookies.get(config.SESSION_COOKIE)
    if not tok:
        return None
    c = CTX.conn
    r = c.execute("SELECT s.*, u.username, u.role FROM sessions s JOIN users u ON u.id=s.user_id "
                  "WHERE s.id_hash=?", (security.token_hash(tok),)).fetchone()
    now = time.time()
    if not r or r["expires"] < now:
        return None
    if now - r["last_seen"] > 60:
        c.execute("UPDATE sessions SET last_seen=?, expires=? WHERE id_hash=?",
                  (now, now + config.SESSION_TTL_S, r["id_hash"]))
    return {"id": r["user_id"], "username": r["username"], "role": r["role"],
            "sid": r["id_hash"], "admin_until": r["admin_until"] or 0}


def admin_pw_hash():
    r = CTX.conn.execute("SELECT value FROM settings WHERE key='admin_pw_hash'").fetchone()
    return json.loads(r["value"]) if r else None


ADMIN_OPEN = {"/api/admin/status", "/api/admin/unlock", "/api/admin/lock"}


def device_from_token(request):
    h = request.headers.get("Authorization", "")
    if not h.startswith("Bearer "):
        return None
    CTX.get_state()
    return CTX.token_cache.get(security.token_hash(h[7:].strip()))


PUBLIC_API = {"/api/auth/login", "/api/auth/me", "/api/auth/logout"}


@web.middleware
async def guard(request, handler):
    path = request.path
    request["user"] = None
    # /api/device/* (mini PCs) and /api/share/* (laptops) use their own bearer tokens
    own_auth = path.startswith("/api/device/") or path.startswith("/api/share/")
    needs_user = (path.startswith("/api/") and path not in PUBLIC_API and not own_auth) \
        or path.startswith("/media/") or path.startswith("/thumbs/")
    if needs_user or path in PUBLIC_API or path.startswith("/hls/"):
        request["user"] = session_user(request)
    if needs_user:
        if not request["user"]:
            return err("Sesiunea a expirat. Intră din nou în cont.", 401)
        if path.startswith("/api/admin/") and request["user"]["role"] != "admin":
            return err("Doar administratorul are acces.", 403)
        if path.startswith("/api/admin/") and path not in ADMIN_OPEN:
            # Administrare needs its own password on top of the login (sliding 30 min)
            u, now = request["user"], time.time()
            if not admin_pw_hash():
                return err("Parola de administrare nu e setată.", 403, code="admin_not_set")
            if u["admin_until"] < now:
                return err("Administrarea e blocată.", 403, code="admin_locked")
            if u["admin_until"] - now < config.ADMIN_UNLOCK_S - 60:
                CTX.conn.execute("UPDATE sessions SET admin_until=? WHERE id_hash=?",
                                 (now + config.ADMIN_UNLOCK_S, u["sid"]))
    if path.startswith("/api/") and not own_auth and request.method not in ("GET", "HEAD"):
        # CSRF: custom header + same-origin check (cookie is also SameSite=Strict)
        if request.headers.get("X-USAMV") != "1":
            return err("Cerere respinsă.", 403)
        origin = request.headers.get("Origin")
        if origin and origin.rstrip("/") != config.PUBLIC_URL.rstrip("/") and "localhost" not in origin \
                and "127.0.0.1" not in origin:
            return err("Cerere respinsă.", 403)
    try:
        resp = await handler(request)
    except web.HTTPException as e:
        resp = e
    if resp.prepared:          # streamed responses (live share to TVs) already sent their headers
        return resp
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    if not path.startswith("/hls/") and not path.startswith("/share/") and not resp.prepared:
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; worker-src 'self' blob:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    if (path.startswith("/api/") or path.endswith(".m3u8")) and not resp.prepared:
        resp.headers.setdefault("Cache-Control", "no-store")
    if path.startswith("/assets/") and not resp.prepared:
        # ?v=<file time> URLs (from index.html) never change; anything else is always revalidated
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable" if request.query.get("v") \
            else "no-cache"
    return resp


def _limit_key_state(c, key):
    return c.execute("SELECT * FROM login_attempts WHERE key=?", (key,)).fetchone()


async def login(request):
    c = CTX.conn
    try:
        body = await request.json()
    except Exception:
        return err("Cerere invalidă.")
    user = str(body.get("username", "")).strip().lower()[:80]
    pw = str(body.get("password", ""))[:256]
    if not user or not pw:
        return err("Introdu numele de utilizator și parola.")
    ip = client_ip(request)
    now = time.time()
    keys = [f"ip:{ip}", f"user:{user}"]
    for k in keys:
        r = _limit_key_state(c, k)
        if r and r["lock_until"] and r["lock_until"] > now:
            mins = max(1, int((r["lock_until"] - now + 59) // 60))
            return err(f"Prea multe încercări greșite. Încearcă din nou peste {mins} "
                       f"{'minut' if mins == 1 else 'minute'}.", 429)
    recent = c.execute("SELECT COALESCE(SUM(fails),0) FROM login_attempts WHERE last > ?", (now - 600,)).fetchone()[0]
    if recent > 100:
        await asyncio.sleep(2)  # global slow-down under attack
    row = c.execute("SELECT * FROM users WHERE username=?", (user,)).fetchone()
    loop = asyncio.get_running_loop()
    ok = await loop.run_in_executor(None, security.verify_password, pw,
                                    row["pw_hash"] if row else security.DUMMY_HASH)
    if not row or not ok:
        for k in keys:
            r = _limit_key_state(c, k)
            fails = (r["fails"] if r and now - (r["last"] or 0) < 86400 else 0) + 1
            lock = now + min(3600, 30 * 2 ** (fails - 5)) if fails >= 5 else 0
            c.execute("INSERT INTO login_attempts(key,fails,lock_until,last) VALUES(?,?,?,?) ON CONFLICT(key) "
                      "DO UPDATE SET fails=excluded.fails, lock_until=excluded.lock_until, last=excluded.last",
                      (k, fails, lock, now))
        db.log_event(c, "warn", "auth", f"Autentificare eșuată pentru „{user}” de la {ip}")
        return err("Numele de utilizator sau parola nu sunt corecte.", 401)
    for k in keys:
        c.execute("DELETE FROM login_attempts WHERE key=?", (k,))
    tok = security.new_token()
    c.execute("INSERT INTO sessions(id_hash,user_id,created,last_seen,expires,ip,ua) VALUES(?,?,?,?,?,?,?)",
              (security.token_hash(tok), row["id"], now, now, now + config.SESSION_TTL_S, ip,
               request.headers.get("User-Agent", "")[:200]))
    resp = J({"ok": True, "user": {"username": row["username"], "role": row["role"]}})
    resp.set_cookie(config.SESSION_COOKIE, tok, max_age=config.SESSION_TTL_S, httponly=True,
                    secure=config.PUBLIC_URL.startswith("https"), samesite="Strict", path="/")
    return resp


async def admin_status(request):
    u = request["user"]
    return J({"set": bool(admin_pw_hash()), "unlocked": bool(admin_pw_hash()) and u["admin_until"] > time.time(),
              "until": u["admin_until"]})


async def admin_unlock(request):
    c = CTX.conn
    try:
        body = await request.json()
    except Exception:
        return err("Cerere invalidă.")
    pw = str(body.get("password", ""))[:256]
    stored = admin_pw_hash()
    if not stored:
        return err("Parola de administrare nu e setată.", 403, code="admin_not_set")
    if not pw:
        return err("Introdu parola de administrare.")
    u, ip, now = request["user"], client_ip(request), time.time()
    keys = [f"admin-ip:{ip}", f"admin-user:{u['username']}"]
    for k in keys:
        r = _limit_key_state(c, k)
        if r and r["lock_until"] and r["lock_until"] > now:
            mins = max(1, int((r["lock_until"] - now + 59) // 60))
            return err(f"Prea multe încercări greșite. Încearcă din nou peste {mins} "
                       f"{'minut' if mins == 1 else 'minute'}.", 429, code="admin_rate_limited")
    ok = await asyncio.get_running_loop().run_in_executor(None, security.verify_password, pw, stored)
    if not ok:
        for k in keys:
            r = _limit_key_state(c, k)
            fails = (r["fails"] if r and now - (r["last"] or 0) < 86400 else 0) + 1
            lock = now + min(3600, 30 * 2 ** (fails - 5)) if fails >= 5 else 0
            c.execute("INSERT INTO login_attempts(key,fails,lock_until,last) VALUES(?,?,?,?) ON CONFLICT(key) "
                      "DO UPDATE SET fails=excluded.fails, lock_until=excluded.lock_until, last=excluded.last",
                      (k, fails, lock, now))
        db.log_event(c, "warn", "auth", f"Parolă de administrare greșită de la „{u['username']}” ({ip})")
        # 403, not 401: a 401 means "session expired" to the panel and would log the user out
        return err("Parola de administrare nu e corectă.", 403, code="admin_wrong_password")
    for k in keys:
        c.execute("DELETE FROM login_attempts WHERE key=?", (k,))
    c.execute("UPDATE sessions SET admin_until=? WHERE id_hash=?", (now + config.ADMIN_UNLOCK_S, u["sid"]))
    db.log_event(c, "info", "auth", f"Administrare deblocată de „{u['username']}” ({ip})")
    return J({"ok": True})


async def admin_lock(request):
    CTX.conn.execute("UPDATE sessions SET admin_until=NULL WHERE id_hash=?", (request["user"]["sid"],))
    return J({"ok": True})


async def logout(request):
    tok = request.cookies.get(config.SESSION_COOKIE)
    if tok:
        CTX.conn.execute("DELETE FROM sessions WHERE id_hash=?", (security.token_hash(tok),))
    resp = J({"ok": True})
    resp.del_cookie(config.SESSION_COOKIE, path="/")
    return resp


def public_user(u):
    return {k: u[k] for k in ("username", "role")} if u else None


async def me(request):
    return J({"user": public_user(request["user"])})


# --------------------------------------------------------------------------- state for the panel
def _media_rows():
    return {r["id"]: r for r in CTX.conn.execute("SELECT * FROM media")}


def _render_rows():
    return {r["hash"]: r for r in CTX.conn.execute("SELECT hash,status,progress,error,meta FROM renders")}


def playlist_status(st, pid, renders):
    v = st.latest_version(pid)
    if v is None:
        return {"status": "waiting"}  # media still processing or empty
    r = renders.get(v["hash"])
    if r is None:
        return {"status": "waiting"}
    if r["status"] == "ready":
        return {"status": "ready", "loop_s": json.loads(r["meta"] or "{}").get("loop_s")}
    return {"status": r["status"], "progress": round(r["progress"] or 0, 3), "error": r["error"]}


def open_rows(st, device_id):
    """Open (not ended) assignment rows for a device, newest first."""
    out = []
    for a in st.by_device.get(device_id, ()):
        span = a["devices"].get(device_id)
        if span and span[1] == timeline.FAR and not a["ended"]:
            out.append(a)
    out.sort(key=lambda a: a["seq"], reverse=True)
    return out


def superseded(st, a, device_id):
    if a["mode"] != "now":
        return False
    return any(b["mode"] == "now" and b["seq"] > a["seq"] for b in open_rows(st, device_id))


def build_state(user):
    now = time.time()
    st = CTX.get_state()
    media = _media_rows()
    renders = _render_rows()
    n_now = cut_n(now)
    playlists = [p for p in st.playlists.values() if not p["system"]]
    used_by = {}
    for p in playlists:
        for it in p["items"]:
            used_by.setdefault(it["mid"], set()).add(p["id"])
    # devices
    devs = []
    showing = {}
    for d in CTX.conn.execute("SELECT * FROM devices ORDER BY num"):
        did = d["id"]
        online = bool(d["last_seen"] and now - d["last_seen"] < config.ONLINE_AFTER_S)
        res = st.resolve(did, n_now - 3)
        cur = None
        if res and res["playlist_id"].startswith(config.ID_PLAYLIST_PREFIX):
            cur = {"pid": res["playlist_id"], "name": "Mod test", "test": True,
                   "thumb": f"/thumbs/{res['hash']}/{res['idx']}.jpg", "item": d["name"], "kind": "image", "len": 0}
        elif res and res["playlist_id"] != config.DEFAULT_PLAYLIST_ID:
            meta = res["render"]["meta"]
            i = meta.get("item_at", [0])[res["idx"]] if meta.get("item_at") else 0
            mid = meta.get("mids", [None])[i]
            m = media.get(mid)
            cur = {"pid": res["playlist_id"], "name": st.playlists.get(res["playlist_id"], {}).get("name", ""),
                   "thumb": f"/thumbs/{res['hash']}/{res['idx']}.jpg",
                   "item": m["name"] if m else "", "kind": m["kind"] if m else "image",
                   "len": m["duration"] if m else 0}
            showing.setdefault(res["playlist_id"], set()).add(did)
        preparing = None
        for a in open_rows(st, did):
            active = a["mode"] == "now" or timeline.occurrence_start(a, now) is not None
            if not active:
                continue
            ps = playlist_status(st, a["playlist_id"], renders)
            if ps["status"] != "ready" and (cur is None or cur["pid"] != a["playlist_id"]):
                preparing = {"pid": a["playlist_id"], "name": st.playlists.get(a["playlist_id"], {}).get("name", ""),
                             "status": ps["status"], "progress": ps.get("progress", 0)}
            break
        nxt = None
        for a in open_rows(st, did):
            if a["mode"] != "schedule" or timeline.occurrence_start(a, now) is not None:
                continue
            o = timeline.next_occurrence(a, now)
            if o and (nxt is None or o[0] < nxt["ts"]):
                nxt = {"ts": o[0], "name": st.playlists.get(a["playlist_id"], {}).get("name", "")}
        idm = media.get(config.ID_MEDIA_PREFIX + did)
        devs.append({"id": did, "num": d["num"], "name": d["name"], "loc": d["location"] or "",
                     "id_img": f"/media/{config.ID_MEDIA_PREFIX}{did}/view.jpg?v={(idm['sha256'] or '')[:10]}"
                     if idm and idm["status"] == "ready" else None,
                     "id_ready": bool(idm and idm["status"] == "ready" and st.version_at(config.ID_PLAYLIST_PREFIX + did, n_now)),
                     "online": online, "enrolled": bool(d["token_hash"]), "now": cur,
                     "share": share.MGR.device_share(did) if share.MGR else None,
                     "preparing": preparing, "next": nxt})
    # media
    mlist = []
    for m in sorted(media.values(), key=lambda r: r["created"] or 0, reverse=True):
        if m["id"].startswith("__"):
            continue
        mlist.append({"id": m["id"], "kind": m["kind"], "name": m["name"], "status": m["status"],
                      "error": m["error"], "len": m["duration"] or 0, "w": m["width"], "h": m["height"],
                      "used": sorted(used_by.get(m["id"], ())), "v": int(m["created"] or 0),
                      "has_audio": bool(m["has_audio"]), "sound": m["sound"] != 0})
    # playlists
    plist = []
    for p in sorted(playlists, key=lambda p: p["name"].lower()):
        total = 0.0
        for it in p["items"]:
            m = media.get(it["mid"])
            total += (m["duration"] or 0) if m and m["kind"] == "video" else it.get("dur", 10)
        plist.append({"id": p["id"], "name": p["name"], "items": p["items"], "total_s": total,
                      "render": playlist_status(st, p["id"], renders),
                      "showing": sorted(showing.get(p["id"], ()))})
    # schedules (assignments) as the design's "programări"
    sch = []
    for a in sorted(st.assignments.values(), key=lambda a: a["seq"]):
        if a["ended"] or a["playlist_id"] not in st.playlists:
            continue
        tvs = [d for d, span in a["devices"].items() if span[1] == timeline.FAR and not superseded(st, a, d)]
        if not tvs:
            continue
        active = a["mode"] == "now" or timeline.occurrence_start(a, now) is not None
        nxt = None if a["mode"] == "now" else timeline.next_occurrence(a, now)
        if not active and not nxt:
            continue
        sch.append({"id": a["id"], "pid": a["playlist_id"], "mode": a["mode"], "tvs": sorted(tvs),
                    "from": a["from_date"] or "", "to": a["to_date"] or "", "days": a["days"],
                    "start": a["start_time"] or "", "end": a["end_time"] or "", "active": active,
                    "next": nxt[0] if nxt else None, "seq": a["seq"]})
    t = st.test or {}
    test = {"active": st.test_active_at(n_now), "started_at": t.get("started_at"), "by": t.get("by")}
    return {"now": now, "tz": config.TIMEZONE, "build": build_id(), "me": public_user(user), "devices": devs, "media": mlist,
            "playlists": plist, "schedules": sch, "test": test}


async def api_state(request):
    return J(build_state(request["user"]))


# --------------------------------------------------------------------------- media upload
def _kind_for(name, mime):
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if (mime or "").startswith("image/") or ext in IMAGE_EXT:
        return "image", ext if ext in IMAGE_EXT else (mimetypes.guess_extension(mime or "") or ".img")[1:]
    if (mime or "").startswith("video/") or ext in VIDEO_EXT:
        return "video", ext if ext in VIDEO_EXT else "mp4"
    return None, None


def _safe_name(s):
    s = re.sub(r"[\x00-\x1f]", "", str(s or "")).strip()
    return s[:120] or "Fără nume"


async def upload_init(request):
    b = await request.json()
    name, size, mime = str(b.get("name", "")), int(b.get("size") or 0), str(b.get("type", ""))
    kind, ext = _kind_for(name, mime)
    if not kind:
        return err(f"„{name}” nu e imagine sau clip video, așa că nu l-am încărcat.")
    if size <= 0 or size > config.MAX_UPLOAD:
        return err("Fișierul e prea mare (maximum 4 GB).")
    st = os.statvfs(config.DATA)
    if st.f_bavail * st.f_frsize - size < config.MIN_FREE_DISK:
        return err("Nu mai e loc pe server. Șterge câteva clipuri vechi din Media.")
    uid = security.new_id("u")
    (config.UPLOAD_DIR / f"{uid}.part").touch()
    CTX.conn.execute("INSERT INTO uploads(id,name,mime,size,received,created) VALUES(?,?,?,?,0,?)",
                     (uid, name[:200], mime[:100], size, time.time()))
    return J({"id": uid, "chunk": config.UPLOAD_CHUNK})


async def upload_chunk(request):
    uid, idx = request.match_info["id"], int(request.match_info["idx"])
    u = CTX.conn.execute("SELECT * FROM uploads WHERE id=?", (uid,)).fetchone()
    if not u:
        return err("Încărcarea nu mai există.", 404)
    off = idx * config.UPLOAD_CHUNK
    if off >= u["size"]:
        return err("Bucată invalidă.")
    data = await request.read()
    if len(data) > config.UPLOAD_CHUNK or off + len(data) > u["size"]:
        return err("Bucată invalidă.")
    path = config.UPLOAD_DIR / f"{uid}.part"

    def write():
        with open(path, "r+b") as f:
            f.seek(off)
            f.write(data)
    await asyncio.get_running_loop().run_in_executor(None, write)
    CTX.conn.execute("UPDATE uploads SET received=received+? WHERE id=?", (len(data), uid))
    return J({"ok": True})


async def upload_complete(request):
    uid = request.match_info["id"]
    c = CTX.conn
    u = c.execute("SELECT * FROM uploads WHERE id=?", (uid,)).fetchone()
    if not u:
        return err("Încărcarea nu mai există.", 404)
    path = config.UPLOAD_DIR / f"{uid}.part"
    if path.stat().st_size != u["size"]:
        return err("Fișierul nu s-a încărcat complet. Încearcă din nou.")
    kind, ext = _kind_for(u["name"], u["mime"])
    mid = security.new_id("m")
    d = specs.media_dir(mid)
    d.mkdir(parents=True, exist_ok=True)
    os.replace(path, d / f"original.{ext}")
    base = u["name"].rsplit(".", 1)[0] if "." in u["name"] else u["name"]
    sound = 1 if db.get_settings(c).get("video_sound_default") else 0   # default: clips without sound
    c.execute("INSERT INTO media(id,kind,name,orig_name,ext,size,status,created,sound) VALUES(?,?,?,?,?,?,?,?,?)",
              (mid, kind, _safe_name(base), u["name"], ext, u["size"], "processing", time.time(), sound))
    c.execute("DELETE FROM uploads WHERE id=?", (uid,))
    db.queue_job(c, "prep", mid, 2)
    CTX.touch()
    return J({"ok": True, "id": mid})


async def media_patch(request):
    mid = request.match_info["id"]
    b = await request.json()
    if "sound" in b and "name" not in b:
        # switch a clip's sound on/off: playlists using it are prepared again (TVs keep playing meanwhile)
        c = CTX.conn
        if mid.startswith("__") or not c.execute("SELECT 1 FROM media WHERE id=?", (mid,)).fetchone():
            return err("Fișier necunoscut.", 404)
        c.execute("UPDATE media SET sound=? WHERE id=?", (1 if b["sound"] else 0, mid))
        for p in c.execute("SELECT id, items FROM playlists").fetchall():
            if any(it.get("mid") == mid for it in json.loads(p["items"] or "[]")):
                content.sync_playlist(c, p["id"], priority=3)
        if db.get_settings(c).get("default_media") == mid:
            content.sync_playlist(c, config.DEFAULT_PLAYLIST_ID, priority=2)
        CTX.touch()
        return J({"ok": True})
    name = _safe_name(b.get("name"))
    if not str(b.get("name", "")).strip():
        return err("Scrie un nume.")
    CTX.conn.execute("UPDATE media SET name=? WHERE id=? AND id NOT LIKE '\\_\\_%' ESCAPE '\\'", (name, mid))
    CTX.touch()
    return J({"ok": True})


async def media_delete(request):
    mid = request.match_info["id"]
    c = CTX.conn
    if mid.startswith("__"):
        return err("Nu se poate șterge.", 403)
    changed = []
    for p in c.execute("SELECT * FROM playlists").fetchall():
        items = json.loads(p["items"] or "[]")
        keep = [it for it in items if it["mid"] != mid]
        if len(keep) != len(items):
            c.execute("UPDATE playlists SET items=?, updated=? WHERE id=?", (json.dumps(keep), time.time(), p["id"]))
            changed.append(p["id"])
    s = db.get_settings(c)
    if s.get("default_media") == mid:
        db.set_setting(c, "default_media", None)
        changed.append(config.DEFAULT_PLAYLIST_ID)
    c.execute("DELETE FROM media WHERE id=?", (mid,))
    c.execute("DELETE FROM jobs WHERE type='prep' AND key=? AND status='queued'", (mid,))
    shutil.rmtree(specs.media_dir(mid), ignore_errors=True)
    for pid in changed:
        content.sync_playlist(c, pid, priority=2)
    CTX.touch()
    return J({"ok": True})


async def media_file(request):
    mid, which = request.match_info["id"], request.match_info["file"]
    m = CTX.conn.execute("SELECT * FROM media WHERE id=?", (mid,)).fetchone()
    if not m:
        raise web.HTTPNotFound()
    d = specs.media_dir(mid)
    if which == "thumb.jpg":
        p = d / "thumb.jpg"
    elif which == "view.jpg":
        p = d / "view.jpg"
    elif which == "original":
        p = d / f"original.{m['ext']}"
    else:
        raise web.HTTPNotFound()
    if not p.exists():
        raise web.HTTPNotFound()
    resp = web.FileResponse(p, headers={"Cache-Control": "private, max-age=86400"})
    return resp


async def thumb(request):
    h, idx = request.match_info["hash"], int(request.match_info["idx"])
    if not re.fullmatch(r"[0-9a-f]{24}", h):
        raise web.HTTPNotFound()
    p = config.RENDER_DIR / h / "thumbs" / f"{idx:05d}.jpg"
    if not p.exists():
        raise web.HTTPNotFound()
    return web.FileResponse(p, headers={"Cache-Control": "private, max-age=86400"})


# --------------------------------------------------------------------------- playlists
def _clean_items(items):
    c = CTX.conn
    out = []
    for it in items[:500]:
        mid = str(it.get("mid", ""))
        if mid.startswith("__") or not c.execute("SELECT 1 FROM media WHERE id=?", (mid,)).fetchone():
            continue
        dur = int(it.get("dur") or 10)
        if dur not in DUR_ALLOWED:
            dur = min(DUR_ALLOWED, key=lambda x: abs(x - dur))
        out.append({"k": str(it.get("k") or security.new_id("i"))[:20], "mid": mid, "dur": dur})
    return out


async def playlist_save(request):
    b = await request.json()
    pid = request.match_info.get("id")
    name = str(b.get("name", "")).strip()[:120]
    items = _clean_items(b.get("items") or [])
    if not name:
        return err("Dă un nume playlistului.")
    if not items:
        return err("Adaugă cel puțin o imagine sau un clip.")
    c = CTX.conn
    now = time.time()
    if pid:
        if pid.startswith("__") or not c.execute("SELECT 1 FROM playlists WHERE id=?", (pid,)).fetchone():
            return err("Playlistul nu există.", 404)
        c.execute("UPDATE playlists SET name=?, items=?, updated=? WHERE id=?", (name, json.dumps(items), now, pid))
    else:
        pid = security.new_id("p")
        c.execute("INSERT INTO playlists(id,name,items,created,updated) VALUES(?,?,?,?,?)",
                  (pid, name, json.dumps(items), now, now))
    content.sync_playlist(c, pid, priority=3)
    CTX.touch()
    return J({"ok": True, "id": pid})


def _end_assignment(a_id, cut):
    c = CTX.conn
    c.execute("UPDATE assignment_devices SET until_n=? WHERE assignment_id=? AND until_n IS NULL", (cut, a_id))
    c.execute("UPDATE assignments SET ended=1 WHERE id=?", (a_id,))


async def playlist_delete(request):
    pid = request.match_info["id"]
    if pid.startswith("__"):
        return err("Nu se poate șterge.", 403)
    c = CTX.conn
    cut = cut_n(time.time())
    for (aid,) in c.execute("SELECT id FROM assignments WHERE playlist_id=?", (pid,)).fetchall():
        _end_assignment(aid, cut)
    c.execute("DELETE FROM playlists WHERE id=?", (pid,))
    CTX.touch()
    return J({"ok": True})


# --------------------------------------------------------------------------- play / schedule
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _conflicts(st, rec, tvs, exclude_id=None):
    out = []
    for a in st.assignments.values():
        if a["ended"] or a["mode"] != "schedule" or a["id"] == exclude_id:
            continue
        common = [d for d, span in a["devices"].items() if span[1] == timeline.FAR and d in tvs]
        if common and timeline.schedules_overlap(rec, a):
            out.append({"id": a["id"], "name": st.playlists.get(a["playlist_id"], {}).get("name", "?"),
                        "tvs": sorted(common), "days": a["days"], "start": a["start_time"], "end": a["end_time"],
                        "from": a["from_date"], "to": a["to_date"]})
    return out


async def play(request):
    b = await request.json()
    c = CTX.conn
    st = CTX.get_state()
    pid = str(b.get("pid", ""))
    tvs = [t for t in (b.get("tvs") or []) if t in config.DEVICE_IDS]
    mode = b.get("mode")
    if pid not in st.playlists or st.playlists[pid]["system"]:
        return err("Alege un playlist.")
    if not tvs:
        return err("Alege cel puțin un ecran.")
    if mode not in ("now", "schedule"):
        return err("Cerere invalidă.")
    rec = {"from_date": None, "to_date": None, "days": [], "start_time": None, "end_time": None}
    if mode == "schedule":
        days = sorted({int(x) for x in (b.get("days") or []) if 1 <= int(x) <= 7})
        frm, to, start, end = b.get("from") or "", b.get("to") or "", b.get("start") or "", b.get("end") or ""
        if not days:
            return err("Alege cel puțin o zi.")
        if not DATE_RE.match(frm) or (to and not DATE_RE.match(to)):
            return err("Alege data de început.")
        if not TIME_RE.match(start) or not TIME_RE.match(end):
            return err("Alege orele.")
        if end <= start:
            return err("Ora de final trebuie să fie după ora de început.")
        if to and to < frm:
            return err("Data de final trebuie să fie după data de început.")
        rec = {"from_date": frm, "to_date": to or None, "days": days, "start_time": start, "end_time": end}
        conflicts = _conflicts(st, rec, tvs, exclude_id=b.get("editId"))
        if conflicts and not b.get("confirm"):
            return J({"ok": False, "conflicts": conflicts})
    now = time.time()
    cut = cut_n(now)
    if b.get("editId"):
        old = c.execute("SELECT id FROM assignments WHERE id=?", (b["editId"],)).fetchone()
        if old:
            _end_assignment(old["id"], cut)
    seq = (c.execute("SELECT COALESCE(MAX(seq),0) FROM assignments").fetchone()[0] or 0) + 1
    aid = security.new_id("a")
    c.execute("INSERT INTO assignments(id,playlist_id,mode,from_date,to_date,days,start_time,end_time,created,seq) "
              "VALUES(?,?,?,?,?,?,?,?,?,?)", (aid, pid, mode, rec["from_date"], rec["to_date"],
                                              json.dumps(rec["days"]), rec["start_time"], rec["end_time"], now, seq))
    for t in tvs:
        c.execute("INSERT INTO assignment_devices(assignment_id,device_id,from_n,until_n) VALUES(?,?,?,NULL)",
                  (aid, t, cut))
    content.sync_playlist(c, pid, priority=2)
    CTX.touch()
    st = CTX.get_state()
    ready = st.version_at(pid, cut + 10) is not None
    return J({"ok": True, "id": aid, "ready": ready})


async def schedule_cancel(request):
    aid = request.match_info["id"]
    _end_assignment(aid, cut_n(time.time()))
    CTX.touch()
    return J({"ok": True})


async def devices_stop(request):
    b = await request.json()
    tvs = [t for t in (b.get("tvs") or []) if t in config.DEVICE_IDS]
    now = time.time()
    cut = cut_n(now)
    st = CTX.get_state()
    c = CTX.conn
    for t in tvs:
        for a in open_rows(st, t):
            if a["mode"] == "now" or timeline.occurrence_start(a, now) is not None:
                c.execute("UPDATE assignment_devices SET until_n=? WHERE assignment_id=? AND device_id=?",
                          (cut, a["id"], t))
    CTX.touch()
    return J({"ok": True})


# --------------------------------------------------------------------------- HLS
def _hls_auth(request, dev):
    if dev not in config.DEVICE_IDS:
        raise web.HTTPNotFound()
    d = device_from_token(request)
    if d == dev:
        return "device"
    if request["user"]:
        return "user"
    raise web.HTTPUnauthorized(text="unauthorized")


async def hls_playlist(request):
    dev = request.match_info["dev"]
    who = _hls_auth(request, dev)
    now = time.time()
    st = CTX.get_state()
    last = seg_index(now) - 1  # last fully elapsed segment
    first = last - config.LIVE_WINDOW + 1
    lines = ["#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-TARGETDURATION:3", f"#EXT-X-MEDIA-SEQUENCE:{first}",
             "#EXT-X-INDEPENDENT-SEGMENTS"]
    prev_init = None
    count = 0
    for n in range(first, last + 1):
        res = st.resolve(dev, n)
        if res is None:
            continue
        r = res["render"]
        if r["init_key"] != prev_init:
            if prev_init is not None:
                lines.append("#EXT-X-DISCONTINUITY")
            lines.append(f'#EXT-X-MAP:URI="/hls/{dev}/init/{r["init_key"]}.mp4"')
            prev_init = r["init_key"]
        if count == 0:
            lines.append("#EXT-X-PROGRAM-DATE-TIME:" +
                         datetime.fromtimestamp(seg_start(n), timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z")
        lines.append(f"#EXTINF:{config.SEG_DUR:.6f},")
        lines.append(f"/hls/{dev}/s/{res['hash']}/{res['idx']}/{n}.m4s")
        count += 1
    if count == 0:
        return web.Response(status=503, text="starting", headers={"Retry-After": "2"})
    if who == "device":
        s = CTX.stream[dev]
        s["playlist"] = now
        s["ip"] = client_ip(request)
    return web.Response(text="\n".join(lines) + "\n", content_type="application/vnd.apple.mpegurl",
                        headers={"Cache-Control": "no-store"})


async def hls_init(request):
    dev, key = request.match_info["dev"], request.match_info["key"]
    _hls_auth(request, dev)
    if not re.fullmatch(r"[0-9a-f]{16}", key):
        raise web.HTTPNotFound()
    p = config.INIT_DIR / f"{key}.mp4"
    if not p.exists():
        raise web.HTTPNotFound()
    return web.FileResponse(p, headers={"Cache-Control": "private, max-age=31536000, immutable",
                                        "Content-Type": "video/mp4"})


def _segment_bytes(h, idx, n, r):
    key = (h, idx, n)
    b = CTX.seg_cache.get(key)
    if b is not None:
        CTX.seg_cache.move_to_end(key)
        return b
    raw = (config.RENDER_DIR / h / f"seg_{idx:05d}.m4s").read_bytes()
    shift = {int(tid): (n - idx) * d for tid, d in r["deltas"].items()}
    b = fmp4.retime(raw, shift)
    CTX.seg_cache[key] = b
    CTX.seg_cache_bytes += len(b)
    while CTX.seg_cache_bytes > CTX.seg_cache_max:
        _, old = CTX.seg_cache.popitem(last=False)
        CTX.seg_cache_bytes -= len(old)
    return b


async def hls_segment(request):
    dev = request.match_info["dev"]
    who = _hls_auth(request, dev)
    h, idx, n = request.match_info["hash"], int(request.match_info["idx"]), int(request.match_info["n"])
    st = CTX.get_state()
    r = st.renders.get(h)
    if r is None:
        # render may have been superseded and collected; still try the directory
        row = CTX.conn.execute("SELECT * FROM renders WHERE hash=? AND status='ready'", (h,)).fetchone()
        if not row:
            CTX.stream[dev]["errors"] += 1 if who == "device" else 0
            raise web.HTTPNotFound()
        r = {"segments": row["segments"], "deltas": json.loads(row["deltas"])}
    if not (0 <= idx < r["segments"]) or n < 0:
        raise web.HTTPNotFound()
    try:
        b = _segment_bytes(h, idx, n, r)
    except FileNotFoundError:
        raise web.HTTPNotFound()
    if who == "device":
        s = CTX.stream[dev]
        s["segment"] = time.time()
        s["bytes"] += len(b)
    CTX.served_bytes += len(b)
    return web.Response(body=b, content_type="video/iso.segment",
                        headers={"Cache-Control": "private, max-age=600"})


# --------------------------------------------------------------------------- device API
async def device_enroll(request):
    b = await request.json()
    c = CTX.conn
    did = str(b.get("device_id", "")).lower()
    if did not in config.DEVICE_IDS:
        return err("unknown device", 400)
    secret_hash = str(b.get("secret_hash", ""))
    if not re.fullmatch(r"[0-9a-f]{64}", secret_hash):
        return err("bad request", 400)
    ip = client_ip(request)
    now = time.time()
    hits = [t for t in CTX.enroll_rate.get(ip, []) if now - t < 3600]
    if len(hits) >= 30:
        return err("too many requests", 429)
    CTX.enroll_rate[ip] = hits + [now]
    hostname = str(b.get("hostname", ""))[:64]
    machine = str(b.get("machine_id", ""))[:80]
    if c.execute("SELECT COUNT(*) FROM enroll_requests WHERE status='pending'").fetchone()[0] > 50:
        return err("too many pending requests", 429)
    # one pending request per device slot and machine
    c.execute("UPDATE enroll_requests SET status='superseded' WHERE device_id=? AND machine_id=? AND status='pending'",
              (did, machine))
    dev = c.execute("SELECT * FROM devices WHERE id=?", (did,)).fetchone()
    settings = db.get_settings(c)
    window = float(settings.get("enroll_open_until") or 0) > now
    free = not dev["token_hash"]
    status, note = "pending", ""
    if window and free:
        status, note = "approved", "aprobat automat (înregistrare deschisă)"
    elif not free:
        note = f"ocupat de {dev['hostname'] or 'alt calculator'}"
    rid = security.new_id("e")
    code = f"{int.from_bytes(os.urandom(2), 'big') % 9000 + 1000}"
    c.execute("INSERT INTO enroll_requests(id,device_id,hostname,machine_id,secret_hash,ip,code,created,status,note) "
              "VALUES(?,?,?,?,?,?,?,?,?,?)", (rid, did, hostname, machine, secret_hash, ip, code, now, status, note))
    db.log_event(c, "info", "enroll", f"Cerere de înregistrare {did.upper()} de la {hostname} ({ip}): {status}"
                 + (f" – {note}" if note else ""), did)
    return J({"request_id": rid, "status": status, "code": code})


async def device_enroll_poll(request):
    b = await request.json()
    c = CTX.conn
    r = c.execute("SELECT * FROM enroll_requests WHERE id=?", (str(b.get("request_id", "")),)).fetchone()
    if not r or security.token_hash(str(b.get("secret", ""))) != r["secret_hash"]:
        return err("unknown request", 404)
    if r["status"] == "approved":
        tok = security.new_token()
        now = time.time()
        c.execute("UPDATE devices SET token_hash=?, enrolled_at=?, hostname=?, machine_id=?, last_seen=?, last_ip=? "
                  "WHERE id=?", (security.token_hash(tok), now, r["hostname"], r["machine_id"], now,
                                 client_ip(request), r["device_id"]))
        c.execute("UPDATE enroll_requests SET status='collected', decided=COALESCE(decided,?) WHERE id=?", (now, r["id"]))
        c.execute("UPDATE enroll_requests SET status='superseded' WHERE device_id=? AND status='pending'",
                  (r["device_id"],))
        db.log_event(c, "info", "enroll", f"{r['device_id'].upper()} înregistrat pe {r['hostname']}", r["device_id"])
        CTX.touch()
        return J({"status": "approved", "token": tok, "device_id": r["device_id"]})
    return J({"status": r["status"], "code": r["code"]})


async def device_heartbeat(request):
    did = device_from_token(request)
    if not did:
        return err("unauthorized", 401)
    try:
        b = await request.json()
    except Exception:
        b = {}
    now = time.time()
    c = CTX.conn
    prev = c.execute("SELECT health FROM devices WHERE id=?", (did,)).fetchone()
    prev_state = json.loads(prev["health"] or "{}").get("state") if prev and prev["health"] else None
    health = {k: b.get(k) for k in ("state", "time_pos", "buffer_s", "dropped", "decoder_dropped", "hwdec", "fps",
                                    "resolution", "restarts", "uptime", "error", "mpv", "os", "reconnects")}
    health["ts"] = now
    c.execute("UPDATE devices SET last_seen=?, last_ip=?, health=?, player_version=? WHERE id=?",
              (now, client_ip(request), json.dumps(health), str(b.get("version", ""))[:40], did))
    if b.get("error") and b.get("state") != prev_state:
        db.log_event(c, "warn", "player", f"{did.upper()}: {str(b.get('error'))[:200]}", did)
    return J({"ok": True, "stream": f"{config.PUBLIC_URL}/hls/{did}/live.m3u8", "server_time": now})


# --------------------------------------------------------------------------- admin
async def admin_overview(request):
    now = time.time()
    c = CTX.conn
    st = CTX.get_state()
    devs = []
    for d in c.execute("SELECT * FROM devices ORDER BY num"):
        s = CTX.stream[d["id"]]
        res = st.resolve(d["id"], cut_n(now))
        devs.append({"id": d["id"], "num": d["num"], "name": d["name"], "loc": d["location"] or "",
                     "enrolled": bool(d["token_hash"]), "hostname": d["hostname"], "enrolled_at": d["enrolled_at"],
                     "last_seen": d["last_seen"], "ip": d["last_ip"], "version": d["player_version"],
                     "health": json.loads(d["health"] or "{}"),
                     "online": bool(d["last_seen"] and now - d["last_seen"] < config.ONLINE_AFTER_S),
                     "streaming": now - s["segment"] < 15, "last_segment": s["segment"],
                     "bytes": s["bytes"], "errors": s["errors"],
                     "playlist": st.playlists.get(res["playlist_id"], {}).get("name") if res else None,
                     "share": share.MGR.device_share(d["id"]) if share.MGR else None,
                     "share_capable": share.vtuple(d["player_version"]) >= config.SHARE_MIN_PLAYER})
    jobs = [dict(r) for r in c.execute("SELECT id,type,key,status,progress,error,attempts,created,updated FROM jobs "
                                       "WHERE status IN ('queued','running') OR updated > ? ORDER BY id DESC LIMIT 30",
                                       (now - 86400,))]
    rend, _ = db.kv_get(c, "renderer", {})
    events = [dict(r) for r in c.execute("SELECT ts,level,source,device_id,message FROM events ORDER BY id DESC LIMIT 80")]
    reqs = [dict(r) for r in c.execute("SELECT id,device_id,hostname,ip,code,created,status,note FROM enroll_requests "
                                       "WHERE status='pending' ORDER BY created")]
    renders = [dict(r) for r in c.execute("SELECT hash,status,progress,error,segments,fps,created,ready_at FROM renders "
                                          "ORDER BY created DESC")]
    unique_streams = {(st.resolve(d, cut_n(now)) or {}).get("hash") for d in config.DEVICE_IDS
                      if now - CTX.stream[d]["segment"] < 15}
    unique_streams.discard(None)
    settings = db.get_settings(c)
    return J({
        "now": now, "metrics": list(CTX.mon.hist)[-60:], "gpu": CTX.mon.gpu(),
        "renderer": rend, "jobs": jobs, "events": events, "devices": devs, "requests": reqs,
        "renders": renders, "settings": {k: v for k, v in settings.items() if k != "admin_pw_hash"},
        "summary": {
            "connected": sum(1 for d in devs if d["online"]),
            "streaming": sum(1 for d in devs if d["streaming"]),
            "unique_streams": len(unique_streams),
            "live_encoders": 0,
            "render_running": sum(1 for j in jobs if j["status"] == "running"),
            "render_queued": sum(1 for j in jobs if j["status"] == "queued"),
            "seg_cache_mb": round(CTX.seg_cache_bytes / 1e6, 1),
        },
        "public_url": config.PUBLIC_URL,
        "share": share.laptops_overview(),
    })


async def admin_settings(request):
    b = await request.json()
    c = CTX.conn
    s = db.get_settings(c)
    changed = False
    if "bitrate_kbps" in b and int(b["bitrate_kbps"]) in (1000, 1500, 2000, 2500, 3000):
        changed |= s["bitrate_kbps"] != int(b["bitrate_kbps"])
        db.set_setting(c, "bitrate_kbps", int(b["bitrate_kbps"]))
    if "fps" in b and int(b["fps"]) in (30, 60):
        changed |= s["fps"] != int(b["fps"])
        db.set_setting(c, "fps", int(b["fps"]))
    if "transition_s" in b and 0.5 <= float(b["transition_s"]) <= 3:
        changed |= s["transition_s"] != float(b["transition_s"])
        db.set_setting(c, "transition_s", round(float(b["transition_s"]), 2))
    if "x264_preset" in b and b["x264_preset"] in ("veryfast", "faster", "fast", "medium", "slow"):
        changed |= s["x264_preset"] != b["x264_preset"]
        db.set_setting(c, "x264_preset", b["x264_preset"])
    if "video_sound_default" in b:
        db.set_setting(c, "video_sound_default", bool(b["video_sound_default"]))
    if "default_media" in b:
        mid = b["default_media"]
        if mid is None or c.execute("SELECT 1 FROM media WHERE id=? AND kind='image' AND status='ready'",
                                    (mid,)).fetchone():
            db.set_setting(c, "default_media", mid)
            changed = True
    if share.save_settings(b):
        db.log_event(c, "info", "admin", f"Setări partajare ecran modificate de {request['user']['username']}")
    if changed:
        content.sync_all(c)
        db.log_event(c, "info", "admin", f"Setări modificate de {request['user']['username']}")
    CTX.touch()
    return J({"ok": True})


def rename_device(did, name, loc=None):
    """Display name only: device id, credentials and stream URL never change.
    The identification screen is re-rendered (a few seconds) with the new name."""
    c = CTX.conn
    row = c.execute("SELECT name FROM devices WHERE id=?", (did,)).fetchone()
    if loc is not None:
        c.execute("UPDATE devices SET location=? WHERE id=?", (str(loc).strip()[:120], did))
    if row and row["name"] != name:
        c.execute("UPDATE devices SET name=? WHERE id=?", (name, did))
        mid = config.ID_MEDIA_PREFIX + did
        c.execute("UPDATE media SET status='processing' WHERE id=?", (mid,))
        db.queue_job(c, "prep", mid, 1)
        return True
    return False


def _clean_device_name(v):
    v = re.sub(r"[\x00-\x1f]", "", str(v or "")).strip()
    return v[:40]


async def admin_device(request):
    did = request.match_info["id"]
    b = await request.json()
    if did not in config.DEVICE_IDS:
        raise web.HTTPNotFound()
    name = _clean_device_name(b.get("name"))
    if not name:
        return err("Scrie un nume.")
    rename_device(did, name, b.get("loc", ""))
    CTX.touch()
    return J({"ok": True})


async def devices_names(request):
    b = await request.json()
    names = b.get("names") or {}
    clean = {}
    for did, v in names.items():
        if did not in config.DEVICE_IDS:
            continue
        n = _clean_device_name(v)
        if not n:
            return err("Fiecare ecran are nevoie de un nume.", field=did)
        clean[did] = n
    changed = [did for did, n in clean.items() if rename_device(did, n)]
    if changed:
        db.log_event(CTX.conn, "info", "devices", f"Ecrane redenumite de {request['user']['username']}: "
                     + ", ".join(f"{d.upper()} → {clean[d]}" for d in changed))
    CTX.touch()
    return J({"ok": True, "changed": changed})


async def test_start(request):
    c = CTX.conn
    now = time.time()
    st = CTX.get_state()
    if st.test_active_at(cut_n(now)):
        return J({"ok": True, "already": True})
    db.set_setting(c, "test_mode", {"start_n": cut_n(now), "end_n": None, "started_at": now,
                                    "by": request["user"]["username"]})
    content.sync_all(c)
    db.log_event(c, "warn", "test", f"Mod test pornit de {request['user']['username']}: "
                 "toate ecranele afișează identificarea")
    CTX.touch()
    return J({"ok": True})


async def test_stop(request):
    c = CTX.conn
    now = time.time()
    t = db.get_settings(c).get("test_mode") or {}
    if t.get("start_n") is not None and not t.get("end_n"):
        t["end_n"] = max(cut_n(now), t["start_n"])
        db.set_setting(c, "test_mode", t)
        db.log_event(c, "info", "test", f"Mod test oprit de {request['user']['username']}: "
                     "ecranele revin la playlisturi și programări")
    CTX.touch()
    return J({"ok": True})


async def admin_device_revoke(request):
    did = request.match_info["id"]
    CTX.conn.execute("UPDATE devices SET token_hash=NULL, hostname=NULL, machine_id=NULL, health=NULL WHERE id=?",
                     (did,))
    db.log_event(CTX.conn, "warn", "admin", f"Acces revocat pentru {did.upper()}", did)
    CTX.touch()
    return J({"ok": True})


async def admin_enroll_window(request):
    b = await request.json()
    mins = max(0, min(240, int(b.get("minutes") or 0)))
    until = time.time() + mins * 60 if mins else 0
    db.set_setting(CTX.conn, "enroll_open_until", until)
    db.log_event(CTX.conn, "info", "admin", f"Înregistrare automată {'deschisă ' + str(mins) + ' min' if mins else 'închisă'}")
    CTX.touch()
    return J({"ok": True, "until": until})


async def admin_enroll_decide(request):
    rid, action = request.match_info["id"], request.match_info["action"]
    c = CTX.conn
    r = c.execute("SELECT * FROM enroll_requests WHERE id=? AND status='pending'", (rid,)).fetchone()
    if not r:
        return err("Cererea nu mai e în așteptare.", 404)
    now = time.time()
    if action == "approve":
        # approving replaces any previous registration of this slot
        c.execute("UPDATE devices SET token_hash=NULL WHERE id=?", (r["device_id"],))
        c.execute("UPDATE enroll_requests SET status='approved', decided=? WHERE id=?", (now, rid))
    else:
        c.execute("UPDATE enroll_requests SET status='rejected', decided=? WHERE id=?", (now, rid))
    db.log_event(c, "info", "admin", f"Cerere {r['device_id'].upper()} ({r['hostname']}): "
                 f"{'aprobată' if action == 'approve' else 'respinsă'}", r["device_id"])
    CTX.touch()
    return J({"ok": True})


async def admin_retry(request):
    c = CTX.conn
    c.execute("UPDATE renders SET status='queued', error=NULL WHERE status='failed'")
    for (h,) in c.execute("SELECT hash FROM renders WHERE status='queued'").fetchall():
        c.execute("DELETE FROM jobs WHERE type='render' AND key=? AND status='failed'", (h,))
        db.queue_job(c, "render", h, 3)
    for (mid,) in c.execute("SELECT id FROM media WHERE status='failed'").fetchall():
        c.execute("UPDATE media SET status='processing', error=NULL WHERE id=?", (mid,))
        db.queue_job(c, "prep", mid, 2)
    CTX.touch()
    return J({"ok": True})


# --------------------------------------------------------------------------- background
def maintenance():
    c = CTX.conn
    now = time.time()
    st = CTX.get_state()
    cut = cut_n(now)
    changed = False
    # a newer "play now" that is ready replaces older ones on the same device
    for did in config.DEVICE_IDS:
        rows = [a for a in open_rows(st, did) if a["mode"] == "now"]
        newest_ready = None
        for a in rows:
            v = st.version_at(a["playlist_id"], cut)
            if v is not None and a["devices"][did][0] <= cut:
                newest_ready = a
                break
        if newest_ready:
            for a in rows:
                if a["seq"] < newest_ready["seq"]:
                    c.execute("UPDATE assignment_devices SET until_n=? WHERE assignment_id=? AND device_id=? "
                              "AND until_n IS NULL", (cut, a["id"], did))
                    changed = True
    # schedules past their end date
    today = datetime.fromtimestamp(now, timeline.TZ).date().isoformat()
    for a in st.assignments.values():
        if a["mode"] == "schedule" and not a["ended"] and a["to_date"] and a["to_date"] < today:
            _end_assignment(a["id"], cut)
            changed = True
    # online/offline transitions -> event log
    for d in c.execute("SELECT id,last_seen FROM devices"):
        on = bool(d["last_seen"] and now - d["last_seen"] < config.ONLINE_AFTER_S)
        was = CTX.online_prev.get(d["id"])
        if was is not None and was != on:
            db.log_event(c, "info" if on else "warn", "device", f"{d['id'].upper()} {'conectat' if on else 'deconectat'}",
                         d["id"])
        CTX.online_prev[d["id"]] = on
        if was is not None and was != on and share.MGR:
            share.MGR.bump()
    # stale uploads
    for u in c.execute("SELECT id FROM uploads WHERE created < ?", (now - 86400,)).fetchall():
        (config.UPLOAD_DIR / f"{u['id']}.part").unlink(missing_ok=True)
        c.execute("DELETE FROM uploads WHERE id=?", (u["id"],))
    if changed:
        CTX.touch()


async def background(app):
    async def loop():
        last_gc = 0
        while True:
            try:
                CTX.mon.sample(CTX.served_bytes)
                maintenance()
                if time.time() - last_gc > 300:
                    removed = content.gc(CTX.conn)
                    if removed:
                        log.info("gc removed %d renders", removed)
                    CTX.touch()
                    last_gc = time.time()
            except Exception:
                log.exception("maintenance failed")
            await asyncio.sleep(5)
    task = asyncio.create_task(loop())
    yield
    task.cancel()


# --------------------------------------------------------------------------- static
_INDEX = {}


def build_id():
    """Changes whenever a file of the panel changes (new deployment)."""
    if "build" not in _INDEX:
        newest = 0
        for f in (config.WEB_DIR / "assets").rglob("*"):
            if f.is_file() and f.suffix in (".js", ".css"):
                newest = max(newest, int(f.stat().st_mtime))
        newest = max(newest, int((config.WEB_DIR / "index.html").stat().st_mtime))
        _INDEX["build"] = str(newest)
    return _INDEX["build"]


async def index(request):
    """index.html with ?v=<file time> on our own scripts/styles, so browsers always load the
    version that is deployed (no stale cached app.js after an update)."""
    html = (config.WEB_DIR / "index.html").read_text(encoding="utf-8")
    key = html
    if _INDEX.get("key") != key:
        def ver(m):
            f = config.WEB_DIR / m.group(1).lstrip("/")
            try:
                return f'{m.group(1)}?v={int(f.stat().st_mtime)}"'
            except OSError:
                return m.group(0)
        html = re.sub(r'(/assets/[^"?]+\.(?:js|css))"', ver, html)
        html = html.replace("<head>", f'<head>\n<meta name="usamv-build" content="{build_id()}">', 1)
        _INDEX["key"], _INDEX["html"] = key, html
    return web.Response(text=_INDEX["html"], content_type="text/html",
                        headers={"Cache-Control": "no-cache, no-transform"})


async def healthz(request):
    CTX.conn.execute("SELECT 1").fetchone()
    rend, ts = db.kv_get(CTX.conn, "renderer", {})
    return J({"ok": True, "renderer_age_s": round(time.time() - ts, 1) if ts else None,
              "mediamtx": share.MGR.mtx_ok if share.MGR else None})


def make_app():
    global CTX
    CTX = Ctx()
    app = web.Application(middlewares=[guard], client_max_size=config.UPLOAD_CHUNK + 1024 * 1024)
    r = app.router
    r.add_get("/", index)
    r.add_get("/healthz", healthz)
    r.add_post("/api/auth/login", login)
    r.add_post("/api/auth/logout", logout)
    r.add_get("/api/auth/me", me)
    r.add_get("/api/state", api_state)
    r.add_post("/api/media/upload", upload_init)
    r.add_put("/api/media/upload/{id}/{idx:\\d+}", upload_chunk)
    r.add_post("/api/media/upload/{id}/complete", upload_complete)
    r.add_patch("/api/media/{id}", media_patch)
    r.add_delete("/api/media/{id}", media_delete)
    r.add_get("/media/{id}/{file}", media_file)
    r.add_get("/thumbs/{hash}/{idx:\\d+}.jpg", thumb)
    r.add_post("/api/playlists", playlist_save)
    r.add_put("/api/playlists/{id}", playlist_save)
    r.add_delete("/api/playlists/{id}", playlist_delete)
    r.add_post("/api/play", play)
    r.add_post("/api/schedules/{id}/cancel", schedule_cancel)
    r.add_post("/api/devices/stop", devices_stop)
    r.add_post("/api/devices/names", devices_names)
    r.add_post("/api/test/start", test_start)
    r.add_post("/api/test/stop", test_stop)
    r.add_get("/hls/{dev}/live.m3u8", hls_playlist)
    r.add_get("/hls/{dev}/init/{key}.mp4", hls_init)
    r.add_get("/hls/{dev}/s/{hash}/{idx:\\d+}/{n:\\d+}.m4s", hls_segment)
    r.add_post("/api/device/enroll", device_enroll)
    r.add_post("/api/device/enroll/poll", device_enroll_poll)
    r.add_post("/api/device/heartbeat", device_heartbeat)
    r.add_get("/api/admin/status", admin_status)
    r.add_post("/api/admin/unlock", admin_unlock)
    r.add_post("/api/admin/lock", admin_lock)
    r.add_get("/api/admin/overview", admin_overview)
    r.add_post("/api/admin/settings", admin_settings)
    r.add_post("/api/admin/devices/{id}", admin_device)
    r.add_post("/api/admin/devices/{id}/revoke", admin_device_revoke)
    r.add_post("/api/admin/enroll/window", admin_enroll_window)
    r.add_post("/api/admin/enroll/{id}/{action:approve|reject}", admin_enroll_decide)
    r.add_post("/api/admin/retry", admin_retry)
    share.setup(app, CTX, device_from_token)
    r.add_static("/assets/", config.WEB_DIR / "assets", append_version=False)
    app.cleanup_ctx.append(background)
    return app


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    web.run_app(make_app(), host="0.0.0.0", port=int(os.environ.get("USAMV_PORT", "8080")),
                access_log=None, print=None)


if __name__ == "__main__":
    main()
