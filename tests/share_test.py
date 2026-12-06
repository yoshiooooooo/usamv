"""Screen-sharing scenarios against the isolated test stack (tests/stack/docker-compose.test.yml)
with 14 simulated mini PCs (usamv/playertest, player 1.1) and WHIP test publishers
(usamv/sharetest, stand-ins for professors' laptops).

    python3 tests/share_test.py <admin user> <pwfile> <admin pwfile> <tokA> <tokC> [scenario ...]

Each scenario prints PASS/FAIL lines; resource figures come from `docker stats`."""
import http.cookiejar
import json
import os
import subprocess
import sys
import time
import urllib.request

S = "http://127.0.0.1:8131"
user, pwf, apwf, tokA_f, tokC_f = sys.argv[1:6]
ONLY = sys.argv[6:]
TOK = {"A": open(tokA_f).read().strip(), "C": open(tokC_f).read().strip()}
COMPOSE = ["docker", "compose", "-p", "usamv-test", "-f", "/opt/usamv/tests/stack/docker-compose.test.yml"]
results = []
jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def req(method, path, body=None, token=None, admin=False, raw=False):
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    if admin:
        h["X-USAMV"] = "1"
    r = urllib.request.Request(S + path, data=json.dumps(body).encode() if body is not None else None, headers=h, method=method)
    try:
        with (opener if admin else urllib.request.build_opener()).open(r, timeout=40) as resp:
            data = resp.read()
            return resp.status, (data if raw else json.loads(data or b"{}"))
    except urllib.error.HTTPError as e:
        data = e.read()
        try:
            return e.code, json.loads(data or b"{}")
        except ValueError:
            return e.code, data


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)


def sh(*a, **k):
    return subprocess.run(list(a), capture_output=True, text=True, **k)


def cli(*a):
    return sh(*COMPOSE, "exec", "-T", "web", "python", "-m", "usamv.cli", *a).stdout


def publish(name, tok, devices, seconds, size="1280x720", leave="stop"):
    sh("docker", "rm", "-f", f"usamv-pub-{name}")
    return sh("docker", "run", "-d", "--rm", "--network", "host", "--name", f"usamv-pub-{name}", "usamv/sharetest",
              "--server", S, "--token", tok, "--devices", ",".join(devices), "--seconds", str(seconds), "--size", size,
              "--leave", leave).returncode == 0


def publog(name):
    return sh("docker", "logs", f"usamv-pub-{name}").stdout


def live():
    return req("GET", "/api/admin/share/live", admin=True)[1]


def wait(fn, timeout, step=0.5):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = fn()
        if v:
            return v, time.time() - t0
        time.sleep(step)
    return None, time.time() - t0


def targets():
    """What each simulated TV is playing right now (from its player log)."""
    out = {}
    for i in range(1, 15):
        d = f"pc{i:02d}"
        try:
            lines = [x for x in open(f"/tmp/claude-0/tsim-{d}/logs/player.log").read().splitlines() if "now playing:" in x]
            out[d] = lines[-1].split("now playing: ")[1] if lines else "?"
        except OSError:
            out[d] = "?"
    return out


def stats(names):
    r = sh("docker", "stats", "--no-stream", "--format", "{{.Name}};{{.CPUPerc}};{{.MemUsage}};{{.NetIO}}", *names)
    return {ln.split(";")[0]: ln.split(";")[1:] for ln in r.stdout.strip().splitlines()}


def sample_resources(seconds, label):
    names = ["usamv-test-web-1", "usamv-test-mediamtx-1"]
    cpu = {n: [] for n in names}
    mem = {n: [] for n in names}
    net0 = stats(names)
    t0 = time.time()
    while time.time() - t0 < seconds:
        s = stats(names)
        for n in names:
            if n in s:
                cpu[n].append(float(s[n][0].rstrip("%")))
                m = s[n][1].split("/")[0].strip()
                mem[n].append(float(m[:-3]) * (1024 if m.endswith("GiB") else 1) if m[-3:] in ("MiB", "GiB") else 0)
    net1 = stats(names)
    rep = {}
    for n in names:
        rep[n] = {"cpu_avg_%": round(sum(cpu[n]) / max(1, len(cpu[n])), 1), "cpu_max_%": max(cpu[n] or [0]),
                  "mem_max_MiB": round(max(mem[n] or [0]), 1), "net": f"{net0[n][2]} -> {net1[n][2]}"}
    print(f"  resources [{label}] over {seconds}s: {json.dumps(rep)}", flush=True)
    return rep


def ended_all():
    st, d = req("GET", "/api/admin/share/live", admin=True)
    return st == 200 and not d["sessions"]


