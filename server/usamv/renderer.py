"""Background render worker (separate container, low priority, one job at a time).

Jobs
  prep   <media id>    probe uploads, build thumbnails / 1920x1080 stills
  render <hash>        turn a playlist spec into a seamless looping HLS render

A render is built from cached "pieces" (item bodies and 1.5 s crossfades,
including last -> first) encoded as near-lossless intermediates, then one
final x264 pass on the global segment grid produces fMP4 HLS segments.
Pieces are content-addressed, so editing a playlist only re-renders what
changed; identical playlists share one render.
"""
import hashlib
import json
import logging
import os
import shutil
import signal
import subprocess
import sys
import time

from . import config, content, db, fmp4, imaging, specs

log = logging.getLogger("usamv.renderer")
STOP = False


class JobError(Exception):
    pass


# --------------------------------------------------------------------------- utils
def heartbeat(conn, **info):
    db.kv_set(conn, "renderer", dict(info, ts=time.time(), pid=os.getpid()))


def run_ffmpeg(args, conn=None, total_frames=None, on_progress=None, timeout=None):
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-progress", "pipe:1", "-nostats"] + args
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    last_hb = 0
    start = time.time()
    try:
        for line in p.stdout:
            if line.startswith("frame=") and total_frames and on_progress:
                try:
                    on_progress(min(1.0, int(line.split("=")[1]) / total_frames))
                except ValueError:
                    pass
            if conn is not None and time.time() - last_hb > 5:
                last_hb = time.time()
                heartbeat(conn, state="busy")
            if timeout and time.time() - start > timeout:
                p.kill()
                raise JobError("ffmpeg timeout")
        p.wait()
    finally:
        if p.poll() is None:
            p.kill()
    err = p.stderr.read()
    if p.returncode != 0:
        raise JobError("ffmpeg failed: " + (err.strip().splitlines() or ["?"])[-1][:300])
    return err


def ffprobe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                         capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise JobError("Fișierul nu poate fi citit (format necunoscut sau corupt).")
    return json.loads(out.stdout)


