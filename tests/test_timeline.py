"""Scheduling/resolution tests (Europe/Bucharest, DST). Run inside the server image:
  docker run --rm -v /opt/usamv/tests:/tests:ro usamv/server:latest python /tests/test_timeline.py
"""
import sys
from datetime import datetime
from zoneinfo import ZoneInfo
sys.path.insert(0, "/app")
from usamv import config, timeline as tl

TZ = ZoneInfo("Europe/Bucharest")
ok = fail = 0


def check(name, cond, info=""):
    global ok, fail
    if cond:
        ok += 1
        print("  PASS", name)
    else:
        fail += 1
        print("  FAIL", name, info)


def ts(y, mo, d, h, mi):
    return datetime(y, mo, d, h, mi, tzinfo=TZ).timestamp()


def sched(days, start, end, frm="2026-01-01", to=None):
    return {"from_date": frm, "to_date": to, "days": days, "start_time": start, "end_time": end}


print("== DST: spring forward (Sun 2027-03-28, 03:00 -> 04:00 local)")
a = sched([7], "02:00", "05:00")
st = tl.occurrence_start(a, ts(2027, 3, 28, 2, 30))
check("active at 02:30 EET", st is not None)
check("start is 00:00 UTC", st == datetime(2027, 3, 28, 0, 0, tzinfo=ZoneInfo("UTC")).timestamp())
check("active at 04:30 EEST (after the jump)", tl.occurrence_start(a, ts(2027, 3, 28, 4, 30)) is not None)
check("inactive at 05:00 EEST", tl.occurrence_start(a, ts(2027, 3, 28, 5, 0)) is None)
nxt = tl.next_occurrence(a, ts(2027, 3, 27, 12, 0))
check("occurrence lasts 2 real hours (one hour skipped)", nxt and nxt[1] - nxt[0] == 2 * 3600, nxt)

print("== DST: fall back (Sun 2026-10-25, 04:00 -> 03:00 local)")
b = sched([1, 2, 3, 4, 5, 6, 7], "08:00", "16:00")
s_before = tl.next_occurrence(b, ts(2026, 10, 24, 0, 0))[0]
s_after = tl.next_occurrence(b, ts(2026, 10, 26, 0, 0))[0]
check("08:00 local = 05:00 UTC before DST end", datetime.fromtimestamp(s_before, ZoneInfo("UTC")).hour == 5)
check("08:00 local = 06:00 UTC after DST end", datetime.fromtimestamp(s_after, ZoneInfo("UTC")).hour == 6)
c = sched([7], "02:00", "05:00")
nx = tl.next_occurrence(c, ts(2026, 10, 24, 12, 0))
check("02:00-05:00 on fall-back night lasts 4 real hours", nx and nx[1] - nx[0] == 4 * 3600, nx)

print("== date range and weekdays")
d = sched([1, 2, 3, 4, 5], "08:00", "18:00", "2026-12-14", "2026-12-18")
check("Mon 14 Dec 10:00 active", tl.occurrence_start(d, ts(2026, 12, 14, 10, 0)) is not None)
check("Fri 18 Dec (end date inclusive) active", tl.occurrence_start(d, ts(2026, 12, 18, 17, 59)) is not None)
check("Sat 19 Dec inactive", tl.occurrence_start(d, ts(2026, 12, 19, 10, 0)) is None)
check("before start date inactive", tl.occurrence_start(d, ts(2026, 12, 11, 10, 0)) is None)
check("18:00 exactly is outside (end exclusive)", tl.occurrence_start(d, ts(2026, 12, 15, 18, 0)) is None)

print("== overlap detection")
check("same days, overlapping hours", tl.schedules_overlap(sched([1, 2], "08:00", "12:00"), sched([2, 3], "11:00", "13:00")))
check("touching hours do not overlap", not tl.schedules_overlap(sched([1], "08:00", "10:00"), sched([1], "10:00", "12:00")))
check("different days do not overlap", not tl.schedules_overlap(sched([1, 2, 3, 4, 5], "08:00", "18:00"), sched([6, 7], "08:00", "18:00")))
check("disjoint date ranges do not overlap", not tl.schedules_overlap(sched([1], "08:00", "18:00", "2026-01-01", "2026-01-31"),
                                                                     sched([1], "08:00", "18:00", "2026-02-01")))


