# Accounts and passwords

* Passwords are stored only as **scrypt hashes** in the database – never in code or files.
* Sessions: random token in an `HttpOnly; Secure; SameSite=Strict` cookie, 7-day sliding expiry.
  "Ieși din cont" ends the session.
* Brute force protection: after 5 wrong attempts per IP *or* per user name, login is locked
  30 s, doubling up to 1 h; global slow-down under attack. Failed logins appear in the log.
* All management API endpoints require a session (and a CSRF header); the Administrare
  section requires the `admin` role. Mini PCs use their own per-device tokens, which cannot
  access the panel – and panel passwords cannot access device streams.
* **Changing a password never interrupts streams or players.**

## Administrare has its own password

The **Administrare** tab (monitoring, mini PC registration, output settings, device credentials)
needs a second password on top of the login. It is set only on the server:

```bash
usamv admin-password             # interactive: asks twice, never shown or stored in clear
usamv admin-password --generate  # alternative: prints a strong random one once
usamv admin-password --disable   # removes it (Administrare stays locked until a new one is set)
```

* Unlocked per browser session for 30 minutes after the last Administrare action, then asks again;
  **Blochează** locks it immediately; logging out locks it too.
* Wrong attempts are rate-limited like the login and appear in the log.
* Setting a new admin password locks every open Administrare session.
* Ecrane, Media, Playlisturi, Programări and Test only need the normal login.

## Commands (run on the server)

| Task | Command |
|---|---|
| First account (interactive) | `usamv setup` |
| Change a password (prompts twice) | `usamv user passwd <name>` |
| Change, generating a strong one | `usamv user passwd <name> --generate` (printed once) |
| Change from a script / Claude Code | `printf '%s\n' 'NewPassword' \| usamv user passwd <name> --password-stdin` |
| Keep the user logged in elsewhere | add `--keep-sessions` (default: all their sessions are closed) |
| Add a professor account | `usamv user add ana.popescu --role profesor` |
| Add another administrator | `usamv user add it.admin --role admin` |
| List / remove | `usamv user list`, `usamv user remove <name>` |
| Log everybody out | `usamv sessions revoke` |

Minimum length 10 characters. `profesor` accounts see everything except Administrare.

### Asking Claude Code to change it

> "Change the USAMV password for user *admin*." – Claude Code runs
> `usamv user passwd admin --generate` and shows you the new password once, or uses
> `--password-stdin` with a password you provide. Nothing is rebuilt or restarted.