def _rate(s):
    try:
        a, b = s.split("/")
        return float(a) / float(b) if float(b) else 0.0
    except Exception:
        return 0.0


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(4 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


# --------------------------------------------------------------------------- prep
def prep_media(conn, mid):
    m = conn.execute("SELECT * FROM media WHERE id=?", (mid,)).fetchone()
    if m is None:
        return
    d = specs.media_dir(mid)
    if mid.startswith(config.ID_MEDIA_PREFIX):
        did = mid[len(config.ID_MEDIA_PREFIX):]
        dev = conn.execute("SELECT name, num FROM devices WHERE id=?", (did,)).fetchone()
        if dev is None:
            return
        d.mkdir(parents=True, exist_ok=True)
        name = dev["name"] or f"PC {dev['num']}"
        sub = "" if name.strip().upper() == f"PC {dev['num']}" else f"PC {dev['num']}"
        imaging.make_id_image(d / "norm.png", d / "thumb.jpg", d / "view.jpg", name, sub)
        sha = hashlib.sha256(f"id-v1|{name}|{sub}".encode()).hexdigest()
        conn.execute("UPDATE media SET status='ready', error=NULL, sha256=? WHERE id=?", (sha, mid))
        return
    if mid == config.SLATE_MEDIA_ID:
        d.mkdir(parents=True, exist_ok=True)
        imaging.make_slate(d / "norm.png", d / "thumb.jpg", d / "view.jpg")
        conn.execute("UPDATE media SET status='ready', error=NULL WHERE id=?", (mid,))
        return
    src = specs.media_original(m)
    if not src.exists():
        raise JobError("Fișierul original lipsește.")
    sha = sha256_file(src)
    if m["kind"] == "image":
        try:
            w, h = imaging.prepare_image(src, d / "norm.png", d / "thumb.jpg", d / "view.jpg")
        except Exception as e:
            raise JobError("Imaginea nu poate fi deschisă: %s" % e)
        conn.execute("UPDATE media SET status='ready', error=NULL, width=?, height=?, sha256=? WHERE id=?",
                     (w, h, sha, mid))
        return
    info = ffprobe(src)
    vs = [s for s in info.get("streams", []) if s.get("codec_type") == "video"
          and s.get("disposition", {}).get("attached_pic", 0) == 0]
    if not vs:
        raise JobError("Clipul nu conține imagine video.")
    v = vs[0]
    dur = float(info.get("format", {}).get("duration") or v.get("duration") or 0)
    if dur < 0.5:
        raise JobError("Clipul e prea scurt (sub o jumătate de secundă).")
    fps = _rate(v.get("avg_frame_rate") or "") or _rate(v.get("r_frame_rate") or "") or 30.0
    w, h = int(v.get("width") or 0), int(v.get("height") or 0)
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    if abs(rot) in (90, 270):
        w, h = h, w
    has_audio = int(any(s.get("codec_type") == "audio" for s in info.get("streams", [])))
    hdr = int(v.get("color_transfer") in ("smpte2084", "arib-std-b67"))
    poster = d / "poster_full.jpg"
    run_ffmpeg(["-ss", "%.3f" % min(1.0, dur * 0.1), "-i", str(src), "-frames:v", "1",
                "-vf", "scale=1280:-2", "-q:v", "3", str(poster)], timeout=300)
    imaging.thumb_from_frame(poster, d / "thumb.jpg")
    shutil.move(str(poster), str(d / "view.jpg"))
    conn.execute("UPDATE media SET status='ready', error=NULL, width=?, height=?, duration=?, fps=?, "
                 "has_audio=?, hdr=?, sha256=? WHERE id=?", (w, h, dur, fps, has_audio, hdr, sha, mid))


# --------------------------------------------------------------------------- render plan
def plan(spec):
    """Frame-exact timeline. Returns (pieces, N, G, F, item_frames)."""
    F = spec["fps"]
    G = config.SEG_NUM * F // config.SEG_DEN
    T = int(round(spec["transition"] * F))
    items = spec["items"]
    d = []
    for it in items:
        if it["kind"] == "image":
            d.append(max(2, int(round(it["dur"] * F))))
        else:
            d.append(max(2, int(it["duration"] * F) - 1))
    n = len(items)
    if n == 1 and items[0]["kind"] == "image":
        t = [0]
    else:
        t = [min(T, d[i] // 2, d[(i + 1) % n] // 2) for i in range(n)]
    body = [d[i] - t[i - 1] - t[i] for i in range(n)]
    extra = [0] * n
    N = sum(body) + sum(t)
    P = (-N) % G
    if P:
        imgs = [i for i in range(n) if items[i]["kind"] == "image"]
        if imgs:
            extra[max(imgs, key=lambda i: body[i])] = P       # longer still: invisible
        else:
            j = max(range(n), key=lambda i: body[i])
            if P <= G // 2 or body[j] <= (G - P) + 1:
                extra[j] = P                                    # freeze <= 1.07 s before the crossfade
            else:
                extra[j] = -(G - P)                             # skip <= 1.07 s before the crossfade
    pieces = []
    for i in range(n):
        it = items[i]
        b = body[i] + extra[i]
        if b > 0:
            take = body[i] if extra[i] >= 0 else body[i] + extra[i]
            pieces.append({"type": "body", "item": i, "frames": b, "start": t[i - 1] if n > 1 or t[0] else 0,
                           "take": take})
        if t[i] > 0:
            j = (i + 1) % n
            pieces.append({"type": "xf", "item": i, "next": j, "frames": t[i], "a_start": d[i] - t[i], "b_start": 0})
    N = sum(p["frames"] for p in pieces)
    assert N % G == 0, (N, G)
    return pieces, N, G, F


def piece_key(spec, p):
    items = spec["items"]
    desc = {"pv": 2, "F": spec["fps"], "p": p,
            "a": {k: items[p["item"]].get(k) for k in ("sha", "kind", "has_audio", "hdr")},
            "b": {k: items[p["next"]].get(k) for k in ("sha", "kind", "has_audio", "hdr")} if p["type"] == "xf" else None}
    return hashlib.sha256(json.dumps(desc, sort_keys=True).encode()).hexdigest()[:32]


def _src(spec, i):
    it = spec["items"][i]
    if it["kind"] == "image":
        return specs.media_norm(it["mid"])
    return specs.media_dir(it["mid"]) / f"original.{it['ext']}"


def _input(spec, i, start_frame, F):
    it = spec["items"][i]
    if it["kind"] == "image":
        return ["-loop", "1", "-framerate", str(F), "-i", str(_src(spec, i))]
    args = []
    if start_frame > 0:
        args += ["-ss", "%.6f" % (start_frame / F)]
    return args + ["-i", str(_src(spec, i))]


TONEMAP = "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,"


def _vchain(spec, i, k, F, take):
    it = spec["items"][i]
    if it["kind"] == "image":
        return (f"[{k}:v]scale=1920:1080:out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1,"
                f"fps={F},trim=end_frame={take},tpad=stop=-1:stop_mode=clone")
    tm = TONEMAP if it.get("hdr") else ""
    return (f"[{k}:v]setpts=PTS-STARTPTS,{tm}scale=1920:1080:force_original_aspect_ratio=decrease:flags=bicubic:"
            f"out_color_matrix=bt709:out_range=tv,pad=1920:1080:-1:-1:color=black,setsar=1,fps={F},"
            f"format=yuv420p,trim=end_frame={take},tpad=stop=-1:stop_mode=clone")


def _achain(spec, i, k, take_samples, total_samples):
    it = spec["items"][i]
    if it["kind"] == "video" and it.get("has_audio"):
        return (f"[{k}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"atrim=end_sample={take_samples},asetpts=PTS-STARTPTS,apad=whole_len={total_samples},"
                f"atrim=end_sample={total_samples}")
    return f"anullsrc=r=48000:cl=stereo,atrim=end_sample={total_samples}"


def build_piece(spec, p, out, F, conn, on_progress=None):
    SPF = config.AUDIO_RATE // F
    S = p["frames"] * SPF
    if p["type"] == "body":
        args = _input(spec, p["item"], p["start"], F)
        fc = (_vchain(spec, p["item"], 0, F, p["take"]) + "[v];" +
              _achain(spec, p["item"], 0, p["take"] * SPF, S) + "[a]")
    else:
        t = p["frames"]
        args = _input(spec, p["item"], p["a_start"], F) + _input(spec, p["next"], p["b_start"], F)
        fc = (_vchain(spec, p["item"], 0, F, t) + "[va];" + _vchain(spec, p["next"], 1, F, t) + "[vb];"
              f"[va][vb]xfade=transition=fade:duration={t / F:.6f}:offset=0[v];" +
              _achain(spec, p["item"], 0, S, S) + f",afade=t=out:st=0:d={t / F:.6f}:curve=qsin[xa];" +
              _achain(spec, p["next"], 1, S, S) + f",afade=t=in:st=0:d={t / F:.6f}:curve=qsin[xb];"
              f"[xa][xb]amix=inputs=2:normalize=0:duration=longest,atrim=end_sample={S}[a]")
    tmp = out.with_suffix(".tmp.nut")
    run_ffmpeg(args + ["-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-frames:v", str(p["frames"]),
                       "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-pix_fmt", "yuv420p",
                       "-threads", str(config.RENDER_THREADS), "-c:a", "pcm_s16le", "-f", "nut", str(tmp)],
               conn=conn, total_frames=p["frames"], on_progress=on_progress, timeout=6 * 3600)
    os.replace(tmp, out)


def render(conn, h, set_progress):
    r = conn.execute("SELECT * FROM renders WHERE hash=?", (h,)).fetchone()
    if r is None:
        return
    spec = json.loads(r["spec"])
    for i in range(len(spec["items"])):
        if not _src(spec, i).exists():
            raise JobError("Lipsește un fișier media folosit în playlist.")
    conn.execute("UPDATE renders SET status='running', progress=0, error=NULL WHERE hash=?", (h,))
    pieces, N, G, F = plan(spec)
    todo = [(p, config.PIECE_DIR / (piece_key(spec, p) + ".nut")) for p in pieces]
    piece_frames = sum(p["frames"] for p, path in todo if not path.exists())
    total = piece_frames * 0.35 + N  # final x264 pass dominates
    done = 0.0
    for p, path in todo:
        if path.exists():
            os.utime(path)
            continue
        base, w = done, p["frames"] * 0.35
        build_piece(spec, p, path, F, conn, lambda x, base=base, w=w: set_progress((base + x * w) / total))
        done += w
    out = config.RENDER_DIR / (h + ".tmp")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    lst = out / "pieces.ffconcat"
    lst.write_text("ffconcat version 1.0\n" + "".join(f"file '{path}'\n" for _, path in todo))
    br = int(spec["bitrate"])
    level = "4.2" if F > 30 else "4.1"
    base = done
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(lst),
                "-filter_complex", f"[0:v]setpts=N/({F}*TB)[v];[0:a]asetpts=N/SR/TB[a]",
                "-map", "[v]", "-map", "[a]", "-frames:v", str(N), "-r", str(F),
                "-c:v", "libx264", "-preset", spec["preset"], "-crf", "20",
                "-maxrate", f"{br}k", "-bufsize", f"{br * 2}k", "-profile:v", "high", "-level:v", level,
                "-pix_fmt", "yuv420p", "-g", str(G), "-keyint_min", str(G), "-sc_threshold", "0",
                "-x264-params", "repeat-headers=1", "-threads", str(config.RENDER_THREADS),
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
                "-f", "hls", "-hls_time", "2", "-hls_segment_type", "fmp4", "-hls_playlist_type", "vod",
                "-hls_flags", "independent_segments", "-hls_fmp4_init_filename", "init.mp4",
                "-hls_segment_filename", str(out / "seg_%05d.m4s"), str(out / "index.m3u8")],
               conn=conn, total_frames=N, on_progress=lambda x: set_progress((base + x * N) / total * 0.97),
               timeout=12 * 3600)
    lst.unlink()
    # ---- validate and finalise
    M = N // G
    init = (out / "init.mp4").read_bytes()
    ts = fmp4.init_timescales(init)
    deltas = {}
    for tid, scale in ts.items():
        if (config.SEG_NUM * scale) % config.SEG_DEN:
            raise JobError(f"timescale {scale} not on the segment grid")
        deltas[str(tid)] = config.SEG_NUM * scale // config.SEG_DEN
    segs = sorted(out.glob("seg_*.m4s"))
    if len(segs) != M:
        raise JobError(f"expected {M} segments, got {len(segs)}")
    vtid = min(int(k) for k in deltas)
    for idx, sp in enumerate(segs):
        b = fmp4.strip_sidx(sp.read_bytes())
        tf = fmp4.read_tfdts(b)
        if tf.get(vtid) != idx * deltas[str(vtid)]:
            raise JobError(f"segment {idx} off grid: {tf}")
        sp.write_bytes(b)
    # Seamless loop: the AAC encoder's priming frame makes every non-video track
    # one frame longer than the loop. Drop the surplus from the last segment so
    # timestamps stay strictly continuous when the loop wraps.
    dflt = fmp4._trex_defaults(init)
    last = segs[-1]
    lb = last.read_bytes()
    for tid_s, d in deltas.items():
        tid = int(tid_s)
        if tid == vtid:
            continue
        te = fmp4.track_end(lb, tid, dflt)
        if te is None:
            continue
        limit = M * d
        if te[1] > limit:
            per = dflt.get(tid) or 1024
            n_drop = (te[1] - limit + per - 1) // per
            lb = fmp4.drop_last_samples(lb, tid, n_drop)
            te2 = fmp4.track_end(lb, tid, dflt)
            log.info("loop audio trim: track %s end %s -> %s (limit %s)", tid, te[1], te2[1], limit)
    last.write_bytes(lb)
    init_key = hashlib.sha256(init).hexdigest()[:16]
    ip = config.INIT_DIR / f"{init_key}.mp4"
    if not ip.exists():
        ip.write_bytes(init)
    th = out / "thumbs"
    th.mkdir()
    run_ffmpeg(["-skip_frame", "nokey", "-i", str(out / "index.m3u8"), "-vf", "scale=320:180",
                "-fps_mode", "passthrough", "-q:v", "6", "-start_number", "0", str(th / "%05d.jpg")],
               conn=conn, timeout=3600)
    # item visible on each segment's first frame (matches the dashboard thumbnail)
    bounds, pos = [], 0
    for p in pieces:
        bounds.append((pos, pos + p["frames"], p))
        pos += p["frames"]
    item_at = []
    for idx in range(M):
        f = idx * G  # same frame as the thumbnail (segment keyframe)
        for a, b, p in bounds:
            if a <= f < b:
                i = p["item"] if p["type"] == "body" or f - a < (b - a) / 2 else p["next"]  # mid-crossfade: dominant item
                item_at.append(i)
                break
    meta = {"mids": [it["mid"] for it in spec["items"]], "item_at": item_at, "loop_s": N / F, "frames": N}
    (out / "meta.json").write_text(json.dumps(meta))
    final = config.RENDER_DIR / h
    shutil.rmtree(final, ignore_errors=True)
    os.replace(out, final)
    conn.execute("UPDATE renders SET status='ready', progress=1, segments=?, seg_frames=?, fps=?, init_key=?, "
                 "deltas=?, meta=?, ready_at=? WHERE hash=?",
                 (M, G, F, init_key, json.dumps(deltas), json.dumps(meta), time.time(), h))
    content.mark_render_ready(conn, h)



def prune_piece_cache():
    files = sorted(config.PIECE_DIR.glob("*.nut"), key=lambda f: f.stat().st_mtime)
    total = sum(f.stat().st_size for f in files)
    while files and total > config.PIECE_CACHE_MAX:
        f = files.pop(0)
        total -= f.stat().st_size
        f.unlink(missing_ok=True)


# --------------------------------------------------------------------------- loop
def claim(conn):
    return conn.execute(
        "UPDATE jobs SET status='running', attempts=attempts+1, updated=? WHERE id=("
        "SELECT id FROM jobs WHERE status='queued' ORDER BY priority, id LIMIT 1) AND status='queued' "
        "RETURNING *", (time.time(),)).fetchone()


def process(conn, job):
    last = [0.0]

    def set_progress(x):
        if time.time() - last[0] > 1.5:
            last[0] = time.time()
            conn.execute("UPDATE jobs SET progress=?, updated=? WHERE id=?", (x, time.time(), job["id"]))
            if job["type"] == "render":
                conn.execute("UPDATE renders SET progress=? WHERE hash=?", (x, job["key"]))

    heartbeat(conn, state="busy", job=f"{job['type']}:{job['key']}")
    t0 = time.time()
    try:
        if job["type"] == "prep":
            prep_media(conn, job["key"])
            content.sync_all(conn)
        elif job["type"] == "render":
            render(conn, job["key"], set_progress)
        conn.execute("UPDATE jobs SET status='done', progress=1, error=NULL, updated=? WHERE id=?",
                     (time.time(), job["id"]))
        log.info("job %s %s done in %.1fs", job["type"], job["key"], time.time() - t0)
        if job["type"] == "render":
            db.log_event(conn, "info", "render", f"Playlist pregătit ({job['key'][:8]}) în {time.time() - t0:.0f} s")
    except Exception as e:
        msg = str(e) if isinstance(e, JobError) else f"{type(e).__name__}: {e}"
        log.exception("job %s %s failed", job["type"], job["key"])
        final = job["attempts"] >= 3 or (isinstance(e, JobError) and job["type"] == "prep")
        conn.execute("UPDATE jobs SET status=?, error=?, priority=priority+1, updated=? WHERE id=?",
                     ("failed" if final else "queued", msg, time.time(), job["id"]))
        if final:
            if job["type"] == "prep":
                conn.execute("UPDATE media SET status='failed', error=? WHERE id=?", (msg, job["key"]))
            else:
                conn.execute("UPDATE renders SET status='failed', error=? WHERE hash=?", (msg, job["key"]))
            db.log_event(conn, "error", job["type"], msg)
        shutil.rmtree(config.RENDER_DIR / (job["key"] + ".tmp"), ignore_errors=True)
    finally:
        for f in config.PIECE_DIR.glob("*.tmp.nut"):
            f.unlink(missing_ok=True)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        os.nice(10)
    except OSError:
        pass

    def _stop(*_):
        global STOP
        STOP = True
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    conn = db.connect()
    # recover from a crash/restart mid-job
    conn.execute("UPDATE jobs SET status='queued' WHERE status='running'")
    conn.execute("UPDATE renders SET status='queued' WHERE status='running'")
    for p in config.RENDER_DIR.glob("*.tmp"):
        shutil.rmtree(p, ignore_errors=True)
    for p in list(config.PIECE_DIR.glob("*.tmp.nut")) + list(config.TMP_DIR.glob("*")):
        shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    slate = conn.execute("SELECT status FROM media WHERE id=?", (config.SLATE_MEDIA_ID,)).fetchone()
    if slate["status"] != "ready" or not specs.media_norm(config.SLATE_MEDIA_ID).exists():
        prep_media(conn, config.SLATE_MEDIA_ID)
    for r in conn.execute("SELECT id, status FROM media WHERE id LIKE ?", (config.ID_MEDIA_PREFIX + "%",)).fetchall():
        if r["status"] != "ready" or not specs.media_norm(r["id"]).exists():
            prep_media(conn, r["id"])
    content.sync_all(conn)
    log.info("renderer ready")
    last_sync = time.time()
    while not STOP:
        job = claim(conn)
        if job is None:
            heartbeat(conn, state="idle")
            if time.time() - last_sync > 60:
                content.sync_all(conn)
                prune_piece_cache()
                last_sync = time.time()
            time.sleep(2)
            continue
        process(conn, job)
        prune_piece_cache()
    log.info("renderer stopped")


if __name__ == "__main__":
    sys.exit(main())
