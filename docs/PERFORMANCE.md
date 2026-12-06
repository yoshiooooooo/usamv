# Performance results and test report

Server: 4 vCPU AMD EPYC (VM), 7.6 GB RAM, no GPU encoder. Tests run 2026-12-05/06 against the
production deployment at https://usamv.tune-worx.com (through the public domain, TLS, nginx).

## 1. Can the server encode 14 live streams? (measured – no)

| Test | Result |
|---|---|
| One x264 1080p30 encoder, all 4 cores | ultrafast 190 fps · superfast 133 · veryfast 77 · faster 50 · medium 45 |
| **14 concurrent real-time encoders, 1080p30, ultrafast, 1.5 Mbps** | **0.49× real time** (12 s of video took 24.7 s) → impossible; 1080p60 would be ~0.25× |

→ Architecture: pre-render each playlist once; stream with zero encoding (ARCHITECTURE.md).

## 2. Rendering (one-time cost per playlist change)

| Playlist | Loop | Render time (renderer capped at 2 CPUs) |
|---|---|---|
| Default screen (1 image) | 10.7 s | 2–5 s |
| 7 items, every combination (image→image, image→video, video→video incl. 1 s clip, 60 fps, rotated phone video, video→image, last→first) | 27.7 s | 33.6 s first time, **16.7 s** re-render (cached pieces) |
| Playlists containing a 60 s high-motion 1080p clip | 57–79 s | 86–107 s (worst case ≈1.5× duration) |
| Still-image playlists | any | a few seconds |
| Identification screen per PC (test mode) | 10.7 s | ~3 s |

Renderer while working: peak 205 % CPU (= its 2-core cap), peak 621 MB RAM.
Host CPU during 14 back-to-back renders: average 52 %, peak 74 % → other websites always had headroom.

## 3. Streaming – 14 devices, 14 different playlists, simultaneously (maximum load)

14 simulated players (ffmpeg HLS demuxer = the one mpv uses) pulled their own endpoint with
their own token for 96 s, all with different playlists, including crossfades and loop wraps:

| Metric | Result |
|---|---|
| Frames per client | 2880 / 2880 (96.0 s) on all 14 |
| Gaps / non-monotonic timestamps (video, audio) | **0 / 0** on all 14 |
| Decode errors (2 clients fully decoded) | **0** |
| Web container CPU | **2.7 % of one core** average, 5 % peak |
| Web container RAM | 145 MB |
| Whole-server CPU | 3 % |
| Live encoders | **0** |
| Outgoing video | 16.6 Mbps for 14 streams (cap 1.5 Mbps video + 128 kbps audio each; still images use far less) |
| Test-mode identification streams | 71 kbps each |

Continuity across loop wraps and playlist switches (100 s single client): 3136 video frames all
exactly 1/30 s apart, 4900 audio frames all exactly 1024 samples apart.

Crossfades cost nothing at streaming time (they are in the pre-rendered video), so
"14 simultaneous crossfades" has the same load as above.

## 4. Test matrix

### Completed on this server

| Area | Test | Result |
|---|---|---|
| Domain/HTTPS | DNS → server, Let's Encrypt cert valid, HTTP→HTTPS, HTTP/2, renewal timer | ✅ |
| Isolation | robofest & audioeventssolutions return the same codes before/after every change; all pre-existing nginx files byte-identical (md5) | ✅ |
| Auth | wrong password, empty fields, lockout logic, CSRF header required, device token cannot use panel API, panel session/no token/other device's token cannot fetch another stream (401) | ✅ |
| Password change | changed during playback: stream unaffected | ✅ |
| Uploads | images, videos, 150 MB video via 8 MB chunks; HEIC/EXIF/rotation/portrait handling | ✅ |
| Crossfades | all media combinations + last→first, visually verified frame by frame; short (1 s) clip | ✅ |
| Seamless loop | audio & video timestamps strictly continuous across wraps | ✅ |
| Play now | 14 devices, 14 playlists; switch at segment boundary; previous content kept until new render ready | ✅ |
| Scheduling | 29 unit tests: DST spring/fall, date range, weekdays, overlaps, priority & fallback | ✅ |
| Scheduled playback live | schedule started/ended on the real stream at the minute boundaries | ✅ (see 5) |
| Test mode | start → every PC streams its name; rename during test → new name live in ~5 s; stop → previous playlists resume; playlists/assignments unchanged | ✅ |
| 14-device load | section 3 | ✅ |
| Server restarts | web restart: players did not even notice (buffer); web+renderer processes SIGKILLed → Docker restarted both in ~1 s, stream position identical | ✅ |
| Player recovery (real supervisor + mpv, Linux build) | enrollment with approval; mpv killed; supervisor killed (watchdog); server restart; 40 s network outage; "Close stream" not restarted | ✅ all 7 |
| Windows build (installer + player under Wine) | silent install as PC 13: files, ProgramData config, Run key, shortcuts, uninstall entry; enrolled; **playing on the server dashboard**; right-click menu → Close stream → exits, watchdog stops; relaunch; mpv.exe killed → restarted; supervisor killed → job object kills mpv, watchdog restarts; uninstall removes everything | ✅ |
| Backup/restore | restore into separate instance, integrity ok | ✅ |
| Control panel | headless Chromium, laptop + phone layouts, every screen, no JS errors | ✅ |

### Requires the physical mini PCs (not possible here)

