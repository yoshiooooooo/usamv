"""Live screen sharing from professors' laptops to the TVs.

    laptop app --WHIP (HTTPS, via this server)--> MediaMTX     (WebRTC ingest, no transcoding)
    MediaMTX --RTSP/TCP, internal--> 1 ffmpeg remux per session (-c copy)  --> MPEG-TS hub
    hub --HTTPS (same stream, fanned out)--> each selected mini PC (/share/<sid>/<pc>.ts)
    admin preview: WHEP from MediaMTX (the same incoming stream, nothing re-encoded)

One encoded stream leaves each laptop, whatever the number of TVs. Nothing is recorded:
only session metadata (who, when, which TVs, why it ended) is stored, in share_* tables.
Priority on a TV: test mode > live share > playlists/schedules (which are never modified).
"""
import asyncio
import base64
import csv
import io
import json
import logging
import os
import re
import secrets
import time
from datetime import datetime, timezone

import aiohttp
from aiohttp import web

from . import config, db, security, timeline

log = logging.getLogger("usamv.share")

TS = 188
INTERNAL_USER = "usamv-web"
INTERNAL_SECRET = secrets.token_urlsafe(32)   # new for every web start; MediaMTX asks us anyway
OUTCOMES = {
    "completed": "Încheiată",                 # stopped by the professor
    "admin": "Oprită de administrator",
    "disconnected": "Deconectată",            # laptop vanished / network lost / app crashed
    "failed": "Nu a pornit",                  # never delivered video
    "interrupted": "Întreruptă (server repornit)",
}
OK_OUTCOMES = ("completed", "admin")
SID_RE = re.compile(r"^sh[a-z0-9]{10}$")
ALNUM = "abcdefghijklmnopqrstuvwxyz0123456789"

CTX = None          # web.Ctx, set by setup()
MGR = None          # Manager


def now():
    return time.time()


def vtuple(v):
    try:
        return tuple(int(x) for x in re.findall(r"\d+", str(v or ""))[:3])
    except ValueError:
        return ()


def settings():
    return db.get_settings(CTX.conn)


def event(sid, ev, device_id=None, detail=None, username=None):
    CTX.conn.execute("INSERT INTO share_events(session_id,device_id,ts,event,detail,username) VALUES(?,?,?,?,?,?)",
                     (sid, device_id, now(), ev, (str(detail)[:500] if detail else None), username))


# =========================================================================== MediaMTX bridge
class MTX:
    def __init__(self):
        self.http = None

    def auth_header(self):
        return "Basic " + base64.b64encode(f"{INTERNAL_USER}:{INTERNAL_SECRET}".encode()).decode()

    async def start(self):
        self.http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12))

    async def close(self):
        if self.http:
            await self.http.close()

    async def api(self, path):
        url = f"{config.MTX_URL}:{config.MTX_API_PORT}/v3/{path}"
        async with self.http.get(url, headers={"Authorization": self.auth_header()}) as r:
            if r.status == 404:
                return None
            r.raise_for_status()
            return await r.json()

    async def api_post(self, path):
        url = f"{config.MTX_URL}:{config.MTX_API_PORT}/v3/{path}"
        async with self.http.post(url, headers={"Authorization": self.auth_header()}) as r:
            return r.status

    async def offer(self, kind, sid, sdp):
        """kind = whip | whep. Returns (status, answer_sdp, resource_path, link_headers)."""
        url = f"{config.MTX_URL}:{config.MTX_WEBRTC_PORT}/s/{sid}/{kind}"
        async with self.http.post(url, data=sdp.encode(), headers={
                "Content-Type": "application/sdp", "Authorization": self.auth_header()}) as r:
            body = await r.text()
            return r.status, body, r.headers.get("Location", ""), r.headers.getall("Link", [])

    async def delete(self, resource):
        if not resource or not resource.startswith("/s/"):
            return
        url = f"{config.MTX_URL}:{config.MTX_WEBRTC_PORT}{resource}"
        try:
            async with self.http.delete(url, headers={"Authorization": self.auth_header()}) as r:
                await r.read()
        except Exception as e:  # noqa: BLE001 – best effort
            log.info("mtx delete %s: %s", resource, e)

    async def kick_path(self, sid):
        """Disconnect every WebRTC session (publisher and previews) of a share path."""
        try:
            lst = await self.api("webrtcsessions/list?itemsPerPage=1000") or {}
        except Exception as e:  # noqa: BLE001
            log.info("mtx list sessions: %s", e)
            return
        for it in lst.get("items", []):
            if it.get("path") == f"s/{sid}":
                await self.api_post(f"webrtcsessions/kick/{it['id']}")


# =========================================================================== MPEG-TS hub
class Sub:
    __slots__ = ("q", "synced", "device_id", "bytes", "since")

    def __init__(self, device_id):
        self.q = asyncio.Queue(maxsize=600)   # ~600 chunks ≈ several seconds; beyond that we resync
        self.synced = False
        self.device_id = device_id
        self.bytes = 0
        self.since = now()


