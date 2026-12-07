"""Static configuration and constants shared by the web app, renderer and CLI."""
import os
from pathlib import Path

DATA = Path(os.environ.get("USAMV_DATA", "/data"))
DB_PATH = DATA / "db" / "usamv.sqlite3"
MEDIA_DIR = DATA / "media"
UPLOAD_DIR = DATA / "uploads"
RENDER_DIR = DATA / "renders"
INIT_DIR = RENDER_DIR / "_init"
PIECE_DIR = DATA / "cache" / "pieces"
TMP_DIR = DATA / "tmp"
SYSTEM_DIR = DATA / "system"
WEB_DIR = Path(os.environ.get("USAMV_WEB", "/app/web"))

PUBLIC_URL = os.environ.get("USAMV_PUBLIC_URL", "https://usamv.tune-worx.com")
TIMEZONE = os.environ.get("USAMV_TZ", "Europe/Bucharest")

# ---- Global segment grid -------------------------------------------------
# Every stream on every device is cut on the same grid: segment n covers
# [EPOCH + n*SEG_DUR, EPOCH + (n+1)*SEG_DUR). 64/30 s = 64 frames at 30 fps,
# 128 frames at 60 fps, 100 AAC frames at 48 kHz, 32768 ticks at 15360 Hz.
EPOCH = 1767225600  # 2026-01-01T00:00:00Z
SEG_NUM, SEG_DEN = 64, 30
SEG_DUR = SEG_NUM / SEG_DEN
LIVE_WINDOW = 6           # segments listed in each live playlist
AUDIO_RATE = 48000

DEVICE_IDS = [f"pc{i:02d}" for i in range(1, 15)]
DEFAULT_PLAYLIST_ID = "__default__"
SLATE_MEDIA_ID = "__slate__"
ID_PLAYLIST_PREFIX = "__id__"      # per-device identification screen (test mode)
ID_MEDIA_PREFIX = "__idimg_"

# Defaults for admin-adjustable output settings (stored in the settings table).
DEFAULT_SETTINGS = {
    "bitrate_kbps": 1500,     # 1000 / 1500 / 2000
    "fps": 30,                # 30 / 60
    "transition_s": 1.5,      # crossfade length (not shown to professors)
    "x264_preset": "medium",
    "default_media": None,    # media id for the default screen, None = built-in slate
    "enroll_open_until": 0,   # unix time; devices enrolling before this are auto-approved
    "test_mode": {"start_n": None, "end_n": None, "started_at": 0, "by": None},
    # screen sharing from laptops (WHIP -> MediaMTX -> TVs); hidden from professors
    "share_bitrate_kbps": 2000,     # 1500 / 2000 (default) / ...
    "share_fps": 30,                # 30 / 60
    "share_audio": True,            # desktop audio (never the microphone)
    "share_timeout_s": 10,          # release TVs this long after the laptop stops sending
    "share_history_days": 365,      # retention of the stream history
    "laptop_enroll_open_until": 0,  # laptops installed before this are approved automatically
    "video_sound_default": False,   # newly uploaded clips play WITHOUT sound (switchable per clip in Media)
}

# ---- Screen sharing ------------------------------------------------------
MTX_URL = os.environ.get("USAMV_MTX_URL", "http://mediamtx")
MTX_WEBRTC_PORT = 8889
MTX_API_PORT = 9997
MTX_RTSP_PORT = 8554
SHARE_MIN_PLAYER = (1, 1, 0)   # mini PC player version that can switch to a live share

ONLINE_AFTER_S = 40          # device is "online" if it reported within this window
SESSION_TTL_S = 7 * 24 * 3600
SESSION_COOKIE = "usamv_session"
ADMIN_UNLOCK_S = 30 * 60      # Administrare stays unlocked this long after the last admin request
UPLOAD_CHUNK = 8 * 1024 * 1024
MAX_UPLOAD = 4 * 1024 ** 3
MIN_FREE_DISK = 3 * 1024 ** 3
RENDER_THREADS = int(os.environ.get("USAMV_RENDER_THREADS", "2"))
PIECE_CACHE_MAX = int(os.environ.get("USAMV_PIECE_CACHE_GB", "8")) * 1024 ** 3


def ensure_dirs():
    for d in (DB_PATH.parent, MEDIA_DIR, UPLOAD_DIR, RENDER_DIR, INIT_DIR, PIECE_DIR, TMP_DIR, SYSTEM_DIR):
        d.mkdir(parents=True, exist_ok=True)
