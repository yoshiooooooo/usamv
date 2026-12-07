"""Playlist -> render spec -> content hash. Identical content shares one render."""
import hashlib
import json

from . import config

SPEC_VERSION = 4


def media_dir(mid):
    return config.MEDIA_DIR / mid


def media_original(m):
    return media_dir(m["id"]) / f"original.{m['ext']}"


def media_norm(mid):
    return media_dir(mid) / "norm.png"


def build_spec(conn, items, settings):
    """Return (spec, hash) or (None, reason) when some media is not ready yet."""
    out = []
    for it in items:
        m = conn.execute("SELECT * FROM media WHERE id=?", (it["mid"],)).fetchone()
        if m is None:
            continue  # deleted media is skipped
        if m["status"] != "ready":
            return None, "media_pending" if m["status"] in ("uploading", "processing") else "media_failed"
        e = {"mid": m["id"], "sha": m["sha256"], "kind": m["kind"]}
        if m["kind"] == "image":
            e["dur"] = max(1, int(it.get("dur") or 10))
        else:
            e["duration"] = round(float(m["duration"] or 0), 3)
            # a clip's own sound is used only if it is switched on for that clip (Media → Sunet)
            e["has_audio"] = int(bool(m["has_audio"]) and m["sound"] != 0)
            e["hdr"] = int(m["hdr"] or 0)
            e["ext"] = m["ext"]
        out.append(e)
    if not out:
        return None, "empty"
    spec = {"v": SPEC_VERSION, "fps": int(settings["fps"]), "bitrate": int(settings["bitrate_kbps"]),
            "transition": float(settings["transition_s"]), "preset": settings["x264_preset"], "items": out}
    h = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:24]
    return spec, h


def playlist_items(conn, pl_row, settings):
    items = json.loads(pl_row["items"] or "[]")
    if pl_row["id"] == config.DEFAULT_PLAYLIST_ID:
        mid = settings.get("default_media")
        ok = mid and conn.execute("SELECT 1 FROM media WHERE id=? AND status='ready'", (mid,)).fetchone()
        items = [{"k": "d", "mid": mid if ok else config.SLATE_MEDIA_ID, "dur": 10}]
    return items
