# Windows player (14 mini PCs)

One installer for all PCs (≈39 MB, includes everything), Windows 10 or 11, 64-bit:

* **https://usamv.tune-worx.com/installer** – open this on the mini PC to download it (no login needed;
  the installer contains no secrets – a new PC still needs approval or an open registration window), or
  Administrare → *Descarcă instalatorul*
* on the server: `/opt/usamv/dist/USAMV-Player-Setup.exe` (what `/installer` serves; rebuilds are published automatically)
* GitHub (private): release **v1.0.0** of `yoshiooooooo/usamv`

## Player 1.1 (needed for screen sharing)

Version 1.1.0 adds live screen sharing: the player long-polls the server and switches to a
professor's shared screen within a fraction of a second, then back to the playlist. Player 1.0.x
keeps playing playlists but cannot show shares (the laptop app shows such TVs as "Indisponibil";
Administrare flags them). **Update each mini PC once:** open **usamv.tune-worx.com/installer** on it
and run the installer – the PC number and registration are kept, no approval needed.

## Installing a mini PC

1. On the server panel: **Administrare → Instalare mini PC-uri → „Deschide înregistrarea pentru 60 min"**
   (or on the server: `usamv enroll open 60`). While open, each newly installed PC is approved
   automatically – but only if its number is not already registered (no accidental duplicates).
2. On the mini PC open **usamv.tune-worx.com/installer** in the browser (or use a USB stick), run
   `USAMV-Player-Setup.exe`, accept the UAC prompt.
   *Unsigned installer:* SmartScreen may show "Windows protected your PC" → **More info → Run anyway**.
3. Select **PC 01 … PC 14** (the number written on that PC) → **Install**.
4. Done. The installer copies the player, writes the server address and PC number, adds
   autostart for every user, disables sleep/monitor-off on mains power, creates
   *USAMV Player* shortcuts, and starts the player full screen. Within seconds the PC
   registers, receives its own encrypted credential and shows its stream.
5. Use **Test** in the panel to see which TV is which, and rename them (e.g. "Sala 9").

If the registration window is closed, the TV shows *„USAMV · PC 05 – Așteaptă aprobarea…
Cod: 1234"* and the request appears in **Administrare** with the same code → **Aprobă**.
Installing a different PC with a number that is already in use always needs your approval
(approving replaces the old one).

Silent install (IT): `USAMV-Player-Setup.exe /S /PC=05`. Re-running the installer with the
same number updates the player and keeps its credential; with another number it re-registers.

## On the TV

* Only the video is visible: no borders, taskbar or controls; the cursor hides after 1 s.
* **Right-click → "Close stream"** closes the player completely. It is *not* restarted
  automatically; it comes back at the next Windows logon or when started from the shortcut.
* Crashes are different: if mpv or the player itself dies, it is restarted within seconds.
* Network or server down: the screen stays black/on the last frame with
  *„Se conectează la server…"*, retrying every 2–10 s; playback resumes on its own.
* Nothing listens on the network: every connection is an outgoing HTTPS request to
  `usamv.tune-worx.com:443` (registration, heartbeat every 10 s, video).

## Unattended recovery after power loss – settings you must make once per PC

The installer cannot change these; please set them on each mini PC:

1. **BIOS/UEFI: power on after power loss.** Enter setup (usually `Del`/`F2` at boot) and set
   *Restore on AC Power Loss* / *AC Recovery* / *After Power Failure* / *State After G3* to
   **Power On** (name depends on the manufacturer; often under *Power* or *Chipset*).
   Also disable *ErP/EuP* if it prevents waking.
2. **Windows automatic sign-in** of the user that should run the player (no password prompt):
   * Windows 10/11 Pro/Home with a local account: run `netplwiz`, untick
     *"Users must enter a user name and password to use this computer"*, enter the password.
     If the checkbox is missing: Settings → Accounts → Sign-in options → turn off
     *"For improved security, only allow Windows Hello sign-in…"*, then retry.
   * Alternative: Sysinternals **Autologon** (stores the password encrypted).
   * Use a local, standard (non-admin) account dedicated to the TV if possible.
3. Windows Update: Settings → Windows Update → Advanced → set **active hours** to the
   building's opening hours so restarts happen at night. After an update restart the PC signs in
   (step 2) and the player starts by itself.
4. Optional: Settings → System → Notifications → off; Focus assist → Alarms only (avoids pop-ups
   over the video; the player is "always on top", but some system dialogs can still appear).
5. TV: set the TV to turn on with power / HDMI-CEC and to the right HDMI input.

## Files on the PC

| Path | Content |
|---|---|
| `C:\Program Files\USAMV Player\` | `usamv-player.exe`, `mpv\mpv.exe`, licences, uninstaller |
| `C:\ProgramData\USAMV\install.json` | server address + PC number (written by installer) |
| `C:\ProgramData\USAMV\config.json` | device credential (DPAPI-encrypted, bound to this PC) |
| `C:\ProgramData\USAMV\logs\player.log`, `watchdog.log` | small rotating logs (max ~2 MB) |
| `HKLM\Software\Microsoft\Windows\CurrentVersion\Run` → *USAMV Player* | autostart |

## Uninstall

Settings → Apps → **USAMV Player (PC NN)** → Uninstall (or `"C:\Program Files\USAMV Player\Uninstall.exe" /S`).
Removes the program, autostart, shortcuts and `C:\ProgramData\USAMV`. To also free the PC
number on the server: Administrare → that PC → **Revocă**.

## Rebuilding the installer

```bash
/opt/usamv/installer/build.sh        # Go + NSIS in throwaway containers → dist/USAMV-Player-Setup.exe
```
mpv build used: `mpv-x86_64-20261105-git-3138fc8eea` from shinchiro/mpv-winbuild-cmake
(downloaded and checksum-verified by `installer/fetch-mpv.sh`, which `build.sh` runs automatically; sha256 in `installer/vendor/mpv.7z.sha256`). To change the server address, edit
`!define SERVER` in `installer/usamv-player.nsi`.