class Hub:
    """Reads one share from MediaMTX with ffmpeg (stream copy) and fans the MPEG-TS out.
    New or lagging viewers start cleanly at the next video key frame (MediaMTX asks the
    laptop's encoder for a key frame every 2 s)."""

    def __init__(self, sid):
        self.sid = sid
        self.proc = None
        self.subs = set()
        self.pat = None
        self.pmt = None
        self.pmt_pid = None
        self.video_pid = None
        self.ready = False            # first key frame seen
        self.last_data = 0.0
        self.bytes = 0
        self.keyframes = 0
        self.last_key = 0.0
        self.info = {}
        self.stderr = []
        self.restarts = 0
        self.stopped = False
        self.task = None

    def start(self):
        self.task = asyncio.create_task(self.run())

    async def run(self):
        while not self.stopped:
            started = now()
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.warning("hub %s: %s", self.sid, e)
            if self.stopped:
                break
            self.restarts += 1
            if now() - started > 30:
                self.restarts = 1
            if self.restarts > 5:
                log.warning("hub %s: remux keeps failing, giving up", self.sid)
                break
            await asyncio.sleep(1)

    async def run_once(self):
        url = (f"rtsp://{INTERNAL_USER}:{INTERNAL_SECRET}@{config.MTX_URL.split('://')[-1]}:"
               f"{config.MTX_RTSP_PORT}/s/{self.sid}")
        self.proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "info",
            "-rtsp_transport", "tcp", "-timeout", "8000000",
            "-fflags", "+nobuffer+genpts", "-flags", "low_delay",
            "-probesize", "500000", "-analyzeduration", "1500000",
            "-i", url,
            "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
            "-f", "mpegts", "-muxdelay", "0", "-muxpreload", "0", "-flush_packets", "1",
            "-mpegts_flags", "+resend_headers", "-pat_period", "0.5",
            "pipe:1",
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        err_task = asyncio.create_task(self.read_stderr(self.proc.stderr))
        buf = b""
        try:
            while True:
                chunk = await self.proc.stdout.read(TS * 64)
                if not chunk:
                    break
                buf += chunk
                n = len(buf) - len(buf) % TS
                if n:
                    self.feed(buf[:n])
                    buf = buf[n:]
        finally:
            if self.proc.returncode is None:
                try:
                    self.proc.kill()
                except ProcessLookupError:
                    pass
            await self.proc.wait()
            err_task.cancel()

    async def read_stderr(self, stream):
        while True:
            line = await stream.readline()
            if not line:
                return
            s = line.decode("utf-8", "replace").strip()
            if not s or "frame=" in s[:10]:
                continue
            self.stderr = (self.stderr + [s])[-12:]
            m = re.search(r"Video: (\w+)[^,]*,.*?(\d{3,5})x(\d{3,5}).*?([\d.]+) fps", s)
            if m and "Input" not in s:
                self.info["video"] = {"codec": m.group(1), "w": int(m.group(2)), "h": int(m.group(3)),
                                      "fps": float(m.group(4))}
            m = re.search(r"Audio: (\w+), (\d+) Hz, ([\w.]+)", s)
            if m:
                self.info["audio"] = {"codec": m.group(1), "rate": int(m.group(2)), "layout": m.group(3)}

    # ---------------------------------------------------------------- TS parsing
    def _section(self, pkt):
        off = 4
        if (pkt[3] >> 4) & 2:
            off += 1 + pkt[4]
        if off >= TS:
            return None
        off += 1 + pkt[off]  # pointer field
        return pkt[off:] if off < TS else None

    def _parse_pat(self, pkt):
        sec = self._section(pkt)
        if not sec or sec[0] != 0:
            return
        length = ((sec[1] & 0x0F) << 8) | sec[2]
        for i in range(8, min(3 + length - 4, len(sec) - 3), 4):
            prog = (sec[i] << 8) | sec[i + 1]
            if prog:
                self.pmt_pid = ((sec[i + 2] & 0x1F) << 8) | sec[i + 3]
                return

    def _parse_pmt(self, pkt):
        sec = self._section(pkt)
        if not sec or sec[0] != 2:
            return
        length = ((sec[1] & 0x0F) << 8) | sec[2]
        pinfo = ((sec[10] & 0x0F) << 8) | sec[11]
        i, end = 12 + pinfo, min(3 + length - 4, len(sec))
        while i + 5 <= end:
            stype = sec[i]
            pid = ((sec[i + 1] & 0x1F) << 8) | sec[i + 2]
            esl = ((sec[i + 3] & 0x0F) << 8) | sec[i + 4]
            if stype in (0x1B, 0x24, 0x02) and self.video_pid is None:
                self.video_pid = pid
            i += 5 + esl

    def feed(self, data):
        t = now()
        self.last_data = t
        self.bytes += len(data)
        key_at = -1
        for off in range(0, len(data), TS):
            if data[off] != 0x47:
                continue
            pid = ((data[off + 1] & 0x1F) << 8) | data[off + 2]
            if pid == 0:
                self.pat = data[off:off + TS]
                if self.pmt_pid is None:
                    self._parse_pat(self.pat)
            elif pid == self.pmt_pid:
                self.pmt = data[off:off + TS]
                if self.video_pid is None:
                    self._parse_pmt(self.pmt)
            elif pid == self.video_pid and key_at < 0 and data[off + 1] & 0x40 and (data[off + 3] >> 4) & 2 \
                    and data[off + 4] > 0 and data[off + 5] & 0x40:
                key_at = off   # PES start with random_access_indicator = key frame
        if key_at >= 0:
            self.keyframes += 1
            self.last_key = t
            if not self.ready:
                self.ready = True
                if MGR:
                    MGR.hub_ready(self.sid)
        for s in list(self.subs):
            if not s.synced:
                if key_at < 0 or not (self.pat and self.pmt):
                    continue
                payload = self.pat + self.pmt + data[key_at:]
                s.synced = True
            else:
                payload = data
            try:
                s.q.put_nowait(payload)
            except asyncio.QueueFull:
                # viewer too slow (network): drop its backlog and restart it at the next key frame
                while not s.q.empty():
                    s.q.get_nowait()
                s.synced = False

    def subscribe(self, device_id):
        s = Sub(device_id)
        self.subs.add(s)
        return s

    def unsubscribe(self, s):
        self.subs.discard(s)

    async def stop(self):
        self.stopped = True
        for s in list(self.subs):
            try:
                s.q.put_nowait(None)
            except asyncio.QueueFull:
                while not s.q.empty():
                    s.q.get_nowait()
                s.q.put_nowait(None)
        if self.proc and self.proc.returncode is None:
            try:
                self.proc.kill()
            except ProcessLookupError:
                pass
        if self.task:
            self.task.cancel()


# =========================================================================== sessions
class Live:
    """Runtime state of an active session (the database row is the permanent record)."""

    def __init__(self, row, devices):
        self.id = row["id"]
        self.laptop_id = row["laptop_id"]
        self.laptop_name = row["laptop_name"]
        self.devices = list(devices)
        self.released = set()
        self.status = row["status"]
        self.created = row["created"]
        self.started = row["started"]
        self.last_hb = now()
        self.stats = {}
        self.mtx = {}
        self.hub = None
        self.resource = None
        self.connected = {}           # device_id -> since
        self.errors = []
        self.bytes_prev = (0, now())
        self.kbps_in = 0


