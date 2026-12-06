# Partajează ecranul – live screen sharing from professors' laptops

Professors share their **whole desktop** (presentations, videos, anything on screen, plus
the laptop's sound) to one, several or all 14 TVs from a small panel on the right edge of the
screen. The interface is the Claude Design file **"Partajează ecranul"**
(`/root/USAMV-Partajeaza-ecranul.zip`, kept in `screenshare/design/`), built with the same
NXS design system as the control panel.

```
 laptop app ──WHIP (HTTPS 443, via usamv-web)──▶ MediaMTX ──RTSP (internal)──▶ 1 remux per share (copy, no encoding)
     │                                             │                                   │
     └──── media: WebRTC, UDP 8189 (TCP 8189 fallback) ┘                     MPEG-TS over HTTPS ──▶ selected mini PCs
                                                    └──WHEP──▶ admin preview (same stream, no encoding)
```

* **One stream leaves the laptop**, whatever the number of TVs. The server copies the
  laptop's own H.264/Opus packets to every selected TV – nothing is transcoded.
* Priority on a TV: **Test mode › live share › playlists/schedules**. Playlists, schedules and
  assignments are never modified; when a share ends the TV continues with whatever its
  schedule says at that moment (crossfades inside playlists are unchanged).
* Nothing is recorded: only session metadata (who, when, which TVs, how it ended) is stored.

## For professors (what they see)

1. Click **Partajează** on the right edge of the screen (the panel opens).
2. Tap one or more TVs (or *Selectează toate*), then **Începe partajarea**.
3. The panel folds into **Se transmite · pe N televizoare** with a red **X**.
   One click on the X stops everything; the TVs go back to their programme.

TVs that are off ("Nu răspunde"), used by another professor ("Ocupat"), in test mode ("În test")
or whose mini PC still needs the player update ("Indisponibil") cannot be chosen; a click on one
explains why. The panel itself never appears on the TVs (excluded from capture) and the app
starts with Windows, folded, **without ever starting to share by itself**.

## Installing on laptops (IT)

* Download **https://usamv.tune-worx.com/screenshare** (`USAMV-ScreenShare-Setup.exe`, ~105 MB)
  or use *Administrare → Laptopuri → Descarcă instalatorul*. Also in the GitHub release.
* Run it (administrator rights; Windows 10/11 64-bit). Silent: `USAMV-ScreenShare-Setup.exe /S`.
  Nothing to choose: the server address is built in. It installs to
  `C:\Program Files\USAMV ScreenShare`, adds **start with Windows for every user**
  (`HKLM\…\Run`), a desktop and a Start-menu shortcut ("USAMV Partajeaza ecranul"), an
  uninstaller (Settings → Apps), and starts the app.
* The installer is not code-signed: SmartScreen shows "Windows protected your PC" → *More info*
  → *Run anyway* (or sign it with the university's certificate).
* **Approval, once per laptop and Windows account** (no shared secret in the installer):
  * either open *Administrare → Laptopuri → Deschide înregistrarea pentru 2 ore* before
    installing a batch of laptops – they are approved automatically,
  * or the app shows a **4-digit code**; approve the request with that code in Administrare.
  The laptop then gets its own token, stored encrypted with Windows DPAPI for that user.
  Revoking a laptop in Administrare stops any share it runs and asks for approval again.
* Uninstall: Settings → Apps → *USAMV Partajează ecranul*.

Files on the laptop: `%APPDATA%\USAMV ScreenShare\` (token, logs `logs\app.log`, `logs\launcher.log`).

## Administrare (control panel)

* **Partajare ecran live** – one card per active share: live preview (click to enlarge,
  sound off by default), laptop, session ID, start time, duration, receiving TVs and how many
  are connected, resolution, frame rate, bitrate (measured on the server), connection health
  (RTT, UDP/TCP), encoder (hardware/software) and **Oprește partajarea**. Previews load only
  while visible on screen and are released when you leave the page; they reuse the incoming
  stream (no extra encoding, nothing more from the laptop).
* **Istoric partajări** – every session, grouped by day with a daily summary (sessions, total
  time, laptops, most used TVs, problems); filters by date / range / laptop / TV / status, search,
  sorting by start, end or duration, pagination, details per session (each TV's connect /
  disconnect times, errors, timeline, administrator actions) and **Exportă CSV** (UTF-8, `;`,
  local time + UTC columns). Historic TV names are kept as they were at the time.
* **Laptopuri** – registration window, pending requests (approve/reject), laptops (rename, revoke).
* **Ieșire video** – sharing settings, hidden from professors:

| Setting | Default | Options |
|---|---|---|
| Bitrate maxim | 2 000 kbps | 1 000 / 1 500 / 2 000 / 2 500 / 3 000 / 4 000 |
| Cadre pe secundă | 30 | 30 / 60 (60 only for powerful laptops) |
| Sunetul laptopului | da | da / nu (the microphone is never captured) |
| Eliberează televizoarele după | 10 s fără imagine | 5 / 10 / 15 / 30 / 60 s |
| Istoric – păstrează | 1 an | 30 zile … 5 ani (older sessions are deleted automatically) |

The dashboard (*Ecrane*) marks a TV that shows a live share ("Partajare ecran live · Laptop 03").
Administrator actions (stop, enlarged preview, CSV export, approvals) are written to the
session timeline and the event log.

## Mini PCs: player 1.1 required

The player must be **1.1.0 or newer** to switch to a live share (1.0.x can only play its fixed
playlist stream). Update each mini PC once: download **https://usamv.tune-worx.com/installer** on
it and run it – it keeps the PC number and its registration (no approval needed). Administrare
shows the player version per PC and flags PCs that still need it; the laptop app shows them as
"Indisponibil". Player 1.1 long-polls `/api/device/play` and switches within a fraction of a
second; a share is played with minimal buffering and catches up by itself after network hiccups.

## Network

| From | To | Port | Why |
|---|---|---|---|
| laptops, admin browsers | usamv.tune-worx.com | **TCP 443** | API, WHIP/WHEP signalling (via nginx) |
| laptops, admin browsers | 167.233.131.205 | **UDP 8189** (preferred), **TCP 8189** (fallback) | WebRTC media (DTLS-SRTP encrypted) |
| mini PCs | usamv.tune-worx.com | TCP 443 | as before (the share arrives over HTTPS) |

Everything is outgoing from laptops and mini PCs: no listening ports, port forwarding, inbound
firewall rules or static IPs on them. If the university firewall blocks outgoing traffic to port
8189 (UDP and TCP), the app says the image cannot reach the server; ask the network team to allow
**outgoing UDP and TCP 8189 to 167.233.131.205**. No TURN server is needed (the server has a
public address and accepts ICE over UDP or TCP). Port 8189 is published by the `mediamtx`
container (`USAMV_WEBRTC_PORT` in `.env`); there is no host firewall on this server – if the
hosting provider has a cloud firewall, allow inbound UDP+TCP 8189 there.

## Reliability

| Event | What happens |
|---|---|
| Professor presses X | capture and sending stop immediately; TVs back in < 1 s; history: *Încheiată* |
| Administrator stops | TVs back at once; the app shows "Administratorul a oprit partajarea"; *Oprită de administrator* |
| Laptop loses network / sleeps / crashes / is switched off | no image for 10 s (setting) → TVs released, playlist back; *Deconectată* with reason. The app never restarts a share silently – it tells the professor. |
| Short network hiccup (< 12 s) | same session continues (WebRTC recovers), TVs catch up |
| A TV goes off during a share | recorded as disconnected; when it comes back it rejoins the running share |
| Server / container restart | open sessions are finalised as *Întreruptă (server repornit)*; apps are told; TVs return to playlists |
| App crash | the launcher restarts it (folded, not sharing) and the leftover session is closed |
| Test mode started | TVs show their identification screen; after the test they return to the running share |

## Security

* WHIP publishing and WHEP previews are only reachable through the web container: laptops need
  their approved token, previews need the admin login **and** the Administrare password.
  MediaMTX authorises every publish/read through the web container (internal secret, regenerated
  at every start); its HTTP/RTSP ports are not published.
* The server, not the app, decides which TVs a laptop may use (busy/offline/test checks are
  atomic on the server; requests for busy TVs get HTTP 409).
* Media is encrypted (DTLS-SRTP) laptop → server; HTTPS server → TVs.
* No video, audio or screenshot is stored. Professors see the note
  "Administratorii USAMV pot vedea ecranul cât timp îl partajezi" before sharing.

## Choice of technologies (and why)

* **Windows app: Electron 45 (Chromium)** – the only option that gives, without a picker:
  Windows Graphics Capture/DXGI screen capture, the GPU's hardware H.264 encoder through Media
  Foundation (OpenH264 software fallback), system-sound loopback capture, mature WebRTC with
  congestion control (adaptive bitrate, keeps resolution for readable text), window exclusion
  from capture (`SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`, Windows 10 2004+), and the
  design rendered exactly (same HTML/CSS/NXS components). Cost: ~105 MB installer; idle it uses
  ~0 % CPU and ~150 MB RAM. A Go launcher restarts it after crashes.
  WebView2 was rejected (no system audio, picker per share); a native libwebrtc/Pion + ffmpeg
  build would lose adaptive bitrate and the exact design.
* **Capture:** Chromium uses Windows Graphics Capture (enabled via `AllowWgcScreenCapturer`)
  with DXGI Desktop Duplication as fallback; both honour the capture exclusion. On Windows 10 WGC
  draws a thin yellow border around the screen for the professor (not visible on the TVs).
  The app checks the first captured frame and reports in Administrare if its own panel is
  visible ("excluderea de la captură nu funcționează pe acest laptop").
* **Server: MediaMTX 1.21.4** – single small container (~40 MB RAM), WHIP in / WHEP out,
  forwards packets without decoding. **TVs** get the stream as MPEG-TS over the existing HTTPS
  endpoint (one ffmpeg `-c copy` remux per share, fanned out to all selected TVs), which mpv
  plays with ~0.3 s delay. HLS would add 4–8 s; WebRTC is not available in mpv.

## Building

```bash
screenshare/build.sh        # -> dist/USAMV-ScreenShare-Setup.exe (Electron + launcher + NSIS, in containers)
installer/build.sh          # -> dist/USAMV-Player-Setup.exe (player 1.1)
```
Sources: `screenshare/app/` (main.js, preload.js, ui/ – the design's CSS/NXS files unchanged,
`app.js` = Share.dc.html ported, `sharer.js` = capture + WebRTC/WHIP), `screenshare/launcher/`
(Go), `screenshare/installer/usamv-screenshare.nsi`; server: `server/usamv/share.py`,
`mediamtx/mediamtx.yml`.

## Commands

```bash
usamv laptops                          # registered laptops and pending requests
usamv laptops enroll open 120          # approve laptops installed in the next 2 hours automatically
usamv laptops enroll close
usamv laptops revoke lp003             # the laptop must be approved again
usamv laptops remove lp003             # delete a laptop and its sharing history (e.g. a test laptop)
usamv share                            # last 20 sessions
usamv devices revoke pc05              # un-register a mini PC
usamv logs mediamtx                    # WebRTC ingest log
```
