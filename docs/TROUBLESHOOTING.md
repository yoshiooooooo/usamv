# Troubleshooting

Start with **Administrare** in the panel: per-PC state, buffer, decoder, dropped frames,
errors, render queue and the event log. On the server: `usamv status`, `usamv ps`, `usamv logs web`.

| Symptom | Check / fix |
|---|---|
| Panel unreachable | `usamv ps` (both *healthy*?), `curl https://usamv.tune-worx.com/healthz` (`"mediamtx": true` = screen-sharing server OK), `nginx -t`, `systemctl status nginx`, `tail /var/log/nginx/usamv.error.log`. Certificate: `certbot certificates`. |
| TV card "Deconectat" | Mini PC off / no network / player closed with "Close stream". On the PC: is `usamv-player.exe` running? Log `C:\ProgramData\USAMV\logs\player.log`. Can the PC open https://usamv.tune-worx.com in a browser? |
| TV card "Neinstalat" | Player never registered: open registration (`usamv enroll open 60`) or approve the request in Administrare. |
| TV shows "Așteaptă aprobarea… Cod NNNN" | Approve the request with that code in Administrare (the number was in use, or the window was closed). |
| TV shows nothing; Administrare error "mpv exited during start-up … 0xc0000139" | A DLL on the PC lacks a function mpv needs (fixed in player 1.0.2 for the usual cause, an outdated GPU-driver `vulkan-1.dll`, by bundling a current loader). The error now ends with `missing: dll!function` – update that driver/component or tell the maintainer. Re-run the installer to update the player. |
| Administrare error "mpv is still starting (antivirus scan…)" | First launch of a new mpv.exe held by Microsoft Defender; it continues by itself (up to 2 min). |
| TV shows "Se conectează la server…" for long | Server down or network blocked. The player retries forever; check firewall/proxy of the university network allows outgoing HTTPS 443 to usamv.tune-worx.com. |
| Playlist "se pregătește" for long | Administrare → Pregătire playlisturi: progress/errors. Long videos take ~1–1.5× their duration to prepare. `usamv logs renderer`. |
| "nu a putut fi pregătit" / media "Nu am putut citi fișierul" | The file is corrupt or an unsupported format. Re-export as MP4 (H.264) or JPG/PNG and upload again; **Reîncearcă erorile** retries. |
| TV black after a playlist change | Normal for a few seconds while switching. If it persists: Administrare → *Vezi live* for that PC shows exactly what the server sends. |
| Video stutters on one TV | Administrare → player column: `decodare no` means hardware decoding is not used (update the mini PC's GPU driver); high "cadre pierdute" → check the PC's load and network. |
| Wrong TV identification | Use **Test** → *Pornește testul*; rename in *Editează ecranele*. |
| Locked out after wrong passwords | Wait (≤ 1 h), or `usamv user passwd <name>` (also unlocks). |
| Laptop app: "Nu găsim lista de televizoare" | Laptop has no Internet / HTTPS 443 to usamv.tune-worx.com blocked. Log: `%APPDATA%\USAMV ScreenShare\logs\app.log`. |
| Laptop app shows a 4-digit code | Laptop not approved yet: Administrare → Laptopuri → Aprobă (same code), or `usamv laptops enroll open 120` before installing. |
| "Imaginea nu poate ajunge la server… (UDP/TCP 8189)" | The network blocks WebRTC media: allow **outgoing UDP and TCP 8189 to 167.233.131.205** (university firewall; cloud firewall of the host if any). `usamv logs mediamtx` shows whether the laptop connected. |
| A TV is "Indisponibil" in the laptop app | Its mini PC runs player 1.0.x: run usamv.tune-worx.com/installer on it (keeps the PC number). Or the TV is in test mode / used by another professor ("În test", "Ocupat"). |
| Share stops after ~10 s by itself | The server received no image for `share_timeout_s` (network drop, laptop asleep). History → session → Erori. Raise the timeout in Administrare → Ieșire video if the Wi-Fi is unstable. |
| Administrare: "panoul aplicației apare în imaginea trimisă" | That laptop's Windows does not honour capture exclusion (older than Windows 10 2004, or a capture driver). Update Windows. |
| Live preview "nu e disponibilă" | Your browser's network blocks UDP/TCP 8189 as above; the share itself is unaffected. |
| A clip plays without sound | Since 2026-12-07 new clips are uploaded **without sound** by default. Media → the clip → **Sunet: oprit** → *Sunet: pornit* (playlists using it are prepared again, ~1–1.5× the clip length). The default for new uploads is in Administrare → Ieșire video → *Clipuri video încărcate*. |
| Disk full | Administrare shows free space. Delete unused media; renders of deleted playlists are removed automatically after 20 min. |

## Useful commands

```bash
usamv logs web | grep -i error
docker stats usamv-web-1 usamv-renderer-1
usamv devices
usamv enroll status
docker compose -f /opt/usamv/docker-compose.yml restart web   # players reconnect by themselves
```

Logs are bounded: containers 3×10 MB, nginx logs skip the per-segment HLS requests,
event log keeps the last 2000 entries, player logs ≤ 2 MB per PC. Temporary files of
renders are deleted after every job and at startup.