class Manager:
    def __init__(self):
        self.active = {}
        self._ev = asyncio.Event()
        self.mtx = MTX()
        self.mtx_ok = None
        self.mtx_err = ""
        self.last_retention = 0
        self.started = now()
        self.stopping = False

    # ----------------------------------------------------------- change notification (long polls)
    def bump(self):
        self._ev.set()
        self._ev = asyncio.Event()

    async def wait(self, timeout):
        ev = self._ev
        try:
            await asyncio.wait_for(ev.wait(), timeout)
        except asyncio.TimeoutError:
            pass

    # ----------------------------------------------------------- queries
    def busy_map(self):
        out = {}
        for s in self.active.values():
            for d in s.devices:
                if d not in s.released:
                    out[d] = s
        return out

    def test_active(self):
        return CTX.get_state().test_active_at(timeline.cut_n(now()))

    def device_target(self, did):
        if self.test_active():
            return {"key": "playlist", "mode": "playlist"}
        s = self.busy_map().get(did)
        if s and s.status == "live" and s.hub and s.hub.ready:
            return {"key": f"share:{s.id}", "mode": "share", "session": s.id,
                    "url": f"{config.PUBLIC_URL}/share/{s.id}/{did}.ts", "laptop": s.laptop_name}
        return {"key": "playlist", "mode": "playlist"}

    def device_share(self, did):
        """For the dashboard: is this TV currently showing a live share?"""
        t = self.device_target(did)
        if t["mode"] != "share":
            s = self.busy_map().get(did)
            if s and not self.test_active():
                return {"session": s.id, "laptop": s.laptop_name, "since": s.started or s.created,
                        "starting": True}
            return None
        s = self.active[t["session"]]
        return {"session": s.id, "laptop": s.laptop_name, "since": s.started or s.created,
                "connected": did in s.connected}

    # ----------------------------------------------------------- lifecycle
    def hub_ready(self, sid):
        s = self.active.get(sid)
        if not s:
            return
        if s.status != "live":
            s.status = "live"
            s.started = now()
            CTX.conn.execute("UPDATE share_sessions SET status='live', started=? WHERE id=?", (s.started, sid))
            event(sid, "live", detail="Fluxul a ajuns pe server; televizoarele trec pe partajare")
            db.log_event(CTX.conn, "info", "share", f"Partajare pornită: {s.laptop_name} → "
                         + ", ".join(d.upper() for d in s.devices))
        self.bump()

    async def end(self, sid, outcome, reason, by=None):
        s = self.active.pop(sid, None)
        t = now()
        row = CTX.conn.execute("SELECT * FROM share_sessions WHERE id=?", (sid,)).fetchone()
        if not row or row["status"] == "ended":
            return False
        if s:
            for did in list(s.connected):
                self.device_left(s, did, "sesiune încheiată", force=True)
            stats = dict(s.stats)
            stats["server"] = {"video": s.hub.info.get("video") if s.hub else None,
                               "audio": s.hub.info.get("audio") if s.hub else None,
                               "remux_restarts": max(0, (s.hub.restarts if s.hub else 0) - 0)}
            stats["mtx"] = s.mtx
            errors = s.errors
            bytes_in = int(s.mtx.get("bytesReceived") or (s.hub.bytes if s.hub else 0))
        else:
            stats, errors, bytes_in = json.loads(row["stats"] or "{}"), json.loads(row["errors"] or "[]"), row["bytes_in"]
        if outcome == "completed" and not row["started"]:
            outcome = "failed"
        CTX.conn.execute("UPDATE share_sessions SET status='ended', outcome=?, ended=?, end_reason=?, ended_by=?, "
                         "stats=?, errors=?, bytes_in=?, last_seen=COALESCE(last_seen, ?) WHERE id=?",
                         (outcome, t, reason, by, json.dumps(stats), json.dumps(errors[-20:]), bytes_in, t, sid))
        CTX.conn.execute("UPDATE share_session_devices SET released=? WHERE session_id=? AND released IS NULL", (t, sid))
        event(sid, "ended", detail=f"{OUTCOMES.get(outcome, outcome)}: {reason}", username=by)
        db.log_event(CTX.conn, "warn" if outcome not in OK_OUTCOMES else "info", "share",
                     f"Partajare încheiată ({OUTCOMES.get(outcome, outcome)}): {row['laptop_name']} – {reason}")
        self.bump()
        if s:
            if s.hub:
                await s.hub.stop()
            await self.mtx.delete(s.resource)
            await self.mtx.kick_path(sid)
        return True

    def device_joined(self, s, did):
        cur = s.connected.get(did)
        if cur:                       # a second connection of the same TV (reconnect overlap)
            cur[1] += 1
            return
        t = now()
        s.connected[did] = [t, 1]
        CTX.conn.execute("UPDATE share_session_devices SET first_connected=COALESCE(first_connected, ?) "
                         "WHERE session_id=? AND device_id=?", (t, s.id, did))
        event(s.id, "tv_connected", did)

    def device_left(self, s, did, why, force=False):
        cur = s.connected.get(did)
        if not cur:
            return
        cur[1] -= 1
        if cur[1] > 0 and not force:
            return
        s.connected.pop(did, None)
        t = now()
        CTX.conn.execute("UPDATE share_session_devices SET last_disconnected=?, connected_s=connected_s+? "
                         "WHERE session_id=? AND device_id=?", (t, t - cur[0], s.id, did))
        event(s.id, "tv_disconnected", did, why)

    async def recover(self):
        """At start-up nothing is live any more: finalise what the previous run left open."""
        c = CTX.conn
        for r in c.execute("SELECT id, last_seen, created FROM share_sessions WHERE status!='ended'").fetchall():
            t = r["last_seen"] or r["created"]
            c.execute("UPDATE share_sessions SET status='ended', outcome='interrupted', ended=?, "
                      "end_reason='Serverul a fost repornit în timpul partajării' WHERE id=?", (t, r["id"]))
            c.execute("UPDATE share_session_devices SET released=?, last_disconnected=COALESCE(last_disconnected, ?) "
                      "WHERE session_id=? AND released IS NULL", (t, t, r["id"]))
            c.execute("INSERT INTO share_events(session_id,ts,event,detail) VALUES(?,?,?,?)",
                      (r["id"], now(), "ended", "Întreruptă: serverul a fost repornit"))
            db.log_event(c, "warn", "share", f"Partajarea {r['id']} a fost închisă la repornirea serverului")
        # publishers left over from the previous run are kicked by tick() (orphan paths)

    async def tick(self):
        """Every second: MediaMTX stats, liveness, timeouts, retention."""
        t = now()
        st = settings()
        timeout = max(3, min(120, float(st.get("share_timeout_s") or 10)))
        paths = {}
        sessions = {}
        try:
            for it in (await self.mtx.api("paths/list?itemsPerPage=1000") or {}).get("items", []):
                paths[it["name"]] = it
            for it in (await self.mtx.api("webrtcsessions/list?itemsPerPage=1000") or {}).get("items", []):
                sessions.setdefault(it.get("path"), []).append(it)
            if self.mtx_ok is False:
                db.log_event(CTX.conn, "info", "share", "MediaMTX răspunde din nou")
            self.mtx_ok, self.mtx_err = True, ""
            # WebRTC sessions on paths without an active share (left over from a previous run,
            # or a session that just ended) are disconnected
            for path, lst in sessions.items():
                m = re.fullmatch(r"s/(sh[a-z0-9]{10})", path or "")
                if not m or m.group(1) not in self.active:
                    for it in lst:
                        await self.mtx.api_post(f"webrtcsessions/kick/{it['id']}")
        except Exception as e:  # noqa: BLE001
            # not during start-up (MediaMTX asks us to authorise its own API calls) or shutdown
            if not self.stopping and (self.mtx_ok or (self.mtx_ok is None and now() - self.started > 20)):
                db.log_event(CTX.conn, "error", "share", f"MediaMTX nu răspunde: {e}")
            self.mtx_ok, self.mtx_err = False, str(e)
        for sid, s in list(self.active.items()):
            p = paths.get(f"s/{sid}")
            pubs = [x for x in sessions.get(f"s/{sid}", []) if x.get("state") == "publish"]
            if p:
                b = int(p.get("bytesReceived") or 0)
                pb, pt = s.bytes_prev
                if t - pt >= 2:
                    s.kbps_in = round(max(0, b - pb) * 8 / 1000 / (t - pt)) if pb else 0
                    s.bytes_prev = (b, t)
                s.mtx = {"ready": p.get("ready"), "bytesReceived": b, "tracks": p.get("tracks"),
                         "readers": len(p.get("readers") or [])}
            if pubs:
                pub = pubs[0]
                s.mtx.update({k: pub.get(k) for k in ("remoteCandidate", "localCandidate", "peerConnectionEstablished",
                                                       "rtpPacketsReceived", "rtpPacketsLost", "rtpPacketsJitter")
                              if k in pub})
            # start reading as soon as MediaMTX has the stream
            if p and p.get("ready") and s.hub is None and s.status in ("starting", "live"):
                s.hub = Hub(sid)
                s.hub.start()
            if s.status == "starting" and t - s.created > 30:
                s.errors.append("Fluxul nu a ajuns pe server în 30 s (rețea sau firewall UDP/TCP 8189?)")
                await self.end(sid, "failed", "Conexiunea video nu s-a stabilit")
                continue
            if s.status == "live":
                stalled = t - (s.hub.last_data if s.hub else 0)
                if stalled > timeout and t - (s.started or t) > 2:
                    s.errors.append(f"Niciun cadru primit timp de {stalled:.0f} s")
                    await self.end(sid, "disconnected", "Laptopul a încetat să transmită (rețea, oprire sau blocare)")
                    continue
                if t - s.last_hb > max(30, timeout * 3):
                    s.errors.append("Aplicația nu mai răspunde")
                    await self.end(sid, "disconnected", "Aplicația de pe laptop nu mai răspunde")
                    continue
                CTX.conn.execute("UPDATE share_sessions SET last_seen=? WHERE id=?", (t, sid))
        if t - self.last_retention > 3600:
            self.last_retention = t
            days = max(7, int(st.get("share_history_days") or 365))
            cut = t - days * 86400
            old = [r[0] for r in CTX.conn.execute("SELECT id FROM share_sessions WHERE created < ? AND status='ended'",
                                                   (cut,)).fetchall()]
            for sid in old:
                CTX.conn.execute("DELETE FROM share_session_devices WHERE session_id=?", (sid,))
                CTX.conn.execute("DELETE FROM share_events WHERE session_id=?", (sid,))
                CTX.conn.execute("DELETE FROM share_sessions WHERE id=?", (sid,))
            if old:
                db.log_event(CTX.conn, "info", "share", f"Istoric: {len(old)} sesiuni mai vechi de {days} zile șterse")
            CTX.conn.execute("DELETE FROM laptop_requests WHERE status!='pending' AND created < ?", (t - 7 * 86400,))
            CTX.conn.execute("UPDATE laptop_requests SET status='expired' WHERE status='pending' AND created < ?",
                             (t - 7 * 86400,))


