"""Headless browser walk-through of the control panel (Playwright/Chromium).
Usage: python ui_test.py <base url> <user> <password file> <out dir>"""
import sys, time
from playwright.sync_api import sync_playwright
base, user, pwfile, out = sys.argv[1:5]
pw = open(pwfile).read().strip()
errors = []
def nav(pg, tag, name):
    sel = f'.tabbar button:has-text("{name}")' if tag == "phone" else f'.side >> text={name}'
    pg.click(sel)
with sync_playwright() as p:
    b = p.chromium.launch()
    for vw, vh, tag in ((1440, 1000, "laptop"), (390, 844, "phone")):
        pg = b.new_page(viewport={"width": vw, "height": vh}, device_scale_factor=1)
        pg.on("console", lambda m: errors.append(f"[{tag}] console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: errors.append(f"[{tag}] pageerror: {e}"))
        pg.goto(base + "/")
        pg.wait_for_selector(".login-card")
        pg.screenshot(path=f"{out}/{tag}-01-login.png")
        pg.click("button[type=submit]"); time.sleep(0.4)
        pg.screenshot(path=f"{out}/{tag}-02-login-empty-errors.png")
        pg.fill("input[autocomplete=username]", user); pg.fill("input[autocomplete=current-password]", "wrong-password")
        pg.click("button[type=submit]"); pg.wait_for_selector(".nx-alert"); pg.screenshot(path=f"{out}/{tag}-03-login-wrong.png")
        pg.fill("input[autocomplete=current-password]", pw); pg.click("button[type=submit]")
        pg.wait_for_selector(".dev-card"); time.sleep(2.5)
        pg.screenshot(path=f"{out}/{tag}-04-ecrane.png", full_page=True)
        if tag == "laptop":
            pg.click(".dev-card >> nth=0"); pg.click(".dev-card >> nth=2"); time.sleep(0.3)
            pg.screenshot(path=f"{out}/{tag}-05-selection.png")
            pg.click(".actionbar .nx-btn-accent"); pg.wait_for_selector(".nx-sheet"); time.sleep(0.3)
            pg.screenshot(path=f"{out}/{tag}-06-play-sheet.png")
            pg.click(".nx-seg button >> nth=1"); time.sleep(0.3)
            pg.screenshot(path=f"{out}/{tag}-07-schedule-sheet.png", full_page=True)
            pg.click(".ps-foot .nx-btn-outline"); time.sleep(0.3)
        nav(pg, tag, "Media"); pg.wait_for_selector(".media-card"); time.sleep(1.5)
        pg.screenshot(path=f"{out}/{tag}-08-media.png", full_page=True)
        nav(pg, tag, "Playlisturi"); pg.wait_for_selector(".pl-card"); time.sleep(1)
        pg.screenshot(path=f"{out}/{tag}-09-playlists.png", full_page=True)
        pg.click(".pl-card .nx-btn-glass >> nth=0"); pg.wait_for_selector(".rows .row"); time.sleep(1)
        pg.screenshot(path=f"{out}/{tag}-10-editor.png", full_page=True)
        nav(pg, tag, "Programări"); time.sleep(1.5)
        pg.screenshot(path=f"{out}/{tag}-11-programari.png", full_page=True)
        if tag == "laptop":
            pg.click("text=Administrare"); pg.wait_for_selector(".adm-grid"); time.sleep(2)
            pg.screenshot(path=f"{out}/{tag}-12-admin.png", full_page=True)
        pg.close()
    b.close()
print("\n".join(errors) if errors else "no console errors")