def stop_all():
    for s in live().get("sessions", []):
        req("POST", f"/api/admin/share/{s['id']}/stop", {}, admin=True)
    for n in ("A", "C", "D"):
        sh("docker", "rm", "-f", f"usamv-pub-{n}")
    wait(ended_all, 10)
    time.sleep(2)


# ------------------------------------------------------------------ setup: admin session, laptop D
pw, apw = open(pwf).read().strip(), open(apwf).read().strip()
assert req("POST", "/api/auth/login", {"username": user, "password": pw}, admin=True)[0] == 200
assert req("POST", "/api/admin/unlock", {"password": apw}, admin=True)[0] == 200
sec = os.urandom(32).hex()
import hashlib  # noqa: E402
st, r = req("POST", "/api/share/enroll", {"hostname": "LAPTOP-LIB", "user": "maria.pop", "machine_id": "m-d",
                                           "secret_hash": hashlib.sha256(sec.encode()).hexdigest()})
TOK["D"] = req("POST", "/api/share/enroll/poll", {"request_id": r["request_id"], "secret": sec})[1]["token"]
ALL = [f"pc{i:02d}" for i in range(1, 15)]


def scenario(name):
    return not ONLY or name in ONLY


# ------------------------------------------------------------------ 1. one TV, start/stop, playlist restored
if scenario("one"):
    print("== one TV: start, live, stop, playlist restored", flush=True)
    stop_all()
    t_req = time.time()
    publish("A", TOK["A"], ["pc01"], 20)
    s, dt = wait(lambda: [x for x in live()["sessions"] if x["status"] == "live" and x["connected"] == 1], 30)
    check("one TV goes live and the TV connects", bool(s), f"{dt:.1f}s from request")
    check("TV pc01 switched to the share", targets()["pc01"].startswith("share:"))
    _, dt = wait(ended_all, 40)
    time.sleep(2)
    check("TV pc01 back on its playlist after stop", targets()["pc01"] == "playlist")
    hist = req("GET", "/api/admin/share/history?per=1", admin=True)[1]["items"][0]
    check("history: completed by professor, TV recorded with connect/disconnect times",
          hist["outcome"] == "completed" and hist["devices"][0]["first_connected"] and hist["devices"][0]["last_disconnected"],
          f"{hist['outcome']} {hist['duration_s']}s")

# ------------------------------------------------------------------ 2. all 14 TVs from one laptop
if scenario("all14"):
    print("== all 14 TVs from one laptop (one outgoing stream)", flush=True)
    stop_all()
    publish("A", TOK["A"], ALL, 75, size="1920x1080")
    s, dt = wait(lambda: [x for x in live()["sessions"] if x["status"] == "live" and x["connected"] == 14], 40)
    check("all 14 TVs receive the stream", bool(s), f"{dt:.1f}s")
    path = "s/" + s[0]["id"]
    lg = sh("docker", "logs", "usamv-test-mediamtx-1")
    mtx = [ln for ln in (lg.stdout + lg.stderr).splitlines() if f"'{path}'" in ln]
    pubs = sum("is publishing to path" in ln for ln in mtx)
    readers = sum("is reading from path" in ln for ln in mtx)
    check("laptop sends ONE stream; server reads it ONCE (remux) for all TVs", pubs == 1 and readers == 1,
          f"publishers={pubs} internal readers={readers}")
    t = targets()
    check("every TV shows the same share", len({t[d] for d in ALL}) == 1 and t["pc01"].startswith("share:"))
    res14 = sample_resources(30, "1 laptop -> 14 TVs, 1080p")
    stop_all()
    time.sleep(3)
    t = targets()
    check("all 14 TVs back on playlists", all(t[d] == "playlist" for d in ALL))

# ------------------------------------------------------------------ 3. three professors at once + conflicts
if scenario("multi"):
    print("== three professors at the same time", flush=True)
    stop_all()
    publish("A", TOK["A"], ALL[0:5], 90)
    publish("C", TOK["C"], ALL[5:10], 90)
    publish("D", TOK["D"], ALL[10:14], 90)
    s, dt = wait(lambda: (lambda L: len(L) == 3 and all(x["status"] == "live" for x in L) and sum(x["connected"] for x in L) == 14 and L)(live()["sessions"]), 45)
    check("3 independent sessions live, 14 TVs connected", bool(s), f"{dt:.1f}s")
    t = targets()
    groups = {}
    for d in ALL:
        groups.setdefault(t[d], []).append(d)
    check("each TV shows its own professor's session", len(groups) == 3 and sorted(len(v) for v in groups.values()) == [4, 5, 5],
          "; ".join(f"{k[-12:]}:{len(v)}" for k, v in groups.items()))
    st, r = req("POST", "/api/share/sessions", {"devices": ["pc03"], "client_req": "x-busy"}, token=TOK["C"])
    check("server refuses a TV used by another professor (409)", st == 409, r.get("error", "")[:80])
    st, r = req("GET", "/api/share/devices", token=TOK["C"])
    states = {d["id"]: d["state"] for d in r["devices"]}
    check("laptop view: own TVs 'mine', others 'busy'", states["pc06"] == "mine" and states["pc01"] == "busy")
    sample_resources(30, "3 laptops -> 14 TVs, 720p")
    stop_all()