# =========================================================================== laptop auth + enrollment
def laptop_from_token(request):
    h = request.headers.get("Authorization", "")
    if not h.startswith("Bearer "):
        return None
    r = CTX.conn.execute("SELECT * FROM laptops WHERE token_hash=? AND revoked=0",
                         (security.token_hash(h[7:].strip()),)).fetchone()
    return r


def need_laptop(request):
    lp = laptop_from_token(request)
    if not lp:
        raise web.HTTPUnauthorized(text=json.dumps({"error": "Laptopul nu este înregistrat."}),
                                   content_type="application/json")
    t = now()
    if not lp["last_seen"] or t - lp["last_seen"] > 20:
        CTX.conn.execute("UPDATE laptops SET last_seen=?, last_ip=?, version=? WHERE id=?",
                         (t, client_ip(request), request.headers.get("X-USAMV-App", "")[:20], lp["id"]))
    return lp


def client_ip(request):
    return request.headers.get("X-Client-IP") or request.remote or "?"


def J(data, status=200, headers=None):
    return web.json_response(data, status=status, headers=headers,
                             dumps=lambda o: json.dumps(o, ensure_ascii=False))


def err(msg, status=400, **extra):
    return J(dict({"error": msg}, **extra), status)


_enroll_rate = {}


def _clean(v, n):
    return re.sub(r"[\x00-\x1f]", "", str(v or "")).strip()[:n]


async def laptop_enroll(request):
    b = await request.json()
    secret_hash = str(b.get("secret_hash", ""))
    if not re.fullmatch(r"[0-9a-f]{64}", secret_hash):
        return err("bad request")
    ip, t = client_ip(request), now()
    hits = [x for x in _enroll_rate.get(ip, []) if t - x < 3600]
    if len(hits) >= 30:
        return err("too many requests", 429)
    _enroll_rate[ip] = hits + [t]
    c = CTX.conn
    if c.execute("SELECT COUNT(*) FROM laptop_requests WHERE status='pending'").fetchone()[0] > 100:
        return err("too many pending requests", 429)
    host, user, machine = _clean(b.get("hostname"), 64), _clean(b.get("user"), 64), _clean(b.get("machine_id"), 80)
    c.execute("UPDATE laptop_requests SET status='superseded' WHERE machine_id=? AND win_user=? AND status='pending'",
              (machine, user))
    window = float(settings().get("laptop_enroll_open_until") or 0) > t
    status = "approved" if window else "pending"
    rid = security.new_id("lr")
    code = f"{int.from_bytes(os.urandom(2), 'big') % 9000 + 1000}"
    c.execute("INSERT INTO laptop_requests(id,hostname,win_user,machine_id,secret_hash,ip,code,created,status,note) "
              "VALUES(?,?,?,?,?,?,?,?,?,?)", (rid, host, user, machine, secret_hash, ip, code, t, status,
                                             "aprobat automat (înregistrare deschisă)" if window else ""))
    db.log_event(c, "info", "share", f"Cerere laptop de la {host} ({user}, {ip}): "
                 + ("aprobată automat" if window else f"așteaptă aprobarea, cod {code}"))
    MGR.bump()
    return J({"request_id": rid, "status": status, "code": code})


async def laptop_enroll_poll(request):
    b = await request.json()
    c = CTX.conn
    r = c.execute("SELECT * FROM laptop_requests WHERE id=?", (str(b.get("request_id", "")),)).fetchone()
    if not r or security.token_hash(str(b.get("secret", ""))) != r["secret_hash"]:
        return err("unknown request", 404)
    if r["status"] != "approved":
        return J({"status": r["status"], "code": r["code"]})
    tok = security.new_token()
    t = now()
    old = c.execute("SELECT * FROM laptops WHERE machine_id=? AND win_user=? AND machine_id!=''",
                    (r["machine_id"], r["win_user"])).fetchone()
    if old:   # same laptop and Windows user installed again: keep its number and name
        lid = old["id"]
        c.execute("UPDATE laptops SET token_hash=?, hostname=?, revoked=0, last_seen=?, last_ip=? WHERE id=?",
                  (security.token_hash(tok), r["hostname"], t, client_ip(request), lid))
    else:
        num = (c.execute("SELECT COALESCE(MAX(num),0) FROM laptops").fetchone()[0] or 0) + 1
        lid = f"lp{num:03d}"
        c.execute("INSERT INTO laptops(id,num,name,hostname,win_user,machine_id,token_hash,created,last_seen,last_ip) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?)", (lid, num, f"Laptop {num:02d}", r["hostname"], r["win_user"],
                                                  r["machine_id"], security.token_hash(tok), t, t, client_ip(request)))
    c.execute("UPDATE laptop_requests SET status='collected', laptop_id=?, decided=COALESCE(decided, ?) WHERE id=?",
              (lid, t, r["id"]))
    name = c.execute("SELECT name FROM laptops WHERE id=?", (lid,)).fetchone()["name"]
    db.log_event(c, "info", "share", f"Laptop înregistrat: {name} ({r['hostname']}, {r['win_user']})")
    MGR.bump()
    return J({"status": "approved", "token": tok, "laptop": {"id": lid, "name": name}})


# =========================================================================== laptop API
def devices_for_laptop(lp):
    t = now()
    busy = MGR.busy_map()
    test = MGR.test_active()
    out = []
    for d in CTX.conn.execute("SELECT * FROM devices ORDER BY num"):
        did = d["id"]
        online = bool(d["token_hash"] and d["last_seen"] and t - d["last_seen"] < config.ONLINE_AFTER_S)
        capable = vtuple(d["player_version"]) >= config.SHARE_MIN_PLAYER
        s = busy.get(did)
        mine = bool(s and s.laptop_id == lp["id"])
        if mine:
            state = "mine"
        elif test:
            state = "test"
        elif s:
            state = "busy"
        elif not online:
            state = "offline"
        elif not capable:
            state = "update"
        else:
            state = "ok"
        out.append({"id": did, "num": d["num"], "name": d["name"], "online": online, "state": state})
    return out


def own_session(lp):
    for s in MGR.active.values():
        if s.laptop_id == lp["id"]:
            return {"id": s.id, "status": s.status, "devices": [d for d in s.devices if d not in s.released]}
    return None


def share_settings():
    st = settings()
    return {"bitrate_kbps": int(st.get("share_bitrate_kbps") or 2000), "fps": int(st.get("share_fps") or 30),
            "audio": bool(st.get("share_audio", True)), "max_w": 1920, "max_h": 1080}


def laptop_payload(lp):
    devs = devices_for_laptop(lp)
    return {"laptop": {"id": lp["id"], "name": lp["name"]}, "devices": devs,
            "session": own_session(lp), "test": MGR.test_active(), "settings": share_settings(),
            "server_ok": MGR.mtx_ok is not False}


def payload_key(p):
    return security.token_hash(json.dumps(p, sort_keys=True))[:16]


