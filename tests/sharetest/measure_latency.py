"""Runs inside a simulated mini PC (usamv/playertest): asks mpv for the frame on screen and
decodes the publisher's wall-clock barcode. Prints one delay (ms) per sample + a summary.
Publisher and TV run on the same host clock."""
import glob, json, socket, statistics, sys, time
from PIL import Image
BITS, BLK, X0, Y0 = 24, 56, 40, 40
n = int(sys.argv[1]) if len(sys.argv) > 1 else 20
sock = sorted(glob.glob("/tmp/usamv-mpv-*.sock"), key=lambda p: -__import__("os").path.getmtime(p))[0]
s = socket.socket(socket.AF_UNIX); s.connect(sock); f = s.makefile("rb")
def cmd(*a):
    s.sendall((json.dumps({"command": list(a), "request_id": 7}) + "\n").encode())
    while True:
        m = json.loads(f.readline())
        if m.get("request_id") == 7: return m
out = []
for i in range(n):
    t = time.time()
    r = cmd("screenshot-to-file", "/tmp/shot.png", "video")
    if r.get("error") != "success": print("shot failed", r); time.sleep(0.5); continue
    im = Image.open("/tmp/shot.png").convert("L"); w, h = im.size; sx, sy = w / 1920, h / 1080
    v = 0
    for b in range(BITS):
        px = im.getpixel((int((X0 + b * BLK + BLK / 2) * sx), int((Y0 + BLK / 2) * sy)))
        v = (v << 1) | (1 if px > 128 else 0)
    d = ((int(t * 1000) & 0xFFFFFF) - v) % (1 << 24)
    if d < 60000: out.append(d); print(f"delay {d} ms ({w}x{h})", flush=True)
    time.sleep(0.7)
if out:
    out.sort()
    print(f"SUMMARY n={len(out)} median={statistics.median(out):.0f} ms min={out[0]} max={out[-1]} p90={out[int(len(out)*0.9)-1]}")
