"""Snímky do README z bežiacej apky v demo režime (cez nainštalovaný Edge)."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from micwatch.controller import Controller  # noqa: E402
from micwatch.server import Server  # noqa: E402


def main() -> None:
    from playwright.sync_api import sync_playwright

    target = ROOT / "docs" / "screenshots"
    target.mkdir(parents=True, exist_ok=True)
    controller = Controller(Path(tempfile.mkdtemp()), demo=True)
    server = Server(controller)
    controller.start()
    server.start()

    states = "[...document.querySelectorAll('.channel .state')].map((e) => e.textContent)"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL", "msedge"))
        page = browser.new_page(viewport={"width": 1280, "height": 800}, bypass_csp=True)  # čakacie podmienky potrebujú eval

        def shot(name: str) -> None:
            page.screenshot(path=str(target / f"{name}.png"))

        def tab(view: str) -> None:
            page.click(f"nav [data-view={view}]")
            page.wait_for_timeout(1500)

        page.goto(server.url)
        page.wait_for_selector(".channel")
        tab("ringout")
        page.click("#ringout-toggle")
        tab("mics")
        page.wait_for_function(f"['Píska','Výpadok','Brum','Praská'].every((s) => {states}.includes(s))", timeout=90000)
        shot("hlavna-obrazovka")
        tab("ringout")
        shot("ring-out")
        tab("loop")
        page.click("#loop-start")
        page.wait_for_function("() => !state.loop.running && state.loop.results.length === 4", timeout=120000)
        page.evaluate("document.querySelector('#loop-results article:nth-of-type(2)').scrollIntoView()")
        page.wait_for_timeout(500)
        shot("slucka")
        tab("events")
        shot("udalosti")
        tab("settings")
        page.wait_for_timeout(3000)
        shot("nastavenia")
        tab("mics")
        page.wait_for_function(f"{states}.every((s) => s === 'V poriadku')", timeout=90000)
        page.locator(".channel .test").nth(3).click()
        page.wait_for_function(f"{states}[3] === 'Hovor'", timeout=30000)
        page.wait_for_timeout(2500)
        shot("test-mikrofonu")
        browser.close()
    controller.stop()


if __name__ == "__main__":
    main()