async def laptop_devices(request):
    """Long poll: returns at once if the client's view (`v`) is out of date, otherwise when
    something changes (rename, online/offline, busy, test mode) or after ~25 s."""
    lp = need_laptop(request)
    known = request.query.get("v", "")
    deadline = now() + min(25.0, float(request.query.get("wait", "0") or 0))
    while True:
        p = laptop_payload(lp)
        k = payload_key(p)
        if k != known or now() >= deadline:
            p["v"] = k
            return J(p)
        await MGR.wait(max(0.1, deadline - now()))


async def session_create(request):
    lp = need_laptop(request)
    b = await request.json()
    req = _clean(b.get("client_req"), 64) or security.new_id("r")
    c = CTX.conn
    dup = c.execute("SELECT id FROM share_sessions WHERE laptop_id=? AND client_req=?", (lp["id"], req)).fetchone()
    if dup and dup["id"] in MGR.active:     # retried request: same session, no duplicate record
        return J({"session": dup["id"], "whip": f"/api/share/sessions/{dup['id']}/whip", "settings": share_settings()})
    wanted = [d for d in dict.fromkeys(b.get("devices") or []) if d in config.DEVICE_IDS]
    if not wanted:
        return err("Alege cel puțin un televizor.")
    states = {d["id"]: d for d in devices_for_laptop(lp)}
    # TVs of this laptop's own running share count as free: a new start replaces that share
    blocked = [d for d in wanted if states[d]["state"] not in ("ok", "mine")]
    if blocked:
        why = {"busy": "primește acum ecranul altui profesor", "offline": "nu răspunde",
               "update": "are nevoie de actualizarea player-ului", "test": "e în modul test"}
        return err("Unele televizoare nu pot fi alese acum: " + "; ".join(
            f"„{states[d]['name']}” {why.get(states[d]['state'], 'nu e disponibil')}" for d in blocked) + ".",
            409, devices=blocked)
    # one active session per laptop: an accepted new start replaces a leftover one (e.g. after an
    # app crash). Its TVs are released first, so they can be part of the new share.
    for old in [x for x in MGR.active.values() if x.laptop_id == lp["id"]]:
        await MGR.end(old.id, "disconnected", "Înlocuită de o partajare nouă de pe același laptop")
    states = {d["id"]: d for d in devices_for_laptop(lp)}
    blocked = [d for d in wanted if states[d]["state"] != "ok"]
    if blocked:   # another laptop took one of them while the old share was being closed
        return err("Unele televizoare tocmai au fost ocupate. Încearcă din nou.", 409, devices=blocked)
    t = now()
    sid = "sh" + "".join(secrets.choice(ALNUM) for _ in range(10))
    # no await between the availability check above and these inserts: atomic in this event loop
    c.execute("INSERT INTO share_sessions(id,client_req,laptop_id,laptop_name,hostname,win_user,ip,app_version,status,"
              "created,last_seen,errors,stats) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (sid, req, lp["id"], lp["name"], lp["hostname"], _clean(b.get("user"), 64) or lp["win_user"],
               client_ip(request), _clean(b.get("version"), 20), "starting", t, t, "[]", "{}"))
    names = {r["id"]: r["name"] for r in c.execute("SELECT id, name FROM devices")}
    for d in wanted:
        c.execute("INSERT INTO share_session_devices(session_id,device_id,device_name) VALUES(?,?,?)",
                  (sid, d, names.get(d, d)))
    event(sid, "created", detail="Televizoare: " + ", ".join(f"{d.upper()} {names.get(d)}" for d in wanted))
    row = c.execute("SELECT * FROM share_sessions WHERE id=?", (sid,)).fetchone()
    MGR.active[sid] = Live(row, wanted)
    MGR.bump()
    return J({"session": sid, "whip": f"/api/share/sessions/{sid}/whip", "settings": share_settings()})


def _own(request, lp):
    sid = request.match_info["sid"]
    s = MGR.active.get(sid)
    if not s or s.laptop_id != lp["id"]:
        row = CTX.conn.execute("SELECT status, outcome, end_reason FROM share_sessions WHERE id=? AND laptop_id=?",
                               (sid, lp["id"])).fetchone()
        raise web.HTTPGone(text=json.dumps({"error": "Partajarea nu mai e activă.", "status": "ended",
                                            "outcome": row["outcome"] if row else None,
                                            "reason": row["end_reason"] if row else None}),
                           content_type="application/json")
    return s


async def session_whip(request):
    lp = need_laptop(request)
    s = _own(request, lp)
    if s.resource:
        return err("Sesiunea transmite deja.", 409)
    sdp = await request.text()
    if not sdp.startswith("v=0") or len(sdp) > 64 * 1024:
        return err("SDP invalid.")
    try:
        status, answer, location, links = await MGR.mtx.offer("whip", s.id, sdp)
    except Exception as e:  # noqa: BLE001
        s.errors.append(f"WHIP: {e}")
        return err("Serverul video nu răspunde. Încearcă din nou.", 503)
    if status not in (200, 201):
        s.errors.append(f"WHIP {status}: {answer[:200]}")
        return err("Serverul video a refuzat conexiunea.", 502, detail=answer[:200])
    s.resource = location
    event(s.id, "publishing", detail="Conexiune WebRTC (WHIP) acceptată")
    return web.Response(status=201, text=answer, content_type="application/sdp",
                        headers={"Location": f"/api/share/sessions/{s.id}/whip", "Cache-Control": "no-store"})


async def session_heartbeat(request):
    lp = need_laptop(request)
    s = _own(request, lp)
    try:
        b = await request.json()
    except Exception:  # noqa: BLE001
        b = {}
    s.last_hb = now()
    keep = ("width", "height", "fps", "kbps", "target_kbps", "encoder", "hw", "limit", "rtt_ms", "loss",
            "avail_kbps", "ice", "candidate", "audio", "capture_w", "capture_h", "excluded", "cpu", "pc_state")
    s.stats = {k: b.get(k) for k in keep if k in b}
    s.stats["ts"] = s.last_hb
    if b.get("error"):
        s.errors.append(_clean(b.get("error"), 300))
        s.errors = s.errors[-20:]
    return J({"status": s.status, "devices": [d for d in s.devices if d not in s.released],
              "connected": sorted(s.connected)})


async def session_delete(request):
    lp = need_laptop(request)
    sid = request.match_info["sid"]
    s = MGR.active.get(sid)
    if s and s.laptop_id == lp["id"]:
        b = {}
        if request.can_read_body:
            try:
                b = await request.json()
            except Exception:  # noqa: BLE001
                b = {}
        reason = _clean(b.get("reason"), 160) or "Oprită de profesor (butonul X)"
        # kind: user = the professor pressed X; anything else (network, capture lost, app restart) is a disconnect
        outcome = "completed" if b.get("kind", "user") == "user" else "disconnected"
        if b.get("error"):
            s.errors.append(_clean(b.get("error"), 300))
        await MGR.end(sid, outcome, reason)
    return J({"ok": True})


# =========================================================================== mini PC side
async def device_play(request, device_from_token):
    """Long poll for player >= 1.1: what should this TV play right now?"""
    did = device_from_token(request)
    if not did:
        return err("unauthorized", 401)
    known = request.query.get("known", "")
    deadline = now() + min(25.0, float(request.query.get("wait", "0") or 0))
    while True:
        tgt = MGR.device_target(did)
        if tgt["key"] != known or now() >= deadline:
            if tgt["mode"] == "playlist":
                tgt["url"] = f"{config.PUBLIC_URL}/hls/{did}/live.m3u8"
            return J(tgt)
        await MGR.wait(max(0.1, deadline - now()))


