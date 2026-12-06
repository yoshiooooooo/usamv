"""USAMV management commands (run through scripts/usamv on the host).

  setup                         create the first administrator account (interactive)
  user add <name> [--role admin|profesor] [--password-stdin | --generate]
  user passwd <name> [--password-stdin | --generate] [--keep-sessions]
  user list | user remove <name>
  admin-password [--generate | --password-stdin | --disable]   separate password for Administrare
  sessions revoke [<name>]
  enroll open [minutes] | enroll close | enroll status
  devices
  status
  laptops                       professors' laptops (screen sharing)
  laptops enroll open [min] | laptops enroll close | laptops revoke <id>
  laptops remove <id>           delete a laptop and its screen-sharing history (e.g. test laptops)
  devices revoke <id>           un-register a mini PC (it must be installed/approved again)
  share                         active and recent screen sharing sessions

Password changes never touch device credentials or streams: players keep playing.
"""
import argparse
import getpass
import secrets
import string
import sys
import time

from . import config, db, security


def _read_password(args, confirm=True):
    if getattr(args, "generate", False):
        alphabet = string.ascii_letters + string.digits
        pw = "-".join("".join(secrets.choice(alphabet) for _ in range(5)) for _ in range(4))
        return pw, True
    if getattr(args, "password_stdin", False):
        pw = sys.stdin.readline().rstrip("\n")
    else:
        pw = getpass.getpass("Parolă nouă: ")
        if confirm and getpass.getpass("Repetă parola: ") != pw:
            sys.exit("Parolele nu coincid.")
    if len(pw) < 10:
        sys.exit("Parola trebuie să aibă cel puțin 10 caractere.")
    return pw, False


def _norm(name):
    name = (name or "").strip().lower()
    if not name or len(name) > 60 or any(ch.isspace() for ch in name):
        sys.exit("Nume de utilizator invalid (fără spații, maximum 60 de caractere).")
    return name


def cmd_setup(conn, args):
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        print("Există deja conturi. Folosește: usamv user passwd <nume>")
        return
    name = _norm(args.username or input("Nume de utilizator pentru administrator [admin]: ") or "admin")
    args.generate = args.generate
    pw, gen = _read_password(args)
    conn.execute("INSERT INTO users(username,pw_hash,role,created,pw_changed) VALUES(?,?,?,?,?)",
                 (name, security.hash_password(pw), "admin", time.time(), time.time()))
    print(f"Cont creat: {name} (administrator).")
    if gen:
        print(f"Parola generată (afișată o singură dată): {pw}")


def cmd_user(conn, args):
    if args.action == "list":
        for r in conn.execute("SELECT username, role, created, pw_changed FROM users ORDER BY id"):
            n = conn.execute("SELECT COUNT(*) FROM sessions s JOIN users u ON u.id=s.user_id WHERE u.username=? "
                             "AND s.expires > ?", (r["username"], time.time())).fetchone()[0]
            print(f"{r['username']:20} {r['role']:9} parolă schimbată {time.strftime('%Y-%m-%d %H:%M', time.localtime(r['pw_changed']))}"
                  f"  sesiuni active: {n}")
        return
    name = _norm(args.name)
    row = conn.execute("SELECT * FROM users WHERE username=?", (name,)).fetchone()
    if args.action == "add":
        if row:
            sys.exit("Utilizatorul există deja.")
        pw, gen = _read_password(args)
        conn.execute("INSERT INTO users(username,pw_hash,role,created,pw_changed) VALUES(?,?,?,?,?)",
                     (name, security.hash_password(pw), args.role, time.time(), time.time()))
        print(f"Cont creat: {name} ({args.role}).")
        if gen:
            print(f"Parola generată (afișată o singură dată): {pw}")
    elif args.action == "passwd":
        if not row:
            sys.exit("Utilizator necunoscut.")
        pw, gen = _read_password(args)
        conn.execute("UPDATE users SET pw_hash=?, pw_changed=? WHERE id=?",
                     (security.hash_password(pw), time.time(), row["id"]))
        if not args.keep_sessions:
            conn.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))
        db.log_event(conn, "info", "admin", f"Parola pentru „{name}” a fost schimbată (CLI)")
        print(f"Parola pentru {name} a fost schimbată." +
              ("" if args.keep_sessions else " Sesiunile deschise au fost închise."))
        print("Ecranele și fluxurile video nu sunt afectate.")
        if gen:
            print(f"Parola generată (afișată o singură dată): {pw}")
    elif args.action == "remove":
        if not row:
            sys.exit("Utilizator necunoscut.")
        if row["role"] == "admin" and conn.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0] <= 1:
            sys.exit("Nu poți șterge ultimul administrator.")
        conn.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))
        conn.execute("DELETE FROM users WHERE id=?", (row["id"],))
        print(f"Cont șters: {name}.")


