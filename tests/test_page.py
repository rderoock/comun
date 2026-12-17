"""The page in a real browser: reloading keeps the person where they were, and the workshop can hold a conversation.

Needs Playwright and a Chrome or Chromium; skips itself where they are missing.
"""
import os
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
CHROME = os.environ.get("COMUN_CHROME") or shutil.which("google-chrome") or shutil.which("chromium") \
    or shutil.which("chromium-browser")
KEY = "page-key"


@pytest.fixture(scope="module")
def demo():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([sys.executable, "-m", "comun", "--demo", "--host", "127.0.0.1", "--port", str(port),
                             "--key", KEY], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env={**os.environ, "COMUN_MOCK_DELAY": "0.05"})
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


def test_reloading_the_facilitator_page_keeps_the_facilitator(demo, browser):
    page = browser.new_page()
    page.goto(f"{demo}/facilitator?key={KEY}")
    page.wait_for_selector("body.facilitator")
    assert "key=" not in page.url          # the key still never stays in the address bar or history
    page.reload()
    page.wait_for_selector("body.facilitator", timeout=10000)
    assert page.locator("#join").is_hidden()


def test_a_new_tab_without_the_link_asks_for_the_code(demo, browser):
    page = browser.new_page()
    page.goto(f"{demo}/")
    page.wait_for_selector("#join:not(.hidden)")


def test_a_key_the_room_no_longer_accepts_falls_back_to_the_code_page(demo, browser):
    page = browser.new_page()
    page.goto(f"{demo}/facilitator?key=an-old-key")
    page.wait_for_selector("#join:not(.hidden)")
    page.reload()
    page.wait_for_selector("#join:not(.hidden)")


def test_ask_keeps_a_conversation_and_clear_all_ends_it(demo, browser):
    page = browser.new_page()
    page.goto(f"{demo}/facilitator?key={KEY}")
    page.wait_for_selector("#workshop:not(.hidden)")
    page.select_option("#workshop-task", "ask")
    assert "hidden" not in page.get_attribute("#workshop-chat", "class")
    assert "hidden" in page.get_attribute("#workshop-result", "class")
    for question in ("¿Qué es un acta?", "¿Y para qué sirve el recibo?"):
        page.fill("#workshop-text", question)
        page.locator("#btn-workshop").click()
        page.wait_for_selector("#workshop-status:has-text('Listo')", timeout=15000)
        assert page.input_value("#workshop-text") == ""
    turns = page.locator("#workshop-chat .turn")
    assert turns.count() == 4
    assert "acta" in turns.nth(0).inner_text() and "Modo de prueba" in turns.nth(1).inner_text()
    page.select_option("#workshop-task", "translate")
    assert page.locator("#workshop-chat").is_hidden() and page.locator("#workshop-result").is_visible()
    page.select_option("#workshop-task", "ask")
    assert page.locator("#workshop-chat .turn").count() == 4
    page.locator("#btn-workshop-clear").click()
    assert page.locator("#workshop-chat .turn").count() == 0


def test_speaker_buttons_label_the_captions(demo, browser):
    page = browser.new_page()
    page.on("dialog", lambda d: d.accept())      # "Discard everything" asks first
    page.goto(f"{demo}/facilitator?key={KEY}")
    page.wait_for_selector("#speaker-pick:not(.hidden)")
    for name in ("María", "Luis"):
        page.fill("#speaker-input", name)
        page.press("#speaker-input", "Enter")
        page.wait_for_selector(f"#speaker-buttons [data-speaker='{name}']")
    assert page.get_attribute("#speaker-buttons [data-speaker='Luis']", "aria-pressed") == "true"
    page.locator("body").click(position={"x": 5, "y": 5})
    page.keyboard.press("1")                      # the number keys pick the first name
    page.wait_for_selector("#speaker-buttons [data-speaker='María'][aria-pressed='true']")
    page.locator("#btn-start").click()
    page.wait_for_selector("#captions .cap .who:has-text('María')", timeout=20000)
    page.locator("#speaker-buttons [data-speaker='Luis']").click()
    page.wait_for_selector("#captions .cap .who:has-text('Luis')", timeout=20000)
    page.locator("#btn-stop").click()
    page.wait_for_selector("#review:not(.hidden)", timeout=20000)
    page.locator("#btn-discard").click()
    page.wait_for_selector("#btn-discard:disabled")      # the meeting is closed before the next test starts


def test_speech_model_download_and_switch_from_the_page(demo, browser):
    page = browser.new_page()
    page.on("dialog", lambda d: d.accept())      # "Discard everything" asks first
    page.goto(f"{demo}/facilitator?key={KEY}")
    page.wait_for_selector("#models-pick:not(.hidden)")
    page.locator("[data-model-get='whisper-turbo']").click()
    page.wait_for_selector("[data-model-use='whisper-turbo']", timeout=15000)
    page.locator("[data-model-use='whisper-turbo']").click()
    page.wait_for_selector(".model:has-text('More accurate'):has-text('In use')", timeout=15000)
    assert page.locator("[data-model-use='whisper-small']").count() == 1
    page.locator("#btn-start").click()
    page.wait_for_selector("#models-pick.hidden", state="attached")      # not while captions run
    page.locator("#btn-stop").click()
    page.wait_for_selector("#review:not(.hidden)", timeout=20000)
    page.locator("#btn-discard").click()
    page.wait_for_selector("#btn-discard:disabled")      # the meeting is closed before the next test starts
