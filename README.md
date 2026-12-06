# USAMV – Ecrane campus (university digital signage)

14 TVs, each driven by a mini PC, controlled from one web panel:
**https://usamv.tune-worx.com**

Workflow for professors: **Upload media → Create playlist → Select TVs → Play now or schedule.**

**Test tab:** *Pornește testul* makes every TV show its own name (white on black) to identify
the screens in the building; *Oprește testul* resumes everything exactly as before (nothing is
changed or deleted). *Editează ecranele* renames the TVs (e.g. "PC 1" → "Sala 9"); names are
display-only – device IDs, credentials and stream URLs never change, no reinstall needed.

```
 Laptop (browser) ──HTTPS──▶ nginx (host) ──▶ usamv-web  (API, panel, live HLS)  ◀── SQLite ──▶ usamv-renderer
                                   ▲                         ▲                                    (ffmpeg, low priority)
 Mini PC 01..14 ───HTTPS 443 ──────┘  outgoing only          └── pre-rendered fMP4 segments on disk (/opt/usamv/data)
 (USAMV Player = small Go supervisor + mpv, hardware decoding)
```

## How it works (one paragraph)

When a playlist is saved, the renderer turns it **once** into a seamless looping
H.264/AAC video (1920×1080, 30/60 fps, 1.5 Mbps by default) with the 1.5 s
crossfades already built in – including last → first. Each mini PC has a permanent
stream URL (`/hls/pc05/live.m3u8`). The server builds that live HLS playlist on
the fly from the clock and the schedule, and only re-stamps timestamps of the
pre-rendered segments – **no encoder runs while streaming**, so 14 different
streams cost ~3 % of one CPU core. Devices that start the same playlist together
play in sync. Test mode makes every TV show its own name.

## Project layout (`/opt/usamv`)

| Path | What |
|---|---|
| `docker-compose.yml`, `.env` | the stack (2 containers, own network, port 127.0.0.1:8130) |
| `server/usamv/` | Python backend: `web.py` (API/HLS), `renderer.py`, `timeline.py` (scheduling), `fmp4.py`, `cli.py` |
| `web/` | control panel (React 18 + design system NXS from `design/`) |
| `player/` | Windows player source (Go) |
| `installer/` | NSIS script; `build.sh` fetches mpv and builds `dist/USAMV-Player-Setup.exe`, downloadable at **https://usamv.tune-worx.com/installer** |
| `nginx/usamv.conf` | copy of `/etc/nginx/sites-available/usamv` |
| `scripts/usamv` | management command (`/usr/local/bin/usamv`) |
| `data/` | **all state**: database, media, renders (back up with `usamv backup`) |
| `docs/` | documentation (below) |
| `tests/` | test scripts used to validate the system |
| `design/` | original Claude Design export (`USAMV.zip`) |

## Documentation

* [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) – server installation, update, nginx/HTTPS, resources
* [docs/WINDOWS-PLAYER.md](docs/WINDOWS-PLAYER.md) – installing the 14 mini PCs, BIOS & Windows settings
* [docs/PASSWORDS.md](docs/PASSWORDS.md) – accounts and password changes
* [docs/BACKUP.md](docs/BACKUP.md) – backup and restore
* [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) – what to check when something is wrong
* [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) – streaming design, protocol choice, scheduling rules
* [docs/PERFORMANCE.md](docs/PERFORMANCE.md) – measured results and test report

## Everyday commands

```bash
usamv ps                     # container status
usamv logs web               # follow logs (web | renderer)
usamv status                 # renders, jobs, devices
usamv user passwd <name>     # change a password (streams are not affected)
usamv enroll open 60         # let new mini PCs register for 60 minutes
usamv backup                 # backup to /opt/usamv/backups
usamv update                 # rebuild + restart after code changes
```
