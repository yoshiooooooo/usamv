# Architecture

## Constraint that shaped everything

The server is a 4-vCPU VM without a GPU encoder. Measured: 14 simultaneous real-time
1080p30 x264 encoders (fastest preset) run at **0.49× real time** – live per-device encoding
is impossible here (60 fps would be ~0.25×). Hence: **render once, stream with zero encoding**.

## Protocol choice

| Option | Verdict |
|---|---|
| **HLS, fMP4, H.264 + AAC over HTTPS 443** | **Chosen.** Outgoing HTTPS only, works through any proxy/firewall, cacheable files, robust reconnects, latency irrelevant for signage, native in mpv/ffmpeg and in browsers (hls.js) for previews. |
| WebRTC / WHEP | Needs UDP media paths (or TURN) and a live encoder or packetiser per viewer; complex NAT/firewall behaviour; its low latency brings nothing here. |
| Progressive HTTP / MPEG-TS over HTTP | Needs a long-running muxer process per stream; one dropped connection = restart; no clean switching. |
| RTSP/RTMP/SRT | Extra ports, extra server software, not HTTPS. |

## Rendering (renderer container)

* Each playlist → *spec* (items, durations, fps, bitrate, crossfade) → content hash.
  Identical playlists share one render; unchanged pieces are reused from a cache.
* Pieces: every item "body" and every crossfade (A tail × B head, `xfade=fade` +
  equal-power audio fades) is rendered as a near-lossless intermediate; one final x264 pass
  (`-crf 20 -maxrate <bitrate>`, fixed 2.133 s GOP, `repeat-headers`) produces fMP4 HLS segments.
* Seamless loop: the sequence ends with the crossfade *last → first*; the loop length is
  frame-exact and rounded to the segment grid by extending the longest still (or ≤1 s freeze/skip
  for all-video playlists); the AAC priming surplus is trimmed so audio timestamps are exactly continuous.
* Short media: crossfade length per pair = min(1.5 s, half of each neighbour), so even 1 s clips work.
* Media prep: EXIF rotation, HEIC, transparency, portrait images on a blurred background,
  phone-rotated videos, HDR tone-mapping, any fps → 30/60.
* Thumbnails per segment feed the dashboard's "what is on screen now".

## Streaming (web container)

* Global segment grid: segment *n* = [2026-01-01 + n·64/30 s, +64/30 s). 64/30 s is an exact
  integer in all timescales (64 frames @30, 128 @60, 100 AAC frames, 32768 ticks @15360 Hz).
* `/hls/pcNN/live.m3u8` lists the last 6 elapsed segments. For each *n* a pure function
  (`timeline.State.resolve`) decides what the PC shows: test mode › most recently started of
  {play-now, active schedule occurrence} › default screen. Its segment is served with the
  `tfdt` timestamps shifted to position *n* (`fmp4.retime`) – a few bytes changed, no encoding.
* Because positions derive from the clock, a server restart changes nothing, all PCs that start
  a playlist together are frame-synchronous, and identical segments are cached once for all of them.
* Changes take effect at the next unpublished segment (~2 s) + player buffer (~6 s).

## Scheduling rules (Europe/Bucharest, DST-safe)

* *Pornește acum*: plays until stopped/replaced; a newer play-now replaces an older one once its
  render is ready (the old content continues meanwhile – never a black gap).
* *Programează*: dates (end optional, inclusive), weekdays, start–end hours (end exclusive).
* Overlaps: when both apply, **the one that started most recently is on screen**; when it ends
  the screen returns to what was there before (other schedule, play-now or default screen).
  Saving an overlapping schedule shows a warning listing the conflicts first.
* "Oprește" on TVs ends what is active now on them (as in the design).
* Test mode outranks everything and changes nothing; stopping it resumes all of the above.

## Player

`usamv-player.exe` (Go, ~6 MB, no runtime) = watchdog + supervisor; `mpv.exe` decodes/renders
(`--hwdec=auto-safe` → D3D11VA). Supervisor: enrollment, DPAPI-protected token, heartbeat,
stall detection (25 s) → reload with backoff (2–10 s) → mpv restart if reloads do not help,
per-request I/O timeout 15 s, right-click OSD menu, `SetThreadExecutionState` against sleep,
job object so mpv never outlives it, exit code 10 for "Close stream" so the watchdog stops.

## Live screen sharing (laptops)

See [SCREENSHARE.md](SCREENSHARE.md). Laptop app (Electron: WGC/DXGI capture, hardware H.264,
Opus loopback audio, WebRTC congestion control) → WHIP, authorised and proxied by `usamv-web` →
MediaMTX (packet forwarding, no decoding) → one internal RTSP read + `ffmpeg -c copy` to MPEG-TS
per share → in-process fan-out to the selected TVs (`/share/<session>/<pc>.ts`, device token;
new or lagging viewers start at the next key frame – MediaMTX requests one every 2 s). Player 1.1
learns its current source from `/api/device/play` (long poll). Resolution order per TV:
test mode › live share › schedule. Admin previews: WHEP from MediaMTX (same stream).
Liveness: no media for `share_timeout_s` (10 s) or no app heartbeat for 30 s → session ended,
TVs released. Sessions/TV intervals/events are stored in `share_sessions`, `share_session_devices`,
`share_events` (metadata only), finalised at start-up if the server stopped mid-share.

## Security summary

Panel: scrypt hashes, secure cookies, CSRF header + same-origin check, CSP, login rate
limiting, roles. Devices: per-device random 256-bit tokens (stored hashed), enrollment by
approval or time-limited window, no shared secret in the installer, revocation in Administrare.
Containers: non-root, read-only rootfs, no capabilities, renderer without network, ports on
localhost only behind nginx/TLS (except the WebRTC media port 8189 of MediaMTX, whose HTTP/RTSP
interfaces stay internal; every publish/read is authorised by the web container).
Laptops: per-laptop/per-user tokens (DPAPI-encrypted on Windows), enrollment by approval or
time-limited window, server-side TV conflict checks, no recording.
