"""The pages, as people meet them: the demo meeting in a real browser, checked with axe-core.

Needs Playwright, a Chrome or Chromium, and axe-core, so it skips itself where they are missing:
    pip install playwright   (and a browser: `playwright install chromium`, or point COMUN_CHROME at one)
    npm install axe-core     (COMUN_AXE = path to node_modules/axe-core/axe.min.js)
"""
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

sync_api = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parent.parent
AXE = Path(os.environ.get("COMUN_AXE", ROOT / "node_modules" / "axe-core" / "axe.min.js"))
CHROME = os.environ.get("COMUN_CHROME") or shutil.which("google-chrome") or shutil.which("chromium") \
    or shutil.which("chromium-browser")
pytestmark = pytest.mark.skipif(not AXE.exists(), reason="axe-core not installed (set COMUN_AXE)")

KEY = "demo-key"
# Every optional part switched on, so every part gets looked at.
EVERYTHING = [("  ask: facilitator", "  ask: anyone"), ("translations: false", "translations: true"),
              ("carry: nothing", "carry: all"), ("training: false", "training: true")]
TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"]


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    text = (ROOT / "charter.md").read_text(encoding="utf-8")
    for old, new in EVERYTHING:
        assert old in text, old
        text = text.replace(old, new)
    charter = tmp_path_factory.mktemp("charter") / "charter.md"
    charter.write_text(text, encoding="utf-8")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([sys.executable, "-m", "comun", "--demo", "--charter", str(charter), "--host", "127.0.0.1",
                             "--port", str(port), "--key", KEY], cwd=ROOT, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, env={**os.environ, "COMUN_MOCK_DELAY": "0.05"})
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(base + "/healthz", trust_env=False).status_code < 500:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    yield base
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"]) if CHROME else p.chromium.launch(args=["--no-sandbox"])
        yield b
        b.close()


def violations(page):
    page.evaluate(AXE.read_text(encoding="utf-8"))
    found = page.evaluate("tags => axe.run(document, {runOnly: {type: 'tag', values: tags}})", TAGS)["violations"]
    return [f"{v['id']}: {v['help']} {[n['target'] for n in v['nodes'][:3]]}" for v in found]


def phone(browser, locale="es-MX"):
    return browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, locale=locale)


def test_the_demo_meeting_passes_axe_at_every_stage(demo, browser):
    page = phone(browser)
    page.goto(f"{demo}/facilitator?key={KEY}")
    page.wait_for_selector("#demo-banner:not(.hidden)")
    page.locator("#rules-editor summary").click()
    page.locator("#rules-editor .help").first.click()
    seen = {"idle": violations(page)}
    page.locator("#btn-start").click()
    page.wait_for_selector("#captions .cap", timeout=15000)
    seen["running"] = violations(page)
    page.locator("#btn-stop").click()
    page.wait_for_selector("#review:not(.hidden)", timeout=20000)
    seen["review"] = violations(page)
    page.locator('#vote button[data-vote="support"], #review button[data-vote="support"]').first.click()
    page.locator("#btn-finalize").click()
    page.wait_for_selector("#receipt:not(.hidden)", timeout=20000)
    seen["receipt"] = violations(page)
    guest = phone(browser, "en-US")
    guest.goto(f"{demo}/")
    guest.wait_for_selector("#join:not(.hidden)")
    seen["join"] = violations(guest)
    screen = browser.new_page(viewport={"width": 1280, "height": 720})
    screen.goto(f"{demo}/screen")
    screen.wait_for_selector("#screen-code-value")
    seen["screen"] = violations(screen)
    assert {stage: found for stage, found in seen.items() if found} == {}


@pytest.mark.parametrize("locale", ["es-MX", "en-US"])
def test_every_help_circle_opens_by_tap_or_keyboard_and_says_something_short(demo, browser, locale):
    page = phone(browser, locale)
    page.goto(f"{demo}/facilitator?key={KEY}")
    page.wait_for_selector("#demo-banner:not(.hidden)")
    page.locator("#rules-editor summary").click()                       # the closed form's circles are hidden
    circles = page.locator("button.help:visible")
    n = circles.count()
    assert n >= 20
    for i in range(n):
        circle = circles.nth(i)
        assert circle.get_attribute("aria-label").startswith("Ayuda / Help")
        box = circle.bounding_box()
        # the tap area is at least 44px: a touch 20px to either side still lands on the circle
        for dx in (-20, 20):
            hit = page.evaluate("([x, y]) => document.elementFromPoint(x, y)?.closest('button.help')?.getAttribute('aria-controls')",
                                [box["x"] + box["width"] / 2 + dx, box["y"] + box["height"] / 2])
            assert hit in (None, circle.get_attribute("aria-controls")), (i, dx)
        circle.scroll_into_view_if_needed()
        circle.tap()
        note = page.locator(".help-note")
        assert note.count() == 1 and circle.get_attribute("aria-expanded") == "true"
        halves = [t.strip() for t in note.locator("span").all_inner_texts()]
        assert len(halves) == 2 and all(halves)
        for half in halves:
            assert len(half.split()) <= 50, half                            # one or two short sentences
            for sentence in re.split(r"(?<=[.!?])\s+", half):
                assert len(sentence.split()) <= 32, sentence
        circle.focus()
        page.keyboard.press("Escape")
        assert page.locator(".help-note").count() == 0 and circle.get_attribute("aria-expanded") == "false"
        assert page.evaluate("document.activeElement.classList.contains('help')")
        page.keyboard.press("Enter")                                        # the keyboard opens it as well
        assert page.locator(".help-note").count() == 1
        page.mouse.click(5, 5)                                              # a tap anywhere else closes it
        assert page.locator(".help-note").count() == 0


def test_the_demo_says_so_on_every_page_that_shows_the_meeting(demo, browser):
    for path in (f"/facilitator?key={KEY}", "/screen"):
        page = phone(browser)
        page.goto(demo + path)
        page.wait_for_selector("#demo-banner:not(.hidden)")
        assert "inventada" in page.locator("#demo-banner").inner_text()