def cmd_admin_password(conn, args):
    """Separate password for the Administrare tab (on top of the normal login)."""
    if args.disable:
        conn.execute("DELETE FROM settings WHERE key='admin_pw_hash'")
        conn.execute("UPDATE sessions SET admin_until=NULL")
        print("Parola de administrare a fost ștearsă: tabul Administrare rămâne blocat până setezi una nouă.")
        return
    pw, gen = _read_password(args)
    db.set_setting(conn, "admin_pw_hash", security.hash_password(pw))
    conn.execute("UPDATE sessions SET admin_until=NULL")  # every open Administrare tab must unlock again
    db.log_event(conn, "info", "admin", "Parola de administrare a fost schimbată (CLI)")
    print("Parola de administrare a fost setată. Tabul Administrare cere acum această parolă.")
    print("Ecranele, playlisturile și login-ul obișnuit nu sunt afectate.")
    if gen:
        print(f"Parola generată (afișată o singură dată): {pw}")


def cmd_sessions(conn, args):
    if args.name:
        r = conn.execute("SELECT id FROM users WHERE username=?", (_norm(args.name),)).fetchone()
        if not r:
            sys.exit("Utilizator necunoscut.")
        n = conn.execute("DELETE FROM sessions WHERE user_id=?", (r["id"],)).rowcount
    else:
        n = conn.execute("DELETE FROM sessions").rowcount
    print(f"{n} sesiuni închise.")


def cmd_enroll(conn, args):
    if args.action == "open":
        until = time.time() + args.minutes * 60
        db.set_setting(conn, "enroll_open_until", until)
        print(f"Înregistrarea automată a mini PC-urilor e deschisă până la "
              f"{time.strftime('%H:%M', time.localtime(until))} ({args.minutes} min).")
        print("Un PC se aprobă automat doar dacă numărul lui (PC 01–14) nu e deja folosit.")
    elif args.action == "close":
        db.set_setting(conn, "enroll_open_until", 0)
        print("Înregistrarea automată e închisă. Cererile noi așteaptă aprobare în Administrare.")
    else:
        u = db.get_settings(conn).get("enroll_open_until") or 0
        print("deschisă până la " + time.strftime("%H:%M", time.localtime(u)) if u > time.time() else "închisă")
        for r in conn.execute("SELECT * FROM enroll_requests WHERE status='pending'"):
            print(f"  în așteptare: {r['device_id'].upper()} de la {r['hostname']} ({r['ip']}) cod {r['code']}")


def cmd_devices(conn, args):
    if getattr(args, "action", None) == "revoke":
        if args.id not in config.DEVICE_IDS:
            sys.exit("PC necunoscut (pc01 … pc14).")
        conn.execute("UPDATE devices SET token_hash=NULL, hostname=NULL, machine_id=NULL, health=NULL, "
                     "player_version=NULL, last_seen=NULL WHERE id=?", (args.id,))
        db.log_event(conn, "warn", "admin", f"Acces revocat pentru {args.id.upper()} (CLI)", args.id)
        print(f"{args.id.upper()} nu mai este înregistrat.")
        return
    now = time.time()
    for d in conn.execute("SELECT * FROM devices ORDER BY num"):
        on = d["last_seen"] and now - d["last_seen"] < config.ONLINE_AFTER_S
        print(f"{d['id'].upper():5} {d['name'][:24]:24} {'online ' if on else 'offline'} "
              f"{'înregistrat pe ' + (d['hostname'] or '?') if d['token_hash'] else 'neînregistrat'}")