print("== resolution: latest activation wins, fall back when it ends")
class FakeState(tl.State):
    def __init__(self):
        self.renders = {h: {"segments": 10, "seg_frames": 64, "fps": 30, "init_key": "k", "deltas": {}, "meta": {}}
                        for h in ("hA", "hB", "hD")}
        self.playlists = {
            "A": {"id": "A", "name": "A", "items": [], "system": 0, "versions": [{"id": 1, "hash": "hA", "ready_n": 0}]},
            "B": {"id": "B", "name": "B", "items": [], "system": 0, "versions": [{"id": 2, "hash": "hB", "ready_n": 0}]},
            config.DEFAULT_PLAYLIST_ID: {"id": config.DEFAULT_PLAYLIST_ID, "name": "d", "items": [], "system": 1,
                                         "versions": [{"id": 3, "hash": "hD", "ready_n": 0}]},
        }
        self.assignments = {}
        self.test = {}             # test mode off (added with the Test tab)
        self.by_device = {d: [] for d in config.DEVICE_IDS}

    def add(self, aid, pid, mode, seq, from_n, until_n=tl.FAR, **sch):
        a = {"id": aid, "playlist_id": pid, "mode": mode, "seq": seq, "ended": 0, "devices": {"pc01": (from_n, until_n)},
             "from_date": None, "to_date": None, "days": [], "start_time": None, "end_time": None}
        a.update(sch)
        self.assignments[aid] = a
        self.by_device["pc01"].append(a)


S = FakeState()
n = lambda t: tl.seg_index(t)
t9 = ts(2026, 12, 7, 9, 0)
check("nothing assigned -> default screen", S.resolve("pc01", n(t9))["playlist_id"] == config.DEFAULT_PLAYLIST_ID)
S.add("now", "A", "now", 1, n(ts(2026, 12, 7, 7, 0)))
check("play-now A shows A", S.resolve("pc01", n(t9))["playlist_id"] == "A")
S.add("sch", "B", "schedule", 2, n(ts(2026, 12, 1, 0, 0)), from_date="2026-12-01", to_date=None, days=[1, 2, 3, 4, 5],
      start_time="10:00", end_time="12:00")
check("before schedule: A", S.resolve("pc01", n(ts(2026, 12, 7, 9, 59)))["playlist_id"] == "A")
check("during schedule: B overrides play-now", S.resolve("pc01", n(ts(2026, 12, 7, 10, 30)))["playlist_id"] == "B")
check("after schedule: back to A", S.resolve("pc01", n(ts(2026, 12, 7, 12, 1)))["playlist_id"] == "A")
check("weekend: A", S.resolve("pc01", n(ts(2026, 12, 12, 10, 30)))["playlist_id"] == "A")
r = S.resolve("pc01", tl.seg_ceil(ts(2026, 12, 7, 10, 0)))  # first segment at/after 10:00
check("scheduled playlist starts from its beginning", r["idx"] == 0, r["idx"])
S.add("now2", "A", "now", 3, n(ts(2026, 12, 7, 11, 0)))
check("play-now started during a schedule takes over", S.resolve("pc01", n(ts(2026, 12, 7, 11, 30)))["playlist_id"] == "A")
S.assignments["now"]["devices"]["pc01"] = (n(ts(2026, 12, 7, 7, 0)), n(ts(2026, 12, 7, 8, 0)))
S.assignments["now2"]["devices"]["pc01"] = (n(ts(2026, 12, 7, 11, 0)), n(ts(2026, 12, 7, 11, 45)))
check("stopped play-now -> schedule visible again", S.resolve("pc01", n(ts(2026, 12, 7, 11, 50)))["playlist_id"] == "B")
check("stopped everything -> default screen", S.resolve("pc01", n(ts(2026, 12, 7, 13, 0)))["playlist_id"] == config.DEFAULT_PLAYLIST_ID)
S.playlists["B"]["versions"] = [{"id": 2, "hash": "hB", "ready_n": n(ts(2026, 12, 8, 10, 30))}]
check("schedule whose playlist is still rendering falls back", S.resolve("pc01", n(ts(2026, 12, 8, 10, 15)))["playlist_id"] == config.DEFAULT_PLAYLIST_ID)
check("...and switches when the render is ready, from the start",
      S.resolve("pc01", n(ts(2026, 12, 8, 10, 31)))["playlist_id"] == "B")

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