# ------------------------------------------------------------------ 4. a TV goes offline and comes back
if scenario("tvoffline"):
    print("== TV offline during a share, then back", flush=True)
    stop_all()
    publish("A", TOK["A"], ["pc02", "pc03"], 80)
    wait(lambda: [x for x in live()["sessions"] if x["connected"] == 2], 30)
    sh("docker", "stop", "-t", "1", "usamv-tsim-pc03")
    ok, dt = wait(lambda: [x for x in live()["sessions"] if x["connected"] == 1], 30)
    check("server notices the TV left", bool(ok), f"{dt:.1f}s")
    sh("docker", "start", "usamv-tsim-pc03")
    ok, dt = wait(lambda: [x for x in live()["sessions"] if x["connected"] == 2], 60)
    check("TV rejoins the running share after it restarts", bool(ok), f"{dt:.1f}s")
    sid = live()["sessions"][0]["id"]
    evs = req("GET", f"/api/admin/share/session/{sid}", admin=True)[1]["events"]
    seq = [e["event"] for e in evs if e.get("device_id") == "pc03"]
    check("history records pc03 connected, disconnected, connected", seq[:3] == ["tv_connected", "tv_disconnected", "tv_connected"], ",".join(seq))
    stop_all()

# ------------------------------------------------------------------ 5. test mode has priority
if scenario("testmode"):
    print("== test mode during a share", flush=True)
    stop_all()
    publish("A", TOK["A"], ["pc04"], 70)
    wait(lambda: [x for x in live()["sessions"] if x["connected"] == 1], 30)
    req("POST", "/api/test/start", {}, admin=True)
    ok, dt = wait(lambda: targets()["pc04"] == "playlist", 15)
    check("test mode takes the TV off the share (identification screen)", bool(ok), f"{dt:.1f}s")
    st, r = req("GET", "/api/share/devices", token=TOK["C"])
    check("laptops see TVs as 'test' and cannot pick them", r["test"] and {d["state"] for d in r["devices"] if d["id"] != "pc04"} <= {"test"})
    req("POST", "/api/test/stop", {}, admin=True)
    ok, dt = wait(lambda: targets()["pc04"].startswith("share:"), 15)
    check("after test mode the TV returns to the running share", bool(ok), f"{dt:.1f}s")
    stop_all()

# ------------------------------------------------------------------ 6. rename propagates to laptops
if scenario("rename"):
    print("== rename a TV while a laptop is watching the list", flush=True)
    st, r = req("GET", "/api/share/devices", token=TOK["C"])
    v = r["v"]
    import threading  # noqa: E402
    got = {}
    th = threading.Thread(target=lambda: got.update(r=req("GET", f"/api/share/devices?wait=25&v={v}", token=TOK["C"])))
    th.start()
    time.sleep(1)
    t0 = time.time()
    req("POST", "/api/devices/names", {"names": {"pc05": "Sala 5 redenumită"}}, admin=True)
    th.join()
    dt = time.time() - t0
    name = {d["id"]: d["name"] for d in got["r"][1]["devices"]}["pc05"]
    check("laptops get the new name without restart", name == "Sala 5 redenumită", f"{dt:.2f}s after rename")
    req("POST", "/api/devices/names", {"names": {"pc05": "PC 5"}}, admin=True)

# ------------------------------------------------------------------ 7. admin stops a share
if scenario("adminstop"):
    print("== administrator stops a share", flush=True)
    stop_all()
    publish("A", TOK["A"], ["pc06"], 60)
    s, _ = wait(lambda: [x for x in live()["sessions"] if x["status"] == "live"], 30)
    t0 = time.time()
    req("POST", f"/api/admin/share/{s[0]['id']}/stop", {}, admin=True)
    ok, dt = wait(lambda: targets()["pc06"] == "playlist", 10)
    check("TV back on playlist after admin stop", bool(ok), f"{dt:.1f}s")
    ok, _ = wait(lambda: "heartbeat 410" in publog("A") or "Partajarea nu mai e activă" in publog("A"), 10)
    check("the laptop is told (HTTP 410, outcome admin)", bool(ok))
    h = req("GET", f"/api/admin/share/session/{s[0]['id']}", admin=True)[1]
    check("history: stopped by administrator, admin recorded", h["outcome"] == "admin" and h["ended_by"] == user,
          f"{h['end_reason']}")

