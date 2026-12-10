"""Omnilingual adapter, langtest, and captions without translation."""
import asyncio
import io
import shutil
import threading
import time
import wave

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from comun import langtest, omni_server
from comun.charter import load_charter
from test_e2e import KEY, ROOT, free_port, meeting


def wav(seconds=1.0, rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x10\x00" * int(rate * seconds))
    return buf.getvalue()


def test_names_and_mixtec_charter():
    c = load_charter(ROOT / "charters/mixteco.md")
    assert c.source_language == "jmx_Latn" and c.target_language == "none" and not c.drafts_minutes
    assert "Western Juxtlahuaca Mixtec" in c.rules()[0]["en"] and "sin traducción" in c.rules()[0]["es"]
    assert "jmx_Latn" in omni_server.NAMES and "trc_Latn" in omni_server.NAMES


def test_omni_adapter_speaks_whisper_server():
    seen = []

    def fake(data, lang):
        seen.append((len(data), lang))
        return " ñaa kúu  "
    client = TestClient(omni_server.create_app(fake, "jmx_Latn"))
    assert client.get("/").json()["name"] == "Western Juxtlahuaca Mixtec"
    r = client.post("/inference", files={"file": ("a.wav", wav(), "audio/wav")}, data={"language": "es"})
    assert r.json() == {"text": "ñaa kúu"} and seen[-1][1] == "jmx_Latn"     # Común's "es" is ignored
    client.post("/inference", files={"file": ("a.wav", wav(), "audio/wav")}, data={"language": "trc_Latn"})
    assert seen[-1][1] == "trc_Latn"                                          # a full code wins
    client.post("/inference", files={"file": ("a.wav", wav(60), "audio/wav")})
    with wave.open(io.BytesIO(omni_server.trim_wav(wav(60)))) as w:
        assert w.getnframes() / w.getframerate() <= 40                        # long pieces are cut to the limit
    assert client.post("/inference", files={"file": ("a.txt", b"hola", "text/plain")}).status_code == 400


def test_error_rate_math():
    assert langtest.edits("kitten", "sitting") == 3
    assert langtest.cer("Ñuu Savi", "ñuu savi") == (0, 8)
    e, n = langtest.cer("tá'án", "ta'an", marks=True)
    assert e == 2
    assert langtest.cer("tá'án", "ta'an", marks=False)[0] == 0


def test_community_test_kit(tmp_path):
    replies = iter(["kúu ñaa", "ñaa kuu"])      # clips run in name order: dos.wav, then uno.wav

    def fake(data, lang):
        return next(replies)
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(omni_server.create_app(fake, "jmx_Latn"), port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(50):
        try:
            httpx.get(f"http://127.0.0.1:{port}/", trust_env=False)
            break
        except httpx.HTTPError:
            time.sleep(0.1)
    (tmp_path / "dos.wav").write_bytes(wav())
    (tmp_path / "dos.txt").write_text("kúu ñaa")
    (tmp_path / "uno.wav").write_bytes(wav())
    (tmp_path / "uno.txt").write_text("ñaa kúu")
    langtest.main([str(tmp_path), "--url", f"http://127.0.0.1:{port}"])
    import csv
    with (tmp_path / "results.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert [r["clip"] for r in rows] == ["dos.wav", "uno.wav"]
    by = {r["clip"]: r for r in rows}
    assert by["uno.wav"]["heard"] == "ñaa kuu" and int(by["uno.wav"]["errors"]) == 1          # a missing tone mark
    assert int(by["uno.wav"]["errors_no_marks"]) == 0
    total, loose = langtest.report([{k: int(v) if v.isdigit() else v for k, v in r.items()} for r in rows])
    assert 0 < total < 0.5 and loose <= total
    server.should_exit = True


@pytest.fixture
def mixtec_server(tmp_path):
    import os
    import subprocess
    import sys
    shutil.copy(ROOT / "charters/mixteco.md", tmp_path / "charter.md")
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "comun", "--mock", "--key", KEY, "--port", str(port),
                             "--charter", str(tmp_path / "charter.md"), "--data-dir", str(tmp_path / "data")],
                            cwd=ROOT, env=dict(os.environ), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            httpx.get(f"http://127.0.0.1:{port}/", timeout=0.5)
            break
        except httpx.HTTPError:
            time.sleep(0.1)
    yield port
    proc.terminate()
    proc.wait(5)


def test_captions_without_translation_and_minutes_by_people(mixtec_server):
    import json
    import websockets
    from test_e2e import connect, until

    async def run():
        fac, _ = await connect(mixtec_server, KEY)
        st = await until(fac, lambda m: m["type"] == "state")
        assert "Western Juxtlahuaca" in st["charter"]["rules"][0]["en"]
        await fac.send(json.dumps({"action": "start"}))
        cap = await until(fac, lambda m: m["type"] == "caption")
        assert cap["src"] and cap["tgt"] == ""                       # no machine translation
        await fac.send(json.dumps({"action": "stop"}))
        st = await until(fac, lambda m: m["type"] == "state" and m["status"] == "reviewing")
        assert "facilitator writes them here" in st["minutes"]        # people write the minutes
        await fac.close()
    asyncio.run(run())
