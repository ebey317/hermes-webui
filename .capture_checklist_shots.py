"""Capture checklist-panel screenshots (desktop + phone) for PROGRESS box 1."""
from __future__ import annotations

import hashlib
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "http://100.101.249.96:18143/"
OUT_DIR = Path("/home/elijah/MD")
DESKTOP = OUT_DIR / "webapp_checklist_desktop_20261219.png"
PHONE = OUT_DIR / "webapp_checklist_phone_20261219.png"

INJECT = (
    "(function(){ window.S = window.S || {};"
    " S.todos = ["
    "  {id:'t1', content:'Draft the plan letter', status:'completed'},"
    "  {id:'t2', content:'Wire the checklist panel', status:'in_progress'},"
    "  {id:'t3', content:'Take desktop and phone screenshots', status:'pending'}];"
    " S.todoStateMeta = {ts: Date.now(), version: 1};"
    " if (typeof window.applyPlanChecklistPreference === 'function')"
    "  window.applyPlanChecklistPreference();"
    " if (typeof window.toggleChecklistPanel === 'function')"
    "  window.toggleChecklistPanel();"
    " return 'ok';})()"
)


def shoot(page, path: Path, width: int, height: int) -> None:
    page.set_viewport_size({"width": width, "height": height})
    page.goto(URL, wait_until="domcontentloaded")
    page.wait_for_timeout(2500)
    page.evaluate(INJECT)
    page.wait_for_timeout(1000)
    page.screenshot(path=str(path))
    print(path, path.stat().st_size)


def main() -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        page = browser.new_page()
        shoot(page, DESKTOP, 1280, 900)
        shoot(page, PHONE, 390, 844)
        browser.close()
    for p in (DESKTOP, PHONE):
        print(p.name, hashlib.sha256(p.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()