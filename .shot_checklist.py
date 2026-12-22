from playwright.sync_api import sync_playwright
import os, shutil, time

URL = "http://100.101.249.96:18143/session/1fb561fe4629"
OUT = "/tmp/checklist_shots"
STATUS = "/tmp/checklist_shot_status.txt"
MD_DIR = "/home/elijah/MD"
os.makedirs(OUT, exist_ok=True)

INJECT = (
    "window.S = window.S || {};"
    "S.todos = ["
    " {id:'t1', content:'Draft the plan letter', status:'completed'},"
    " {id:'t2', content:'Wire the checklist panel', status:'in_progress'},"
    " {id:'t3', content:'Take desktop and phone screenshots', status:'pending'}"
    "];"
    "S.todoStateMeta = {ts: Date.now(), version: 1};"
    "if (typeof window.applyPlanChecklistPreference === 'function') window.applyPlanChecklistPreference();"
    "if (typeof window.toggleChecklistPanel === 'function') window.toggleChecklistPanel();"
    "1;"
)

STATE_JS = (
    "(function(){var b=document.getElementById('checklistToggleBtn');"
    "var w=document.getElementById('checklistPanelWrapper');"
    "var p=document.getElementById('checklistPanel');"
    "return JSON.stringify({btnHidden:b?b.hidden:'no-btn',"
    "wrapHidden:w?w.hidden:'no-wrap',"
    "rows:p?p.querySelectorAll('div').length:0,"
    "count:(document.getElementById('checklistCount')||{}).textContent});})()"
)

chrome = shutil.which("google-chrome") or shutil.which("google-chrome-stable") or shutil.which("chromium") or shutil.which("chromium-browser")
lines = []
try:
    with sync_playwright() as p:
        kw = {"headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"]}
        if chrome:
            kw["executable_path"] = chrome
        browser = p.chromium.launch(**kw)
        for name, w, h in (("desktop", 1280, 900), ("phone", 390, 844)):
            ctx = browser.new_context(viewport={"width": w, "height": h})
            pg = ctx.new_page()
            pg.goto(URL, wait_until="load", timeout=60000)
            time.sleep(3.0)
            pg.evaluate(INJECT)
            time.sleep(1.5)
            info = pg.evaluate(STATE_JS)
            out = os.path.join(OUT, "webapp_checklist_panel_%s_20261219.png" % name)
            pg.screenshot(path=out)
            final = os.path.join(MD_DIR, "webapp_checklist_panel_%s_20261219.png" % name)
            shutil.copy2(out, final)
            lines.append("saved %s state=%s" % (final, info))
            ctx.close()
        browser.close()
except Exception as e:
    lines.append("ERROR %r" % (e,))
with open(STATUS, "w") as fh:
    fh.write("\n".join(lines) + "\n")
print("\n".join(lines))