"""Browser walk-through of the Test tab. Usage: python ui_test_mode.py <base> <user> <pwfile> <out>"""
import sys, time
from playwright.sync_api import sync_playwright
base, user, pwfile, out = sys.argv[1:5]
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1440, "height": 1000})
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.goto(base + "/"); pg.fill("input[autocomplete=username]", user); pg.fill("input[autocomplete=current-password]", open(pwfile).read().strip())
    pg.click("button[type=submit]"); pg.wait_for_selector(".dev-card")
    pg.click(".side >> text=Test"); pg.wait_for_selector(".test-status"); time.sleep(2)
    pg.screenshot(path=f"{out}/t1-test-idle.png", full_page=True)
    pg.click(".test-status .nx-btn-accent"); pg.wait_for_selector(".nx-sheet"); time.sleep(0.3)
    pg.screenshot(path=f"{out}/t2-confirm.png")
    pg.click(".nx-sheet .nx-btn-white"); time.sleep(6)
    pg.screenshot(path=f"{out}/t3-test-running.png")
    pg.click(".side >> text=Ecrane"); time.sleep(3); pg.screenshot(path=f"{out}/t4-dash-banner.png")
    pg.click(".side >> text=Test"); time.sleep(1)
    pg.click("text=Editează ecranele"); pg.wait_for_selector(".test-edit-grid"); time.sleep(0.5)
    pg.locator(".test-edit-row input").nth(0).fill("Sala 9")
    pg.locator(".test-edit-row input").nth(1).fill("Intrare principală")
    pg.screenshot(path=f"{out}/t5-edit.png", full_page=True)
    pg.click(".ps-foot .nx-btn-accent"); time.sleep(12)
    pg.screenshot(path=f"{out}/t6-after-rename.png")
    pg.click(".test-status .nx-btn-white"); time.sleep(4)
    pg.screenshot(path=f"{out}/t7-stopped.png")
    b.close()
print("errors:", errs or "none")