def cmd_laptops(conn, args):
    if args.action == "enroll":
        if args.arg == "close":
            db.set_setting(conn, "laptop_enroll_open_until", 0)
            print("Înregistrarea automată a laptopurilor e închisă. Cererile noi așteaptă aprobare în Administrare.")
        else:
            mins = int(args.minutes or 60)
            until = time.time() + mins * 60
            db.set_setting(conn, "laptop_enroll_open_until", until)
            print(f"Laptopurile instalate până la {time.strftime('%H:%M', time.localtime(until))} se aprobă automat.")
        return
    if args.action == "revoke":
        n = conn.execute("UPDATE laptops SET revoked=1, token_hash=NULL WHERE id=?", (args.arg,)).rowcount
        print("Acces revocat." if n else "Laptop necunoscut.")
        return
    if args.action == "remove":
        row = conn.execute("SELECT * FROM laptops WHERE id=?", (args.arg,)).fetchone()
        if not row:
            sys.exit("Laptop necunoscut.")
        sids = [r[0] for r in conn.execute("SELECT id FROM share_sessions WHERE laptop_id=?", (args.arg,))]
        if conn.execute("SELECT COUNT(*) FROM share_sessions WHERE laptop_id=? AND status!='ended'", (args.arg,)).fetchone()[0]:
            sys.exit("Laptopul partajează acum; oprește partajarea întâi.")
        for sid in sids:
            for t in ("share_session_devices", "share_events"):
                conn.execute(f"DELETE FROM {t} WHERE session_id=?", (sid,))
        conn.execute("DELETE FROM share_sessions WHERE laptop_id=?", (args.arg,))
        conn.execute("DELETE FROM laptops WHERE id=?", (args.arg,))
        conn.execute("DELETE FROM laptop_requests WHERE laptop_id=?", (args.arg,))
        print(f"Șters: {row['name']} ({row['hostname']}) și {len(sids)} sesiuni din istoric.")
        return
    for r in conn.execute("SELECT * FROM laptops WHERE revoked=0 ORDER BY num"):
        seen = time.strftime('%Y-%m-%d %H:%M', time.localtime(r['last_seen'])) if r['last_seen'] else '—'
        print(f"{r['id']:7} {r['name'][:22]:22} {r['hostname'] or '?':18} {r['win_user'] or '':16} ultima dată {seen}")
    for r in conn.execute("SELECT * FROM laptop_requests WHERE status='pending'"):
        print(f"  în așteptare: {r['hostname']} ({r['win_user']}, {r['ip']}) cod {r['code']}")


def cmd_share(conn, args):
    for r in conn.execute("SELECT * FROM share_sessions ORDER BY created DESC LIMIT 20"):
        tvs = ",".join(x[0].upper() for x in conn.execute(
            "SELECT device_id FROM share_session_devices WHERE session_id=?", (r["id"],)))
        t0 = time.strftime('%m-%d %H:%M:%S', time.localtime(r['started'] or r['created']))
        dur = (r['ended'] or time.time()) - r['started'] if r['started'] else 0
        print(f"{r['id']} {t0} {r['laptop_name'][:16]:16} {r['status']:8} {r['outcome'] or '':12} "
              f"{dur:7.0f}s {tvs}  {r['end_reason'] or ''}")


def cmd_status(conn, args):
    rend, ts = db.kv_get(conn, "renderer", {})
    print("renderer:", rend.get("state"), f"(acum {time.time() - ts:.0f}s)" if ts else "")
    for r in conn.execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status"):
        print(f"  jobs {r['status']}: {r['n']}")
    for r in conn.execute("SELECT status, COUNT(*) n FROM renders GROUP BY status"):
        print(f"  renders {r['status']}: {r['n']}")
    cmd_devices(conn, args)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="usamv")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("setup")
    p.add_argument("--username")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--password-stdin", action="store_true")
    g.add_argument("--generate", action="store_true")
    p = sp.add_parser("user")
    p.add_argument("action", choices=["add", "passwd", "list", "remove"])
    p.add_argument("name", nargs="?")
    p.add_argument("--role", choices=["admin", "profesor"], default="profesor")
    p.add_argument("--keep-sessions", action="store_true")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--password-stdin", action="store_true")
    g.add_argument("--generate", action="store_true")
    p = sp.add_parser("admin-password")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--password-stdin", action="store_true")
    g.add_argument("--generate", action="store_true")
    g.add_argument("--disable", action="store_true")
    p = sp.add_parser("sessions")
    p.add_argument("action", choices=["revoke"])
    p.add_argument("name", nargs="?")
    p = sp.add_parser("enroll")
    p.add_argument("action", choices=["open", "close", "status"])
    p.add_argument("minutes", nargs="?", type=int, default=60)
    p = sp.add_parser("devices")
    p.add_argument("action", nargs="?", choices=["list", "revoke"], default="list")
    p.add_argument("id", nargs="?")
    sp.add_parser("status")
    p = sp.add_parser("laptops")
    p.add_argument("action", nargs="?", choices=["list", "enroll", "revoke", "remove"], default="list")
    p.add_argument("arg", nargs="?")
    p.add_argument("minutes", nargs="?", type=int)
    sp.add_parser("share")
    args = ap.parse_args(argv)
    if args.cmd == "user" and args.action != "list" and not args.name:
        ap.error("lipsește numele de utilizator")
    conn = db.connect()
    {"setup": cmd_setup, "user": cmd_user, "admin-password": cmd_admin_password, "sessions": cmd_sessions, "enroll": cmd_enroll,
     "devices": cmd_devices, "status": cmd_status, "laptops": cmd_laptops, "share": cmd_share}[args.cmd](conn, args)


if __name__ == "__main__":
    main()
