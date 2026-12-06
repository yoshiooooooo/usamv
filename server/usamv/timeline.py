"""Segment grid math, schedule evaluation (Europe/Bucharest, DST-safe) and
per-device content resolution.

Resolution is a pure function of the stored state and the segment number n,
so a device's stream is identical before and after a server restart.

Rule (predictable, documented for professors as "whatever started most
recently is on screen"):
  candidates at segment n = active "play now" assignments + schedule
  occurrences active at that moment, whose playlist has a ready render.
  The candidate with the latest activation wins (ties: most recently saved).
  When it ends, the next candidate shows again; with none, the default screen.
"""
import math
from datetime import datetime, date, time as dtime, timedelta
from zoneinfo import ZoneInfo

from . import config

TZ = ZoneInfo(config.TIMEZONE)
FAR = 1 << 62


def seg_index(t):
    return math.floor((t - config.EPOCH) * config.SEG_DEN / config.SEG_NUM)


def seg_ceil(t):
    return math.ceil((t - config.EPOCH) * config.SEG_DEN / config.SEG_NUM - 1e-9)


def seg_start(n):
    return config.EPOCH + n * config.SEG_NUM / config.SEG_DEN


def cut_n(now):
    """First segment not yet published to any player (changes take effect here)."""
    return seg_index(now)


def _hm(s):
    h, m = (s or "0:0").split(":")[:2]
    return dtime(int(h), int(m))


def occurrence_start(a, t):
    """Start timestamp of the occurrence of schedule `a` active at time t, else None."""
    local = datetime.fromtimestamp(t, TZ)
    d = local.date()
    if a["from_date"] and d.isoformat() < a["from_date"]:
        return None
    if a["to_date"] and d.isoformat() > a["to_date"]:
        return None
    if d.isoweekday() not in a["days"]:
        return None
    st = datetime.combine(d, _hm(a["start_time"]), TZ).timestamp()
    en = datetime.combine(d, _hm(a["end_time"]), TZ).timestamp()
    if st <= t < en:
        return st
    return None


def next_occurrence(a, now, horizon_days=120):
    """(start_ts, end_ts) of the next occurrence starting after now, else None."""
    local = datetime.fromtimestamp(now, TZ).date()
    for i in range(horizon_days):
        d = local + timedelta(days=i)
        iso = d.isoformat()
        if a["from_date"] and iso < a["from_date"]:
            continue
        if a["to_date"] and iso > a["to_date"]:
            return None
        if d.isoweekday() not in a["days"]:
            continue
        st = datetime.combine(d, _hm(a["start_time"]), TZ).timestamp()
        if st > now:
            return st, datetime.combine(d, _hm(a["end_time"]), TZ).timestamp()
    return None


def schedules_overlap(a, b):
    """True when two schedules can be active at the same moment."""
    if not (set(a["days"]) & set(b["days"])):
        return False
    a_from, b_from = a["from_date"] or "0000", b["from_date"] or "0000"
    a_to, b_to = a["to_date"] or "9999", b["to_date"] or "9999"
    if a_to < b_from or b_to < a_from:
        return False
    return _hm(a["start_time"]) < _hm(b["end_time"]) and _hm(b["start_time"]) < _hm(a["end_time"])


