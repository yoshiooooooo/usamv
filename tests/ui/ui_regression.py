"""Visits every tab of the control panel and reports JavaScript errors (test stack, CDP)."""
import json, sys, time
sys.path.insert(0, "/t")
from cdp import Page
user, pwfile, out = sys.argv[1:4]
pg = Page(9223, "127.0.0.1:8131")
pw = open(pwfile).read().strip()
post = "fetch('{u}',{{method:'POST',headers:{{'Content-Type':'application/json','X-USAMV':'1'}},body:JSON.stringify({b})}}).then(r=>r.status)"
pg.js(post.format(u="/api/auth/login", b=json.dumps({"username": user, "password": pw})))
pg.js(post.format(u="/api/admin/unlock", b=json.dumps({"password": pw + "-admin"})))
pg.call("Page.reload"); time.sleep(3); pg.wait("document.querySelectorAll('.dev-card').length===14")
for tab in ["Media", "Playlisturi", "Programări", "Test", "Administrare", "Ecrane"]:
    pg.js(f"Array.from(document.querySelectorAll('.side .nx-menu-item, .side button')).find(b=>b.textContent.trim().endsWith({json.dumps(tab)})).click()")
    time.sleep(2.5)
    h1 = pg.js("(document.querySelector('.page h1')||{}).textContent")
    pg.shot(f"{out}/r-{tab}.png")
    print(f"{tab}: heading={h1!r}")
print("errors:", pg.errors or "none")