async def device_stream(request, device_from_token):
    sid, dev = request.match_info["sid"], request.match_info["dev"]
    if device_from_token(request) != dev:
        raise web.HTTPUnauthorized(text="unauthorized")
    s = MGR.active.get(sid)
    if not s or dev not in s.devices or dev in s.released or not s.hub or not s.hub.ready or MGR.test_active():
        raise web.HTTPNotFound(text="no share")
    resp = web.StreamResponse(headers={"Content-Type": "video/mp2t", "Cache-Control": "no-store",
                                       "X-Accel-Buffering": "no"})
    await resp.prepare(request)
    hub = s.hub
    sub = hub.subscribe(dev)
    MGR.device_joined(s, dev)
    why = "conexiune închisă de mini PC"
    try:
        while True:
            try:
                chunk = await asyncio.wait_for(sub.q.get(), 15)
            except asyncio.TimeoutError:
                why = "niciun cadru timp de 15 s"
                break
            if chunk is None:
                why = "partajare oprită"
                break
            await resp.write(chunk)
            sub.bytes += len(chunk)
    except (ConnectionResetError, ConnectionError, asyncio.CancelledError):
        pass
    finally:
        hub.unsubscribe(sub)
        live = MGR.active.get(sid)
        if live:
            MGR.device_left(live, dev, why)
    return resp


# =========================================================================== MediaMTX auth hook
async def mtx_auth(request):
    # only reachable from inside the docker network: nginx always adds X-Client-IP
    if "X-Client-IP" in request.headers:
        raise web.HTTPNotFound()
    try:
        b = await request.json()
    except Exception:  # noqa: BLE001
        return web.Response(status=400)
    user, pw = b.get("user") or "", b.get("password") or ""
    tok = b.get("token") or ""
    ok = (user == INTERNAL_USER and secrets.compare_digest(pw, INTERNAL_SECRET)) or \
        secrets.compare_digest(tok, INTERNAL_SECRET)
    if not ok:
        return web.Response(status=401)
    action, path = b.get("action"), b.get("path") or ""
    if action == "api":
        return web.Response(status=200)
    m = re.fullmatch(r"s/(sh[a-z0-9]{10})", path)
    if not m or m.group(1) not in MGR.active:
        return web.Response(status=403)
    if action in ("publish", "read"):
        return web.Response(status=200)
    return web.Response(status=403)


# =========================================================================== admin
def _sess_dict(r, devs, live=None, events=None):
    d = {k: r[k] for k in ("id", "laptop_id", "laptop_name", "hostname", "win_user", "ip", "app_version", "status",
                           "outcome", "created", "started", "ended", "end_reason", "ended_by", "bytes_in")}
    end = r["ended"] or now()
    d["duration_s"] = round(end - r["started"], 1) if r["started"] else 0
    d["ok"] = r["outcome"] in OK_OUTCOMES if r["outcome"] else None
    d["outcome_label"] = OUTCOMES.get(r["outcome"], "Activă" if r["status"] != "ended" else "")
    d["errors"] = json.loads(r["errors"] or "[]")
    d["stats"] = json.loads(r["stats"] or "{}")
    d["devices"] = devs
    if events is not None:
        d["events"] = events
    return d


def _devs_of(sids):
    out = {}
    if not sids:
        return out
    q = ",".join("?" * len(sids))
    for r in CTX.conn.execute(f"SELECT * FROM share_session_devices WHERE session_id IN ({q}) ORDER BY device_id", sids):
        out.setdefault(r["session_id"], []).append(
            {"id": r["device_id"], "name": r["device_name"], "first_connected": r["first_connected"],
             "last_disconnected": r["last_disconnected"], "connected_s": round(r["connected_s"] or 0, 1),
             "released": r["released"]})
    return out


def health_of(s):
    st, t = s.stats, now()
    problems = []
    if s.status == "starting":
        return "connecting", ["se conectează"]
    stall = t - (s.hub.last_data if s.hub else s.created)
    if stall > 3:
        problems.append(f"fără date de {stall:.0f} s")
    if st.get("loss") and st["loss"] > 0.03:
        problems.append(f"pierderi {st['loss'] * 100:.1f}%")
    if st.get("rtt_ms") and st["rtt_ms"] > 250:
        problems.append(f"latență rețea {st['rtt_ms']:.0f} ms")
    if st.get("limit") in ("bandwidth", "cpu"):
        problems.append("limitat de " + ("rețea" if st["limit"] == "bandwidth" else "procesor"))
    if st.get("fps") and st.get("target_fps") and st["fps"] < 0.6 * st["target_fps"]:
        problems.append("cadre puține")
    if t - s.last_hb > 12:
        problems.append("aplicația nu raportează")
    if stall > 3 or t - s.last_hb > 12:
        return "poor", problems
    return ("fair" if problems else "good"), problems


async def admin_live(request):
    out = []
    names = {r["id"]: r["name"] for r in CTX.conn.execute("SELECT id, name FROM devices")}
    for s in sorted(MGR.active.values(), key=lambda x: x.created):
        row = CTX.conn.execute("SELECT * FROM share_sessions WHERE id=?", (s.id,)).fetchone()
        hl, problems = health_of(s)
        v = (s.hub.info.get("video") if s.hub else None) or {}
        out.append({
            "id": s.id, "laptop": s.laptop_name, "hostname": row["hostname"], "user": row["win_user"],
            "status": s.status, "created": s.created, "started": s.started,
            "duration_s": round(now() - s.started, 1) if s.started else 0,
            "devices": [{"id": d, "name": names.get(d, d), "connected": d in s.connected,
                         "released": d in s.released} for d in s.devices],
            "connected": len(s.connected),
            "width": s.stats.get("width") or v.get("w"), "height": s.stats.get("height") or v.get("h"),
            "fps": s.stats.get("fps"), "kbps": s.kbps_in or s.stats.get("kbps"), "target_kbps": s.stats.get("target_kbps"),
            "encoder": s.stats.get("encoder"), "hw": s.stats.get("hw"), "rtt_ms": s.stats.get("rtt_ms"),
            "loss": s.stats.get("loss"), "limit": s.stats.get("limit"), "ice": s.stats.get("candidate") or
            (s.mtx.get("remoteCandidate") if s.mtx else None), "audio": s.stats.get("audio"),
            "excluded": s.stats.get("excluded"), "health": hl, "problems": problems,
            "server_video": v, "errors": s.errors[-5:],
        })
    return J({"now": now(), "sessions": out, "mtx_ok": MGR.mtx_ok, "mtx_err": MGR.mtx_err,
              "settings": share_settings()})


async def admin_stop(request):
    sid = request.match_info["sid"]
    u = request["user"]["username"]
    if sid in MGR.active:
        event(sid, "admin_stop", username=u, detail="Oprită din Administrare")
        await MGR.end(sid, "admin", f"Oprită de administratorul „{u}”", by=u)
    return J({"ok": True})


async def admin_whep(request):
    sid = request.match_info["sid"]
    if sid not in MGR.active:
        return err("Partajarea nu mai e activă.", 404)
    sdp = await request.text()
    if not sdp.startswith("v=0") or len(sdp) > 64 * 1024:
        return err("SDP invalid.")
    status, answer, location, _ = await MGR.mtx.offer("whep", sid, sdp)
    if status not in (200, 201):
        return err("Previzualizarea nu e disponibilă acum.", 502)
    rid = location.rstrip("/").rsplit("/", 1)[-1]
    return web.Response(status=201, text=answer, content_type="application/sdp",
                        headers={"Location": f"/api/admin/share/{sid}/whep/{rid}"})


async def admin_whep_delete(request):
    sid, rid = request.match_info["sid"], request.match_info["rid"]
    if re.fullmatch(r"[0-9a-f-]{8,64}", rid):
        await MGR.mtx.delete(f"/s/{sid}/whep/{rid}")
    return J({"ok": True})


