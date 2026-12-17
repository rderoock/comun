"""End-to-end meetings and amendments against the server in mock mode."""
import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
import websockets

ROOT = Path(__file__).resolve().parents[1]
KEY = "testkey"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server(tmp_path, request):
    shutil.copy(ROOT / "charter.md", tmp_path / "charter.md")
    edit = getattr(request, "param", None)
    if edit:
        text = (tmp_path / "charter.md").read_text()
        for old, new in edit:
            text = text.replace(old, new)
        (tmp_path / "charter.md").write_text(text)
    port = free_port()
    env = dict(os.environ, COMUN_PASSPHRASE="una clave larga")
    proc = subprocess.Popen([sys.executable, "-m", "comun", "--mock", "--key", KEY, "--port", str(port),
                             "--charter", str(tmp_path / "charter.md"), "--data-dir", str(tmp_path / "data")],
                            cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            httpx.get(f"http://127.0.0.1:{port}/", timeout=0.5)
            break
        except httpx.HTTPError:
            time.sleep(0.1)
    yield {"port": port, "dir": tmp_path}
    proc.terminate()
    proc.wait(5)


async def until(ws, pred, timeout=20):
    async def loop():
        while True:
            m = json.loads(await ws.recv())
            if pred(m):
                return m
    return await asyncio.wait_for(loop(), timeout)


async def connect(port, key="", code=""):
    q = "&".join(x for x in (f"key={key}" if key else "", f"code={code}" if code else "") if x)
    ws = await websockets.connect(f"ws://127.0.0.1:{port}/ws?{q}")
    hello = json.loads(await ws.recv())
    return ws, hello["role"]


async def join_code(port):
    fac, _ = await connect(port, KEY)
    st = await until(fac, lambda m: m["type"] == "state")
    await fac.close()
    return st["join_code"]


async def meeting(port, votes):
    fac, role = await connect(port, KEY)
    assert role == "facilitator"
    code = (await until(fac, lambda m: m["type"] == "state"))["join_code"]
    parts = [(await connect(port, code=code))[0] for _ in votes]
    await fac.send(json.dumps({"action": "start"}))
    for _ in range(2):
        await until(fac, lambda m: m["type"] == "caption")
    await fac.send(json.dumps({"action": "stop"}))
    await until(fac, lambda m: m["type"] == "state" and m["status"] == "reviewing")
    for p, v in zip(parts, votes):
        await p.send(json.dumps({"action": "vote", "vote": v}))
    await until(fac, lambda m: m["type"] == "tally" and sum(m["tally"].values()) == len(votes))
    await fac.send(json.dumps({"action": "finalize"}))
    st = await until(fac, lambda m: m["type"] == "state" and m["status"] == "closed")
    for w in [fac, *parts]:
        await w.close()
    return st


async def amend(port, changes, votes):
    fac, _ = await connect(port, KEY)
    code = (await until(fac, lambda m: m["type"] == "state"))["join_code"]
    parts = [(await connect(port, code=code))[0] for _ in votes]
    await fac.send(json.dumps({"action": "propose", "changes": changes}))
    st = await until(fac, lambda m: m["type"] == "state" and m["amendment"])
    diff = st["amendment"]["diff"]
    for p, v in zip(parts, votes):
        await p.send(json.dumps({"action": "amend_vote", "vote": v}))
    await until(fac, lambda m: m["type"] == "amend_tally" and sum(m["tally"].values()) == len(votes))
    await fac.send(json.dumps({"action": "decide_amendment"}))
    st = await until(fac, lambda m: m["type"] == "state" and m["charter_notice"])
    for w in [fac, *parts]:
        await w.close()
    return diff, st


async def ask(port, question, key=""):
    code = "" if key else await join_code(port)
    ws, _ = await connect(port, key, code)
    await ws.send(json.dumps({"action": "ask", "question": question}))
    m = await until(ws, lambda m: m["type"] == "answer")
    await ws.close()
    return m


def test_meeting_consensus_saves_and_block_does_not(server):
    st = asyncio.run(meeting(server["port"], ["support", "stand_aside"]))
    r = st["receipt"]
    assert r["approved"] and r["charter_version"] == st["charter"]["version"]
    assert st["captions"] == [] and st["minutes"] == ""          # erased from memory
    url = f"http://127.0.0.1:{server['port']}/export/{r['session_id']}"
    assert httpx.get(url).status_code == 403
    assert "Acta" in httpx.get(url + f"?key={KEY}").text
    st = asyncio.run(meeting(server["port"], ["support", "block"]))
    assert not st["receipt"]["approved"]
    assert len(httpx.get(f"http://127.0.0.1:{server['port']}/api/minutes").json()) == 1


def test_group_changes_the_rules(server):
    port, folder = server["port"], server["dir"]
    before = (folder / "charter.md").read_text()
    diff, st = asyncio.run(amend(port, {"export": "anyone", "ask_records": "anyone", "retention_days": 30},
                                 ["support", "support"]))
    assert {d["key"] for d in diff} == {"export", "ask_records", "keep_minutes"}
    assert st["charter_notice"]["approved"] and st["settings"]["export"] == "anyone"
    after = (folder / "charter.md").read_text()
    assert "export: anyone" in after and "retention_days: 30" in after
    assert "# Carta del grupo" in after                               # the group's own words kept
    archived = list((folder / "data/charters").iterdir())
    assert len(archived) == 1 and archived[0].read_text() == before
    # a later meeting runs under the new rules and its receipt says so
    st2 = asyncio.run(meeting(port, ["support"]))
    assert st2["receipt"]["downloadable"] and st2["receipt"]["charter_version"] == st["charter"]["version"]
    assert httpx.get(f"http://127.0.0.1:{port}/export/{st2['receipt']['session_id']}").status_code == 200


def test_a_block_stops_a_rule_change(server):
    port, folder = server["port"], server["dir"]
    before = (folder / "charter.md").read_text()
    _, st = asyncio.run(amend(port, {"keep_audio": True}, ["support", "block"]))
    assert not st["charter_notice"]["approved"]
    assert (folder / "charter.md").read_text() == before
    assert not list((folder / "data/charters").iterdir())


def test_asking_the_minutes_follows_the_charter(server):
    port = server["port"]
    asyncio.run(meeting(port, ["support"]))
    denied = asyncio.run(ask(port, "¿Quién escribe la carta?"))
    assert not denied["ok"]                                          # default: facilitator only
    ok = asyncio.run(ask(port, "¿Quién explica el aviso en mixteco?", KEY))
    assert ok["ok"] and ok["sources"] and "Rosa" in ok["text"] and "[" in ok["text"]
    none = asyncio.run(ask(port, "presupuesto de fútbol", KEY))
    assert none["sources"] == []


@pytest.mark.parametrize("server", [[("encrypt: false", "encrypt: true")]], indirect=True)
def test_encrypted_meeting(server):
    port, folder = server["port"], server["dir"]
    st = asyncio.run(meeting(port, ["support"]))
    sid = st["receipt"]["session_id"]
    assert "cifrada" in " ".join(st["receipt"]["saved"]["es"])
    sealed = folder / f"data/minutes/{sid}.md.enc"
    assert sealed.exists() and b"Rosa" not in sealed.read_bytes()
    assert not (folder / f"data/minutes/{sid}.md").exists()
    assert "Rosa" in httpx.get(f"http://127.0.0.1:{port}/export/{sid}?key={KEY}").text
    assert asyncio.run(ask(port, "¿Quién explica el aviso?", KEY))["sources"]


def test_doctor_runs():
    out = subprocess.run([sys.executable, "-m", "comun", "doctor", "--mock", "--port", str(free_port())],
                         cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert "Charter read" in out.stdout and "Mock mode" in out.stdout


def test_facilitator_picks_the_meeting_language_from_the_charter(server):
    port = server["port"]

    async def run():
        fac, _ = await connect(port, KEY)
        st = await until(fac, lambda m: m["type"] == "state")
        assert [c["code"] for c in st["languages"]["speech_choices"]] == ["es", "en"]
        await fac.send(json.dumps({"action": "set_languages", "speech": "en", "captions": "en"}))
        st = await until(fac, lambda m: m["type"] == "state" and m["languages"]["speech"]["code"] == "en")
        swapped = st["languages"]["captions"]["code"]               # Spanish under English now
        await fac.send(json.dumps({"action": "set_languages", "speech": "fr", "captions": "es"}))
        await fac.send(json.dumps({"action": "set_languages", "speech": "es", "captions": "none"}))
        st = await until(fac, lambda m: m["type"] == "state" and m["languages"]["speech"]["code"] == "es")
        phone, _ = await connect(port, code=await join_code(port))
        await phone.send(json.dumps({"action": "set_languages", "speech": "en", "captions": "es"}))
        await asyncio.sleep(0.5)
        await fac.send(json.dumps({"action": "new_code"}))           # any state update
        last = await until(fac, lambda m: m["type"] == "state")
        for ws in (fac, phone):
            await ws.close()
        return swapped, st["languages"]["captions"], last["languages"]["speech"]["code"]

    swapped, captions, speech = asyncio.run(run())
    assert swapped == "es" and captions is None and speech == "es"   # "fr" refused; phones can't choose


@pytest.mark.skipif(not shutil.which("gpg"), reason="needs gpg")
@pytest.mark.parametrize("server", [[("carry: nothing", "carry: words")]], indirect=True)
def test_package_only_from_this_computer_with_the_key(server):
    from comun import package
    base = f"http://127.0.0.1:{server['port']}"
    assert httpx.post(f"{base}/api/package").status_code == 403
    made = httpx.post(f"{base}/api/package?key={KEY}", timeout=60).json()
    blob = httpx.get(f"{base}/package/{made['name']}?key={KEY}").content
    files = package.unpack(package.decrypt(blob, made["passphrase"]))
    assert "carta.md" in files and httpx.get(f"{base}/package/{made['name']}").status_code == 403


def test_no_package_when_the_charter_carries_nothing(server):
    base = f"http://127.0.0.1:{server['port']}"
    r = httpx.post(f"{base}/api/package?key={KEY}", timeout=60)
    assert r.status_code == 400 and "carried" in r.json()["detail"]


def test_facilitator_labels_who_speaks(server):
    async def run():
        port = server["port"]
        fac, _ = await connect(port, KEY)
        code = (await until(fac, lambda m: m["type"] == "state"))["join_code"]
        part, _ = await connect(port, code=code)
        first = await until(part, lambda m: m["type"] == "state")
        assert first["speakers"] is None                     # only the facilitator sees the list
        await fac.send(json.dumps({"action": "set_speaker", "name": "  Ana   M "}))
        st = await until(fac, lambda m: m["type"] == "state" and m["speakers"]["current"] == "Ana M")
        assert st["speakers"]["names"] == ["Ana M"]
        await fac.send(json.dumps({"action": "start"}))
        cap = await until(part, lambda m: m["type"] == "caption")
        assert cap["who"] == "Ana M"
        await part.send(json.dumps({"action": "set_speaker", "name": "Intruso"}))   # a participant can't
        await fac.send(json.dumps({"action": "set_speaker", "name": "Beto"}))
        cap = await until(part, lambda m: m["type"] == "caption" and m["who"] == "Beto")
        late, _ = await connect(port, code=code)
        state = await until(late, lambda m: m["type"] == "state")
        assert {c["who"] for c in state["captions"]} <= {"Ana M", "Beto"} and "Intruso" not in json.dumps(state)
        await fac.send(json.dumps({"action": "remove_speaker", "name": "Beto"}))
        st = await until(fac, lambda m: m["type"] == "state" and m["speakers"]["current"] == "")
        assert st["speakers"]["names"] == ["Ana M"]       # removing the one in use clears it
        await fac.send(json.dumps({"action": "stop"}))
        await until(fac, lambda m: m["type"] == "state" and m["status"] == "reviewing")
        await fac.send(json.dumps({"action": "discard"}))
        for w in (fac, part, late):
            await w.close()
    asyncio.run(run())


def test_a_saved_transcript_carries_the_labels(server):
    async def run():
        fac, _ = await connect(server["port"], KEY)
        await until(fac, lambda m: m["type"] == "state")
        await fac.send(json.dumps({"action": "set_speaker", "name": "Carmen"}))
        await fac.send(json.dumps({"action": "start"}))
        for _ in range(2):
            await until(fac, lambda m: m["type"] == "caption")
        await fac.send(json.dumps({"action": "stop"}))
        await until(fac, lambda m: m["type"] == "state" and m["status"] == "reviewing")
        await fac.send(json.dumps({"action": "vote", "vote": "support"}))
        await until(fac, lambda m: m["type"] == "tally")
        await fac.send(json.dumps({"action": "finalize"}))
        await until(fac, lambda m: m["type"] == "state" and m["status"] == "closed")
        await fac.close()
    asyncio.run(run())
    files = list((server["dir"] / "data").rglob("transcripts/*.txt*"))
    if files and files[0].suffix == ".txt":
        assert files[0].read_text().startswith("Carmen: ")


def test_facilitator_downloads_and_switches_speech_models(server):
    async def run():
        port = server["port"]
        fac, _ = await connect(port, KEY)
        st = await until(fac, lambda m: m["type"] == "state")
        names = {m["name"]: m for m in st["speech_models"]["models"]}
        assert names["whisper-small"]["active"] and not names["whisper-turbo"]["installed"]
        part, _ = await connect(port, code=st["join_code"])
        assert (await until(part, lambda m: m["type"] == "state"))["speech_models"] is None
        await part.send(json.dumps({"action": "model_download", "name": "whisper-turbo"}))   # not theirs to do
        await fac.send(json.dumps({"action": "model_download", "name": "whisper-turbo"}))
        done = await until(fac, lambda m: m["type"] == "state" and m["speech_models"]["models"][1]["installed"])
        assert done["speech_models"]["working"] is None
        await fac.send(json.dumps({"action": "model_use", "name": "whisper-turbo"}))
        done = await until(fac, lambda m: m["type"] == "state" and m["speech_models"]["models"][1]["active"])
        assert not done["speech_models"]["models"][0]["active"]
        await fac.send(json.dumps({"action": "start"}))
        await until(fac, lambda m: m["type"] == "state" and m["status"] == "live")
        await fac.send(json.dumps({"action": "model_use", "name": "whisper-small"}))    # not while captions run
        await fac.send(json.dumps({"action": "stop"}))
        st = await until(fac, lambda m: m["type"] == "state" and m["status"] == "reviewing")
        assert st["speech_models"]["models"][1]["active"]
        await fac.send(json.dumps({"action": "discard"}))
        await fac.close(); await part.close()
    asyncio.run(run())


def test_discarding_while_the_minutes_are_being_written_stays_discarded(server):
    async def run():
        fac, _ = await connect(server["port"], KEY)
        await until(fac, lambda m: m["type"] == "state")
        await fac.send(json.dumps({"action": "start"}))
        await until(fac, lambda m: m["type"] == "caption")
        await fac.send(json.dumps({"action": "stop"}))
        await until(fac, lambda m: m["type"] == "state" and m["status"] == "drafting")
        await fac.send(json.dumps({"action": "discard"}))
        await until(fac, lambda m: m["type"] == "state" and m["status"] == "closed")
        await asyncio.sleep(3)                  # longer than the mock model takes to write the minutes
        await fac.send(json.dumps({"action": "set_speaker", "name": "x"}))     # any message that brings the state back
        st = await until(fac, lambda m: m["type"] == "state")
        assert st["status"] == "closed" and st["minutes"] == ""
        await fac.close()
    asyncio.run(run())
