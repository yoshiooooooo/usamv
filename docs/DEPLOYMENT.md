# Deployment

## Server facts (inspected 2026-12-05)

* Ubuntu 26.04, 4 vCPU AMD EPYC (VM), 7.6 GB RAM, no swap, 150 GB disk, **no GPU video encoder**
  (virtio GPU only). Public IP 167.233.131.205.
* Other services on the host (left untouched): host **nginx** serving `robofest.tune-worx.com`
  (uvicorn on 127.0.0.1:8101/8102) and `audioeventssolutions.ro`.
* `usamv.tune-worx.com` is **DNS-only** (Cloudflare proxy switched off on 2026-12-05) → A record
  points straight at the server. No AAAA record.

## What was added to the server

| Change | Why |
|---|---|
| Docker Engine + compose v2 (Ubuntu packages `docker.io`, `docker-compose-v2`), `/etc/docker/daemon.json` (log rotation 10 MB×3, live-restore) | run the stack isolated |
| `/etc/nginx/sites-available/usamv` + symlink in `sites-enabled` | the only nginx change; no existing file edited |
| `certbot` (package) + Let's Encrypt cert `/etc/letsencrypt/live/usamv.tune-worx.com/` | HTTPS; renewed by `certbot.timer`, hook `/etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh` reloads nginx gracefully |
| `/var/www/usamv-acme` | ACME webroot for renewals |
| `/opt/usamv` | the whole project |
| `/usr/local/bin/usamv` → `/opt/usamv/scripts/usamv` | management command |

| `/opt/usamv/mediamtx/mediamtx.yml`, container `usamv-mediamtx-1` (2026-12-06) | screen sharing: WebRTC ingest/previews |
| nginx site: `location = /screenshare` (laptop app download) and `location ^~ /internal/ { return 404; }` (2026-12-06) | same file as above, no other nginx file touched |

No firewall rule was changed (ufw is inactive). Containers publish only `127.0.0.1:8130` and,
for screen sharing, the WebRTC media port **8189 UDP + TCP** on all interfaces
(`USAMV_WEBRTC_PORT`, MediaMTX). If the hosting provider has a cloud firewall, allow inbound
UDP+TCP 8189 there; laptops need outgoing UDP or TCP 8189.
The renderer container has **no network at all** (`network_mode: none`).

## Containers

| Service | Role | Limits (`.env`) | Restart / health |
|---|---|---|---|
| `web` | panel, API, live HLS, scheduler, monitoring, screen-sharing sessions + remux to TVs | 1 CPU, 512 MB (uses ~145 MB, ~3 % CPU with 14 streams; +~5 % per active share) | `unless-stopped`, HTTP health check |
| `mediamtx` | WebRTC WHIP ingest from laptops, WHEP admin previews (bluenviron/mediamtx 1.21.4) | 1 CPU, 256 MB (uses ~40 MB, ~3 % CPU) | `unless-stopped`; watched by `web` (event log + Administrare) |
| `renderer` | media prep + playlist rendering (ffmpeg, `nice 10`) | 2 CPUs, 2 GB (peak measured 621 MB) | `unless-stopped`, heartbeat health check |

Both run as an unprivileged user, read-only root filesystem, all capabilities dropped.
The renderer is capped at 2 of the 4 CPUs so the other websites keep headroom even while
a long playlist is being prepared (host CPU never exceeded 74 % during 14 simultaneous renders).

## Fresh install on a new server

```bash
apt-get install -y docker.io docker-compose-v2 certbot nginx
cp -r usamv /opt/usamv && cd /opt/usamv
chown -R 10001:10001 data
ln -sf /opt/usamv/scripts/usamv /usr/local/bin/usamv
docker compose build && docker compose up -d
# nginx + certificate
mkdir -p /var/www/usamv-acme
# 1) temporary port-80 site (see the first server{} block of nginx/usamv.conf), reload nginx
certbot certonly --webroot -w /var/www/usamv-acme -d usamv.tune-worx.com --agree-tos --register-unsafely-without-email
cp nginx/usamv.conf /etc/nginx/sites-available/usamv && ln -sf ../sites-available/usamv /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
usamv setup            # first administrator account
```

## Updating the application

```bash
cd /opt/usamv && usamv update      # = docker compose build && up -d
```
Players keep their URL; they reconnect by themselves within seconds (their ~6 s buffer
usually hides a web restart completely). Renders and media survive (they live in `data/`).

## Output settings

Administrare → *Ieșire video*: bitrate (1000/1500/2000/2500/3000 kbps, default 1500),
30/60 fps (default 30), crossfade length (default 1.5 s), x264 preset (default `medium`),
default screen image. Changing one re-renders all playlists in the background; screens
keep showing the old version until the new one is ready.

## If you ever re-enable the Cloudflare proxy

Streaming 24/7 video through Cloudflare's free/pro proxy conflicts with Cloudflare's
terms for video and adds a 100 MB upload limit (uploads are chunked at 8 MB, so that part works).
If it is re-enabled: switch SSL mode to *Full (strict)* (the Let's Encrypt cert stays valid),
add `include /etc/nginx/snippets/cloudflare-only.conf;` to the 443 server block, and set
`proxy_set_header X-Client-IP $http_cf_connecting_ip;` so login rate limiting sees real IPs.