| Test | Why not here | How to check |
|---|---|---|
| Hardware decoding (D3D11VA) and CPU/RAM on the mini PCs | no real Windows/GPU (Wine has no GPU: decoding showed `no`) | Administrare → player column shows `decodare d3d11va`; Task Manager: expect ~3–8 % CPU, ~150–250 MB RAM |
| Right-click menu *appearance* on Windows | Wine does not composite mpv's OSD; the same overlay was verified visually with Linux mpv on a GPU path, and the Windows input → command path was verified under Wine | right-click on the TV |
| Real Windows autostart at logon, auto sign-in, BIOS power-on after power loss | needs hardware | pull the plug for 10 s; the TV must come back playing without touching anything |
| Windows Update restart behaviour, SmartScreen prompt | needs real Windows | — |
| 60 fps playback smoothness on the TVs | needs the TVs | set 60 FPS in Administrare and watch a video playlist |
| University network specifics (proxy, firewall for outgoing 443) | — | open https://usamv.tune-worx.com in a browser on a mini PC |

## 6. Screen sharing (2026-12-06)

Measured on this server with an isolated copy of the stack (`tests/stack/`), 14 simulated mini PCs
(real player 1.1 + mpv), WebRTC test publishers (aiortc) and the real Windows app code running on
Linux (Electron 45). Script: `tests/share_test.py` (37 checks) + `tests/ui/ui_share_admin.py`.

| Measurement | Result |
|---|---|
| Glass-to-glass delay, real app (Chromium capture + software OpenH264) → server → TV | **median 322 ms** (307–347, n=25) |
| Same with the aiortc publisher | median 292 ms (278–307, n=20) |
| Start → TVs showing the share | 3.5–6 s (WebRTC set-up + first key frame) |
| Stop (X / admin) → TVs back on playlists | < 1 s |
| Laptop frozen / killed → TVs released | 10.6–11.1 s (timeout 10 s) |
| 1 laptop → 14 TVs, 1080p, max bitrate (1.16 Mbps in, 21.5 Mbps out) | web **4.5 %** of 1 core, 48 MB; MediaMTX **3.5 %**, 40 MB |
| 3 laptops → 5 + 5 + 4 TVs | web 7.2 %, MediaMTX 6.4 % |
| Streams from the laptop for 14 TVs | **1** (MediaMTX: 1 publisher, 1 internal reader) |
| Server-side transcoding | none (`-c copy`; previews via WHEP) |
| Laptop app idle (Linux build) | ~0.2 % CPU, ~150 MB private memory |
| Laptop app sharing 1080p30, software encoder (no GPU here) | ~50 % of one server core; on Windows the GPU encoder is used when available (Administrare shows "hardware"/"software") |

At the default 2 Mbps the outgoing traffic is ~2 Mbps per TV (28 Mbps for 14 TVs); CPU scales
with bytes and stays far below one core.

### Scenarios completed (test stack)

| Scenario | Result |
|---|---|
| One TV / multiple TVs / all 14 TVs | ✅ |
| 3 professors simultaneously, each TV on its own session | ✅ |
| Selecting an occupied or offline TV: refused by the server (409) and shown as Ocupat / Nu răspunde in the app | ✅ |
| Rename a TV in the panel → laptops show the new name | ✅ (< 0.1 s, no restart) |
| Start / stop from the app (X), playlists restored | ✅ |
| Network interruption (laptop frozen) → TVs released after timeout, no frozen frame; app told, no silent restart | ✅ |
| Unexpected laptop shutdown (process killed) | ✅ |
| Server restart during 2 shares → sessions finalised "Întreruptă", apps told, TVs back to playlists | ✅ |
| App crash / reload while sharing → leftover session closed, professor informed | ✅ |
| TV goes off during a share and comes back → rejoins; both events in the history | ✅ |
| Test mode during a share → identification screen; afterwards back to the share | ✅ |
| Administrator stop → TVs back at once, app informed, recorded with the admin's name | ✅ |
| Admin live previews (2 at once), enlarge, released when leaving the page; no JS errors | ✅ |
| History: start/end within 0.3–0.4 s of reality; per-TV connect/disconnect; historic names; CSV export | ✅ |
| History kept after restarts | ✅ |
| Access: admin API without login / with laptop token, invalid laptop token, TV stream without device token, MediaMTX hook with wrong secret → refused | ✅ |
| Windows installer under Wine: silent install, files, Run key (all users), uninstall entry, launcher → app starts, uninstall removes all | ✅ (shortcut names had to be ASCII for Wine) |
| Capture-exclusion self-check: detects the panel in the captured image (Linux has no exclusion → reported "visible", as expected) | ✅ |

### Requires real Windows laptops / mini PCs

| Test | How to check |
|---|---|
| Panel excluded from the capture on Windows 10 2004+/11 (WDA_EXCLUDEFROMCAPTURE with WGC/DXGI) | share, look at the TV: no panel; Administrare shows no exclusion warning |
| Hardware H.264 encoder use, laptop CPU/GPU/RAM | Administrare → card shows "MediaFoundationVideoEncodeAccelerator (hardware)"; Task Manager |
| Desktop audio (loopback) on Windows | play a video with sound while sharing |
| Autostart after restart / power loss / Windows Update | restart the laptop: panel appears folded, not sharing |
| Text readability on the real TVs, 60 fps | share a slide with 12 pt text; set 60 FPS in Administrare |
| University network: outgoing UDP/TCP 8189 | if the app reports the network error, see TROUBLESHOOTING |
| Player 1.1 on the real mini PCs (PC 14 currently runs 1.0.3) | re-run /installer on each PC |

## 5. Live schedule test

See `tests/schedule_live_test.sh`: pc06 (own play-now playlist) gets a one-minute schedule of
another playlist; result recorded below.

Result 2026-12-06 (schedule 02:30–02:31 Europe/Bucharest on pc06):

| Time (UTC) | pc06 stream comes from |
|---|---|
| 00:28:55 (before) | its own play-now playlist `p95926…` |
| 00:30:05 (during) | the scheduled playlist `p851931…` ✅ |
| 00:31:08 (after)  | back to its own playlist `p95926…` ✅ |
