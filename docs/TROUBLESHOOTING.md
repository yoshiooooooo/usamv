# Troubleshooting

Start with **Administrare** in the panel: per-PC state, buffer, decoder, dropped frames,
errors, render queue and the event log. On the server: `usamv status`, `usamv ps`, `usamv logs web`.

| Symptom | Check / fix |
|---|---|
| Panel unreachable | `usamv ps` (both *healthy*?), `curl -I https://usamv.tune-worx.com/healthz`, `nginx -t`, `systemctl status nginx`, `tail /var/log/nginx/usamv.error.log`. Certificate: `certbot certificates`. |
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
