"""Renderer integration test: prep all test media, render a playlist with every
media combination (image/video in all orders, short clip, rotated, 60 fps,
loop back to first) and report the plan, timing and outputs.

Run inside the server image with /data pointing at a throwaway directory:
  docker run --rm -v $PWD/tests:/tests -v /tmp/x:/data usamv/server python /tests/render_test.py
"""
import json, shutil, sys, time
sys.path.insert(0, "/app")
from usamv import config, db, content, renderer, specs, security

conn = db.connect()
files = {
    "p1": "photo_01.jpg", "p2": "photo_02_portrait.png", "v1": "video_01.mp4",
    "v2": "video_02_60fps.mp4", "v3": "video_03_rot.mov", "v4": "video_04_short.mp4",
}
for mid, fn in files.items():
    kind = "image" if fn.endswith((".jpg", ".png")) else "video"
    ext = fn.rsplit(".", 1)[1]
    d = specs.media_dir(mid); d.mkdir(parents=True, exist_ok=True)
    shutil.copy(f"/tests/media/{fn}", d / f"original.{ext}")
    conn.execute("INSERT OR REPLACE INTO media(id,kind,name,ext,status,created) VALUES(?,?,?,?,?,?)",
                 (mid, kind, fn, ext, "processing", time.time()))
renderer.prep_media(conn, config.SLATE_MEDIA_ID)
for mid in files:
    t = time.time(); renderer.prep_media(conn, mid)
    r = conn.execute("SELECT kind,width,height,duration,fps,has_audio FROM media WHERE id=?", (mid,)).fetchone()
    print(f"prep {mid}: {dict(r)} {time.time()-t:.2f}s")

# image->image, image->video, video->video, video->image, short clip, last->first
items = [{"k": "a", "mid": "p1", "dur": 5}, {"k": "b", "mid": "p2", "dur": 5}, {"k": "c", "mid": "v1"},
         {"k": "d", "mid": "v4"}, {"k": "e", "mid": "v2"}, {"k": "f", "mid": "v3"}, {"k": "g", "mid": "p1", "dur": 5}]
mode = sys.argv[1] if len(sys.argv) > 1 else "30"
if mode == "60":
    db.set_setting(conn, "fps", 60)
conn.execute("INSERT OR REPLACE INTO playlists(id,name,items,created,updated) VALUES('t1','All combos',?,?,?)",
             (json.dumps(items), time.time(), time.time()))
content.sync_all(conn)
settings = db.get_settings(conn)
spec, h = specs.build_spec(conn, items, settings)
pieces, N, G, F = renderer.plan(spec)
print(f"plan: fps={F} G={G} N={N} frames = {N/F:.3f}s loop, {N//G} segments")
for p in pieces:
    print("  ", p)
t0 = time.time()
while True:
    job = renderer.claim(conn)
    if not job:
        break
    tj = time.time(); renderer.process(conn, job)
    st = conn.execute("SELECT status,error FROM jobs WHERE id=?", (job["id"],)).fetchone()
    print(f"job {job['type']} {job['key'][:10]} -> {st['status']} {st['error'] or ''} in {time.time()-tj:.1f}s")
r = conn.execute("SELECT * FROM renders WHERE hash=?", (h,)).fetchone()
print("render", h, r["status"], "segments", r["segments"], "init", r["init_key"], "deltas", r["deltas"])
print("meta", r["meta"])