async def admin_preview_log(request):
    sid = request.match_info["sid"]
    u = request["user"]["username"]
    if sid in MGR.active:
        event(sid, "admin_preview", username=u, detail="Previzualizare mărită deschisă")
        db.log_event(CTX.conn, "info", "share", f"„{u}” a mărit previzualizarea partajării {MGR.active[sid].laptop_name}")
    return J({"ok": True})


def _hist_query(q):
    where, args = ["1=1"], []
    tz = timeline.TZ

    def day_ts(s, end=False):
        d = datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=tz)
        return d.timestamp() + (86400 if end else 0)
    try:
        if q.get("from"):
            where.append("s.created >= ?"); args.append(day_ts(q["from"]))
        if q.get("to"):
            where.append("s.created < ?"); args.append(day_ts(q["to"], True))
    except ValueError:
        pass
    if q.get("laptop"):
        where.append("s.laptop_id = ?"); args.append(q["laptop"])
    if q.get("tv"):
        where.append("EXISTS (SELECT 1 FROM share_session_devices d WHERE d.session_id=s.id AND d.device_id=?)")
        args.append(q["tv"])
    st = q.get("status")
    if st == "active":
        where.append("s.status != 'ended'")
    elif st == "ok":
        where.append("s.outcome IN ('completed','admin')")
    elif st == "problem":
        where.append("s.outcome IN ('disconnected','failed','interrupted')")
    elif st in OUTCOMES:
        where.append("s.outcome = ?"); args.append(st)
    if q.get("q"):
        like = "%" + q["q"].strip().lower() + "%"
        where.append("(lower(s.id) LIKE ? OR lower(s.laptop_name) LIKE ? OR lower(COALESCE(s.hostname,'')) LIKE ? "
                     "OR lower(COALESCE(s.win_user,'')) LIKE ? OR lower(COALESCE(s.end_reason,'')) LIKE ? OR EXISTS "
                     "(SELECT 1 FROM share_session_devices d WHERE d.session_id=s.id AND lower(d.device_name) LIKE ?))")
        args += [like] * 6
    sort = {"start": "COALESCE(s.started, s.created)", "end": "COALESCE(s.ended, 9e12)",
            "duration": "(COALESCE(s.ended, strftime('%s','now')) - COALESCE(s.started, COALESCE(s.ended, s.created)))"
            }.get(q.get("sort"), "COALESCE(s.started, s.created)")
    order = "ASC" if q.get("order") == "asc" else "DESC"
    return " AND ".join(where), args, f"{sort} {order}, s.created {order}"


async def admin_history(request):
    q = request.query
    where, args, order = _hist_query(q)
    per = max(10, min(200, int(q.get("per", "50") or 50)))
    page = max(1, int(q.get("page", "1") or 1))
    c = CTX.conn
    total = c.execute(f"SELECT COUNT(*) FROM share_sessions s WHERE {where}", args).fetchone()[0]
    rows = c.execute(f"SELECT s.* FROM share_sessions s WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?",
                     args + [per, (page - 1) * per]).fetchall()
    devs = _devs_of([r["id"] for r in rows])
    items = [_sess_dict(r, devs.get(r["id"], [])) for r in rows]
    # daily summaries for the days on this page (computed over all filtered sessions of that day)
    days = {}
    for it in items:
        days.setdefault(datetime.fromtimestamp(it["started"] or it["created"], timeline.TZ).date().isoformat(), None)
    summaries = {}
    for day in days:
        d0 = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timeline.TZ).timestamp()
        rs = c.execute(f"SELECT s.* FROM share_sessions s WHERE {where} AND COALESCE(s.started, s.created) >= ? "
                       f"AND COALESCE(s.started, s.created) < ?", args + [d0, d0 + 86400]).fetchall()
        dv = _devs_of([r["id"] for r in rs])
        tv_count = {}
        for lst in dv.values():
            for x in lst:
                tv_count[x["name"]] = tv_count.get(x["name"], 0) + 1
        total_s = sum(((r["ended"] or now()) - r["started"]) for r in rs if r["started"])
        summaries[day] = {
            "sessions": len(rs), "total_s": round(total_s), "laptops": len({r["laptop_id"] for r in rs}),
            "top_tvs": sorted(tv_count.items(), key=lambda kv: -kv[1])[:3],
            "problems": sum(1 for r in rs if r["outcome"] in ("disconnected", "failed", "interrupted")),
        }
    laptops = [dict(r) for r in c.execute("SELECT id, name, hostname FROM laptops ORDER BY num")]
    return J({"items": items, "total": total, "page": page, "per": per, "days": summaries, "laptops": laptops,
              "outcomes": OUTCOMES, "tz": config.TIMEZONE})


async def admin_session(request):
    sid = request.match_info["sid"]
    r = CTX.conn.execute("SELECT * FROM share_sessions WHERE id=?", (sid,)).fetchone()
    if not r:
        return err("Sesiune necunoscută.", 404)
    evs = [dict(e) for e in CTX.conn.execute("SELECT ts, event, device_id, detail, username FROM share_events "
                                             "WHERE session_id=? ORDER BY id", (sid,))]
    d = _sess_dict(r, _devs_of([sid]).get(sid, []), events=evs)
    live = MGR.active.get(sid)
    if live:   # still running: current figures instead of the ones stored at the end
        d["stats"] = dict(live.stats)
        d["bytes_in"] = int(live.mtx.get("bytesReceived") or 0)
        d["errors"] = live.errors[-20:]
        for t in d["devices"]:
            t["connected_now"] = t["id"] in live.connected
    return J(d)


def fmt_local(ts):
    if not ts:
        return ""
    return datetime.fromtimestamp(ts, timeline.TZ).strftime("%d.%m.%Y %H:%M:%S")


async def admin_history_csv(request):
    where, args, order = _hist_query(request.query)
    c = CTX.conn
    rows = c.execute(f"SELECT s.* FROM share_sessions s WHERE {where} ORDER BY {order} LIMIT 100000", args).fetchall()
    devs = _devs_of([r["id"] for r in rows])
    buf = io.StringIO()
    buf.write("﻿")   # Excel: UTF-8 with diacritics
    w = csv.writer(buf, delimiter=";")
    w.writerow(["ID sesiune", "Data", "Laptop", "ID laptop", "Calculator", "Utilizator Windows", "IP",
                "Început", "Sfârșit", "Durată (s)", "Durată", "Televizoare", "ID-uri televizoare",
                "Conectări televizoare", "Stare", "Reușită", "Motiv încheiere", "Oprită de", "Erori",
                "Rezoluție", "Cadre/s", "Codare", "Date primite (MB)", "Început UTC", "Sfârșit UTC"])
    for r in rows:
        d = _sess_dict(r, devs.get(r["id"], []))
        st = d["stats"]
        dur = d["duration_s"]
        tvc = " | ".join(f"{x['name']}: {fmt_local(x['first_connected'])[11:] or '—'}–"
                         f"{fmt_local(x['last_disconnected'])[11:] or '—'} ({round(x['connected_s'])} s)"
                         for x in d["devices"])
        utc = (lambda ts: datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ts else "")
        w.writerow([r["id"], fmt_local(r["started"] or r["created"])[:10], r["laptop_name"], r["laptop_id"],
                    r["hostname"] or "", r["win_user"] or "", r["ip"] or "",
                    fmt_local(r["started"])[11:], fmt_local(r["ended"])[11:], round(dur),
                    f"{int(dur // 3600):02d}:{int(dur % 3600 // 60):02d}:{int(dur % 60):02d}",
                    ", ".join(x["name"] for x in d["devices"]), ", ".join(x["id"].upper() for x in d["devices"]),
                    tvc, d["outcome_label"], "da" if d["ok"] else ("" if d["ok"] is None else "nu"),
                    r["end_reason"] or "", r["ended_by"] or "", " | ".join(d["errors"]),
                    f"{st.get('width')}x{st.get('height')}" if st.get("width") else "", st.get("fps") or "",
                    st.get("encoder") or "", round((r["bytes_in"] or 0) / 1e6, 1), utc(r["started"]), utc(r["ended"])])
    stamp = datetime.now(timeline.TZ).strftime("%Y%m%d-%H%M")
    db.log_event(c, "info", "share", f"Istoric partajări exportat CSV ({len(rows)} sesiuni) de {request['user']['username']}")
    return web.Response(body=buf.getvalue().encode("utf-8"), content_type="text/csv", charset="utf-8",
                        headers={"Content-Disposition": f'attachment; filename="usamv-partajari-{stamp}.csv"'})


