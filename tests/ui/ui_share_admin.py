"""Control panel walk-through of the screen-sharing parts (dashboard indicator, Administrare →
Partajare ecran live, preview enlarge, Istoric partajări, details, CSV, laptops, settings).
Runs inside usamv/apptest next to tests/apptest/browser (test stack only):
    python3 ui_share_admin.py <user> <pwfile> <out> [<admin pwfile>]"""
import json
import sys
import time

sys.path.insert(0, "/t")
from cdp import Page  # noqa: E402

user, pwfile, out = sys.argv[1:4]
pg = Page(9223, "127.0.0.1:8131")
pw = open(pwfile).read().strip()
apw = open(sys.argv[4]).read().strip() if len(sys.argv) > 4 else pw + "-admin"
post = "fetch('{u}',{{method:'POST',headers:{{'Content-Type':'application/json','X-USAMV':'1'}},body:JSON.stringify({b})}}).then(r=>r.status)"
print("login", pg.js(post.format(u="/api/auth/login", b=json.dumps({"username": user, "password": pw}))))
print("admin unlock", pg.js(post.format(u="/api/admin/unlock", b=json.dumps({"password": apw}))))
pg.call("Page.reload")
time.sleep(3)
pg.wait("document.querySelectorAll('.dev-card').length===14")
time.sleep(2)
pg.shot(f"{out}/a1-dashboard.png")
print("dashboard live cards:", pg.js("Array.from(document.querySelectorAll('.thumb-live')).map(e=>e.innerText.replace(/\\n/g,' '))"))
pg.js("Array.from(document.querySelectorAll('.side .nx-menu-item, .side button')).find(b=>b.textContent.includes('Administrare')).click()")
pg.wait("!!document.querySelector('.sh-hist')", 30)
pg.js("Array.from(document.querySelectorAll('.sec-title')).find(h=>h.textContent.includes('Partajare ecran live')).scrollIntoView()")
pg.wait("document.querySelectorAll('.sh-prev video').length>0 && Array.from(document.querySelectorAll('.sh-prev video')).every(v=>v.readyState>=2 && v.videoWidth>0)", 40)
time.sleep(2)
pg.shot(f"{out}/a2-live.png")
print("previews:", pg.js("Array.from(document.querySelectorAll('.sh-prev video')).map(v=>v.videoWidth+'x'+v.videoHeight)"))
pg.js("document.querySelector('.sh-prev').click()")
pg.wait("!!document.querySelector('.nx-sheet .pv-video') && document.querySelector('.nx-sheet .pv-video').videoWidth>0", 20)
time.sleep(1.5)
pg.shot(f"{out}/a3-enlarged.png")
pg.js("document.querySelector('.nx-sheet button').click()")
time.sleep(0.5)
pg.js("Array.from(document.querySelectorAll('.sec-title')).find(h=>h.textContent.includes('Istoric')).scrollIntoView()")
time.sleep(1.5)
pg.shot(f"{out}/a4-history.png")
pg.js("document.querySelector('.sh-row').click()")
pg.wait("!!document.querySelector('.sh-detail')", 10)
time.sleep(0.8)
pg.shot(f"{out}/a5-detail.png")
pg.js("document.querySelector('.nx-sheet button').click()")
time.sleep(0.3)
csv = pg.js("fetch('/api/admin/share/history.csv').then(r=>r.text())")
open(f"{out}/history.csv", "w").write(csv)
print("csv lines:", len(csv.strip().splitlines()), "| header:", csv.splitlines()[0][:100])
pg.js("Array.from(document.querySelectorAll('.sec-title')).find(h=>h.textContent.includes('Laptopuri')).scrollIntoView()")
time.sleep(1)
pg.shot(f"{out}/a6-laptops.png")
pg.js("Array.from(document.querySelectorAll('.sec-title')).find(h=>h.textContent.includes('Ieșire video')).scrollIntoView()")
time.sleep(1)
pg.shot(f"{out}/a7-settings.png")
# leaving Administrare releases the preview connections
pg.js("Array.from(document.querySelectorAll('.side .nx-menu-item, .side button')).find(b=>b.textContent.includes('Ecrane')).click()")
time.sleep(2)
print("previews after leaving:", pg.js("document.querySelectorAll('.sh-prev video').length"))
print("errors:", pg.errors or "none")
