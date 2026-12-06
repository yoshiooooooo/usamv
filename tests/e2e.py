#!/usr/bin/env python3
"""End-to-end client for tests (stdlib only). Talks to the public URL like a
browser (session + CSRF header) and like mini PCs (enrollment + bearer token).

  python3 e2e.py login <user> <pwfile>
  python3 e2e.py upload <file>...
  python3 e2e.py enroll-all            # opens the enrollment window, enrolls pc01..pc14, saves tokens
  python3 e2e.py playlist <name> <mid:dur>...
  python3 e2e.py play <pid> now <pc01,pc02|all>
"""
import hashlib, http.cookiejar, json, os, secrets, sys, time, urllib.request

BASE = os.environ.get("USAMV_URL", "https://usamv.tune-worx.com")
STATE = os.environ.get("E2E_STATE", os.path.join(os.path.dirname(__file__), ".e2e"))
os.makedirs(STATE, exist_ok=True)
CJ = http.cookiejar.MozillaCookieJar(os.path.join(STATE, "cookies.txt"))
try:
    CJ.load(ignore_discard=True)
except Exception:
    pass
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CJ))
UA = "USAMV-e2e/1.0"


def req(method, path, body=None, raw=None, headers=None, auth=None, ctype="application/json"):
    h = {"User-Agent": UA, "X-USAMV": "1"}
    h.update(headers or {})
    data = raw
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = ctype
    if auth:
        h["Authorization"] = "Bearer " + auth
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with OP.open(r, timeout=60) as resp:
            out = resp.read()
            CJ.save(ignore_discard=True)
            return resp.status, out
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def jreq(*a, **k):
    st, b = req(*a, **k)
    try:
        return st, json.loads(b)
    except Exception:
        return st, b


def login(user, pwfile):
    st, j = jreq("POST", "/api/auth/login", {"username": user, "password": open(pwfile).read().strip()})
    print(st, j)


def upload(path):
    size = os.path.getsize(path)
    name = os.path.basename(path)
    st, j = jreq("POST", "/api/media/upload", {"name": name, "size": size, "type": ""})
    assert st == 200, j
    chunk = j["chunk"]
    with open(path, "rb") as f:
        i = 0
        while True:
            b = f.read(chunk)
            if not b:
                break
            s2, _ = req("PUT", f"/api/media/upload/{j['id']}/{i}", raw=b, headers={"Content-Type": "application/octet-stream"})
            assert s2 == 200, s2
            i += 1
    st, k = jreq("POST", f"/api/media/upload/{j['id']}/complete", {})
    assert st == 200, k
    return k["id"]


def wait_media(ids, timeout=600):
    t = time.time()
    while time.time() - t < timeout:
        _, s = jreq("GET", "/api/state")
        st = {m["id"]: m["status"] for m in s["media"]}
        if all(st.get(i) in ("ready", "failed") for i in ids):
            return st
        time.sleep(2)
    raise SystemExit("media timeout")


def enroll(did, open_window=True):
    secret = secrets.token_urlsafe(32)
    st, j = jreq("POST", "/api/device/enroll", {"device_id": did, "hostname": f"SIM-{did.upper()}",
                                                "machine_id": f"sim-{did}", "version": "e2e",
                                                "secret_hash": hashlib.sha256(secret.encode()).hexdigest()})
    assert st == 200, j
    for _ in range(30):
        st, k = jreq("POST", "/api/device/enroll/poll", {"request_id": j["request_id"], "secret": secret})
        if k.get("status") == "approved":
            return k["token"]
        time.sleep(1)
    return None


def tokens():
    p = os.path.join(STATE, "tokens.json")
    return json.load(open(p)) if os.path.exists(p) else {}


def main():
    cmd = sys.argv[1]
    if cmd == "login":
        login(sys.argv[2], sys.argv[3])
    elif cmd == "upload":
        ids = [upload(p) for p in sys.argv[2:]]
        st = wait_media(ids)
        for p, i in zip(sys.argv[2:], ids):
            print(i, st[i], os.path.basename(p))
    elif cmd == "enroll-all":
        print(jreq("POST", "/api/admin/enroll/window", {"minutes": 10}))
        toks = tokens()
        for i in range(1, 15):
            did = f"pc{i:02d}"
            t = enroll(did)
            print(did, "enrolled" if t else "FAILED")
            if t:
                toks[did] = t
        json.dump(toks, open(os.path.join(STATE, "tokens.json"), "w"))
        os.chmod(os.path.join(STATE, "tokens.json"), 0o600)
        print(jreq("POST", "/api/admin/enroll/window", {"minutes": 0}))
    elif cmd == "playlist":
        items = []
        for a in sys.argv[3:]:
            mid, _, dur = a.partition(":")
            items.append({"mid": mid, "dur": int(dur or 10)})
        print(jreq("POST", "/api/playlists", {"name": sys.argv[2], "items": items}))
    elif cmd == "play":
        pid, mode, tvs = sys.argv[2], sys.argv[3], sys.argv[4]
        tvs = [f"pc{i:02d}" for i in range(1, 15)] if tvs == "all" else tvs.split(",")
        body = {"pid": pid, "tvs": tvs, "mode": mode}
        if mode == "schedule":
            body.update(json.loads(sys.argv[5]))
        print(jreq("POST", "/api/play", body))
    elif cmd == "state":
        print(json.dumps(jreq("GET", "/api/state")[1], indent=1, ensure_ascii=False)[:6000])
    elif cmd == "get":
        st, b = req("GET", sys.argv[2], auth=tokens().get(sys.argv[3]) if len(sys.argv) > 3 else None)
        print(st)
        sys.stdout.write(b.decode(errors="replace")[:3000])


if __name__ == "__main__":
    main()