class State:
    """In-memory snapshot of everything resolution needs. Rebuilt on change."""

    def __init__(self, conn):
        import json
        r = conn.execute("SELECT value FROM settings WHERE key='test_mode'").fetchone()
        self.test = json.loads(r["value"]) if r else {}
        self.renders = {}
        for r in conn.execute("SELECT * FROM renders WHERE status='ready'"):
            self.renders[r["hash"]] = {
                "segments": r["segments"], "seg_frames": r["seg_frames"], "fps": r["fps"],
                "init_key": r["init_key"], "deltas": json.loads(r["deltas"] or "{}"),
                "meta": json.loads(r["meta"] or "{}"),
            }
        self.playlists = {}
        for p in conn.execute("SELECT * FROM playlists"):
            self.playlists[p["id"]] = {"id": p["id"], "name": p["name"], "items": json.loads(p["items"] or "[]"),
                                       "system": p["system"], "versions": []}
        for v in conn.execute("SELECT * FROM playlist_versions ORDER BY id"):
            pl = self.playlists.get(v["playlist_id"])
            if pl is not None:
                pl["versions"].append({"id": v["id"], "hash": v["render_hash"], "ready_n": v["ready_n"]})
        self.assignments = {}
        for a in conn.execute("SELECT * FROM assignments"):
            self.assignments[a["id"]] = {
                "id": a["id"], "playlist_id": a["playlist_id"], "mode": a["mode"],
                "from_date": a["from_date"], "to_date": a["to_date"],
                "days": json.loads(a["days"] or "[]"), "start_time": a["start_time"],
                "end_time": a["end_time"], "created": a["created"], "seq": a["seq"],
                "ended": a["ended"], "devices": {}}
        self.by_device = {d: [] for d in config.DEVICE_IDS}
        for r in conn.execute("SELECT * FROM assignment_devices"):
            a = self.assignments.get(r["assignment_id"])
            if a is None:
                continue
            a["devices"][r["device_id"]] = (r["from_n"], r["until_n"] if r["until_n"] is not None else FAR)
            if r["device_id"] in self.by_device:
                self.by_device[r["device_id"]].append(a)

    # -- playlist versions -------------------------------------------------
    def version_at(self, playlist_id, n):
        pl = self.playlists.get(playlist_id)
        if not pl:
            return None
        best = None
        for v in pl["versions"]:
            if v["ready_n"] is not None and v["ready_n"] <= n and v["hash"] in self.renders:
                if best is None or v["id"] > best["id"]:
                    best = v
        return best

    # -- resolution ----------------------------------------------------------
    def candidates(self, device_id, n):
        t = seg_start(n)
        out = []
        for a in self.by_device.get(device_id, ()):
            span = a["devices"].get(device_id)
            if not span or not (span[0] <= n < span[1]):
                continue
            if a["mode"] == "now":
                activation = span[0]
            else:
                occ = occurrence_start(a, t)
                if occ is None:
                    continue
                activation = max(seg_ceil(occ), span[0])
            v = self.version_at(a["playlist_id"], n)
            if v is None:
                continue
            out.append((activation, a["seq"], a, v))
        out.sort(key=lambda c: (c[0], c[1]), reverse=True)
        return out

    def test_active_at(self, n):
        t = self.test or {}
        return t.get("start_n") is not None and t["start_n"] <= n < (t.get("end_n") or FAR)

    def resolve(self, device_id, n):
        """-> dict(playlist_id, assignment_id, hash, idx, render) or None."""
        if self.test_active_at(n):
            pid = config.ID_PLAYLIST_PREFIX + device_id
            v = self.version_at(pid, n)
            if v is not None:  # identification screen outranks play-now and schedules
                r = self.renders[v["hash"]]
                idx = (n - max(self.test["start_n"], v["ready_n"])) % r["segments"]
                return {"playlist_id": pid, "assignment_id": None, "hash": v["hash"], "idx": idx, "render": r}
        c = self.candidates(device_id, n)
        if c:
            activation, _, a, v = c[0]
            pid, aid = a["playlist_id"], a["id"]
        else:
            v = self.version_at(config.DEFAULT_PLAYLIST_ID, n)
            if v is None:
                return None
            activation, pid, aid = v["ready_n"], config.DEFAULT_PLAYLIST_ID, None
        r = self.renders[v["hash"]]
        start = max(activation, v["ready_n"])
        idx = (n - start) % r["segments"]
        return {"playlist_id": pid, "assignment_id": aid, "hash": v["hash"], "idx": idx, "render": r}

    def latest_version(self, playlist_id):
        pl = self.playlists.get(playlist_id)
        return pl["versions"][-1] if pl and pl["versions"] else None