# ------------------------------------------------------------------ 8. laptop loses the network / freezes
if scenario("netloss"):
    print("== laptop network loss (publisher frozen)", flush=True)
    stop_all()
    publish("A", TOK["A"], ["pc07"], 120)
    wait(lambda: [x for x in live()["sessions"] if x["connected"] == 1], 30)
    t0 = time.time()
    sh("docker", "pause", "usamv-pub-A")
    ok, dt = wait(ended_all, 40)
    check("server releases the TV after the timeout (10 s)", bool(ok), f"{dt:.1f}s")
    ok, dt2 = wait(lambda: targets()["pc07"] == "playlist", 10)
    check("TV not stuck on a frozen desktop: playlist back", bool(ok), f"{dt + dt2:.1f}s after freeze")
    sh("docker", "unpause", "usamv-pub-A")
    ok, _ = wait(lambda: "heartbeat 410" in publog("A"), 15)
    check("laptop back online is told the share ended (no silent restart)", bool(ok))
    h = req("GET", "/api/admin/share/history?per=1", admin=True)[1]["items"][0]
    check("history: disconnected, with reason", h["outcome"] == "disconnected", h["end_reason"])

# ------------------------------------------------------------------ 9. laptop switched off abruptly
if scenario("shutdown"):
    print("== laptop shuts down abruptly (publisher killed)", flush=True)
    stop_all()
    publish("A", TOK["A"], ["pc08", "pc09"], 120)
    wait(lambda: [x for x in live()["sessions"] if x["connected"] == 2], 30)
    t0 = time.time()
    sh("docker", "kill", "usamv-pub-A")
    ok, dt = wait(ended_all, 40)
    check("abandoned session removed, TVs released", bool(ok), f"{dt:.1f}s")
    ok, _ = wait(lambda: targets()["pc08"] == "playlist" and targets()["pc09"] == "playlist", 10)
    check("both TVs back on playlists", bool(ok))

# ------------------------------------------------------------------ 10. access restrictions
if scenario("access"):
    print("== access restrictions", flush=True)
    st, _ = req("GET", "/api/admin/share/live")
    check("admin API without login -> 401", st == 401)
    st, _ = req("GET", "/api/admin/share/live", token=TOK["A"])
    check("admin API with a laptop token -> 401", st == 401)
    st, _ = req("POST", "/api/share/sessions", {"devices": ["pc01"]}, token="x" * 40)
    check("start sharing with an invalid token -> 401", st == 401)
    st, _ = req("GET", "/api/admin/share/history.csv")
    check("history CSV without login -> 401", st == 401)
    st, _ = req("POST", "/internal/mtx-auth", {"user": "usamv-web", "password": "guess", "action": "publish", "path": "s/shaaaaaaaaaa"})
    check("MediaMTX auth hook rejects wrong secrets", st == 401)
    st, body = req("GET", "/share/shaaaaaaaaaa/pc01.ts", raw=True)
    check("TV stream without the TV's token -> 401", st == 401)

# ------------------------------------------------------------------ 11. history accuracy
if scenario("history"):
    print("== history timestamps", flush=True)
    stop_all()
    publish("A", TOK["A"], ["pc10"], 12)
    t_req = time.time()
    s, _ = wait(lambda: [x for x in live()["sessions"] if x["status"] == "live"], 30)
    t_live = time.time()
    sid = s[0]["id"]
    wait(ended_all, 40)
    t_end = time.time()
    h = req("GET", f"/api/admin/share/session/{sid}", admin=True)[1]
    check("start time recorded within 1.5 s of going live", abs(h["started"] - t_live) < 1.5, f"Δ={h['started'] - t_live:+.2f}s")
    check("end time recorded within 1.5 s of the stop", abs(h["ended"] - t_end) < 1.5, f"Δ={h['ended'] - t_end:+.2f}s")
    st, csv = req("GET", "/api/admin/share/history.csv?q=" + sid, admin=True, raw=True)
    lines = csv.decode("utf-8-sig").strip().splitlines()
    check("CSV export contains the session (Bucharest time + UTC)", st == 200 and len(lines) == 2 and sid in lines[1], lines[1][:90] if len(lines) > 1 else "")

print()
print(f"SUMMARY: {sum(1 for r in results if r[1])}/{len(results)} passed")
for n, ok, d in results:
    if not ok:
        print("  FAILED:", n, d)