# ----------------------------------------------------------------------- admin: laptops
def laptops_overview():
    c, t = CTX.conn, now()
    st = settings()
    active_by = {s.laptop_id: s.id for s in MGR.active.values()}
    laptops = []
    for r in c.execute("SELECT * FROM laptops WHERE revoked=0 ORDER BY num"):
        n = c.execute("SELECT COUNT(*) FROM share_sessions WHERE laptop_id=?", (r["id"],)).fetchone()[0]
        laptops.append({"id": r["id"], "num": r["num"], "name": r["name"], "hostname": r["hostname"],
                        "user": r["win_user"], "last_seen": r["last_seen"], "ip": r["last_ip"], "version": r["version"],
                        "online": bool(r["last_seen"] and t - r["last_seen"] < 60), "sessions": n,
                        "sharing": active_by.get(r["id"])})
    reqs = [dict(r) for r in c.execute("SELECT id, hostname, win_user, ip, code, created FROM laptop_requests "
                                       "WHERE status='pending' ORDER BY created")]
    return {"laptops": laptops, "requests": reqs, "enroll_open_until": st.get("laptop_enroll_open_until") or 0,
            "mtx_ok": MGR.mtx_ok, "mtx_err": MGR.mtx_err, "active": len(MGR.active)}


async def admin_laptop_decide(request):
    rid, action = request.match_info["id"], request.match_info["action"]
    c = CTX.conn
    r = c.execute("SELECT * FROM laptop_requests WHERE id=? AND status='pending'", (rid,)).fetchone()
    if not r:
        return err("Cererea nu mai e în așteptare.", 404)
    c.execute("UPDATE laptop_requests SET status=?, decided=? WHERE id=?",
              ("approved" if action == "approve" else "rejected", now(), rid))
    db.log_event(c, "info", "admin", f"Laptop {r['hostname']} ({r['win_user']}): "
                 f"{'aprobat' if action == 'approve' else 'respins'} de {request['user']['username']}")
    return J({"ok": True})


async def admin_laptop_window(request):
    b = await request.json()
    mins = max(0, min(480, int(b.get("minutes") or 0)))
    until = now() + mins * 60 if mins else 0
    db.set_setting(CTX.conn, "laptop_enroll_open_until", until)
    db.log_event(CTX.conn, "info", "admin", f"Înregistrare laptopuri {'deschisă ' + str(mins) + ' min' if mins else 'închisă'}")
    return J({"ok": True, "until": until})


async def admin_laptop(request):
    lid = request.match_info["id"]
    b = await request.json()
    name = _clean(b.get("name"), 40)
    if not name:
        return err("Scrie un nume.")
    CTX.conn.execute("UPDATE laptops SET name=? WHERE id=?", (name, lid))
    for s in MGR.active.values():
        if s.laptop_id == lid:
            s.laptop_name = name
    return J({"ok": True})


async def admin_laptop_revoke(request):
    lid = request.match_info["id"]
    for s in list(MGR.active.values()):
        if s.laptop_id == lid:
            await MGR.end(s.id, "admin", "Accesul laptopului a fost revocat", by=request["user"]["username"])
    CTX.conn.execute("UPDATE laptops SET revoked=1, token_hash=NULL WHERE id=?", (lid,))
    db.log_event(CTX.conn, "warn", "admin", f"Acces revocat pentru laptopul {lid} de {request['user']['username']}")
    MGR.bump()
    return J({"ok": True})


def save_settings(b):
    """Share settings from Administrare → Partajare ecran. Returns True if something changed."""
    c = CTX.conn
    changed = False
    rules = {"share_bitrate_kbps": (int, (1000, 1500, 2000, 2500, 3000, 4000)), "share_fps": (int, (30, 60)),
             "share_timeout_s": (int, (5, 10, 15, 30, 60)), "share_history_days": (int, (30, 90, 180, 365, 730, 1825))}
    for k, (typ, allowed) in rules.items():
        if k in b:
            v = typ(b[k])
            if v in allowed:
                db.set_setting(c, k, v)
                changed = True
    if "share_audio" in b:
        db.set_setting(c, "share_audio", bool(b["share_audio"]))
        changed = True
    if changed:
        MGR.bump()
    return changed


# =========================================================================== wiring
def setup(app, ctx, device_from_token):
    global CTX, MGR
    CTX = ctx

    async def lifecycle(app):
        global MGR
        MGR = Manager()
        await MGR.mtx.start()
        await MGR.recover()

        async def loop():
            while True:
                try:
                    await MGR.tick()
                except asyncio.CancelledError:
                    raise
                except Exception:  # noqa: BLE001
                    log.exception("share tick failed")
                await asyncio.sleep(1)
        task = asyncio.create_task(loop())
        yield
        task.cancel()
        for sid in list(MGR.active):
            await MGR.end(sid, "interrupted", "Serverul se oprește")
        await MGR.mtx.close()

    async def on_shutdown(app):
        if MGR:
            MGR.stopping = True
    app.on_shutdown.append(on_shutdown)
    app.cleanup_ctx.append(lifecycle)
    r = app.router
    r.add_post("/internal/mtx-auth", mtx_auth)
    r.add_post("/api/share/enroll", laptop_enroll)
    r.add_post("/api/share/enroll/poll", laptop_enroll_poll)
    r.add_get("/api/share/devices", laptop_devices)
    r.add_post("/api/share/sessions", session_create)
    r.add_post("/api/share/sessions/{sid}/whip", session_whip)
    r.add_post("/api/share/sessions/{sid}/heartbeat", session_heartbeat)
    r.add_delete("/api/share/sessions/{sid}", session_delete)
    r.add_delete("/api/share/sessions/{sid}/whip", session_delete)
    r.add_get("/api/device/play", lambda req: device_play(req, device_from_token))
    r.add_get("/share/{sid}/{dev}.ts", lambda req: device_stream(req, device_from_token))
    r.add_get("/api/admin/share/live", admin_live)
    r.add_post("/api/admin/share/{sid}/stop", admin_stop)
    r.add_post("/api/admin/share/{sid}/whep", admin_whep)
    r.add_delete("/api/admin/share/{sid}/whep/{rid}", admin_whep_delete)
    r.add_post("/api/admin/share/{sid}/preview", admin_preview_log)
    r.add_get("/api/admin/share/history", admin_history)
    r.add_get("/api/admin/share/history.csv", admin_history_csv)
    r.add_get("/api/admin/share/session/{sid}", admin_session)
    r.add_post("/api/admin/laptops/window", admin_laptop_window)
    r.add_post("/api/admin/laptops/requests/{id}/{action:approve|reject}", admin_laptop_decide)
    r.add_post("/api/admin/laptops/{id}", admin_laptop)
    r.add_post("/api/admin/laptops/{id}/revoke", admin_laptop_revoke)
