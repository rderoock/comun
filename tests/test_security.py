"""Join codes, access control, emergency actions, memory-only mode, TLS, headers."""
import asyncio
import json
import os
import shutil
import ssl
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
import websockets

from test_e2e import KEY, ROOT, connect, free_port, meeting, until


def lan_address():
    out = subprocess.run(["hostname", "-I"], capture_output=True, text=True).stdout.split()
    return next((a for a in out if "." in a and not a.startswith("127.")), None)


@pytest.fixture
def start(tmp_path):
    procs = []

    def _start(edits=(), https=False):
        folder = tmp_path / f"run{len(procs)}"
        folder.mkdir()
        text = (ROOT / "charter.md").read_text()
        for old, new in edits:
            assert old in text, old
            text = text.replace(old, new)
        (folder / "charter.md").write_text(text)
        port = free_port()
        env = dict(os.environ, COMUN_PASSPHRASE="una clave larga")
        proc = subprocess.Popen([sys.executable, "-m", "comun", "--mock", "--key", KEY, "--port", str(port),
                                 "--charter", str(folder / "charter.md"), "--data-dir", str(folder / "data")],
                                cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        procs.append(proc)
        scheme = "https" if https else "http"
        for _ in range(100):
            try:
                httpx.get(f"{scheme}://127.0.0.1:{port}/", timeout=0.5, verify=False)
                break
            except httpx.HTTPError:
                time.sleep(0.1)
        return {"port": port, "dir": folder, "proc": proc, "scheme": scheme}

    yield _start
    for proc in procs:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(5)


async def raw(url, ssl_ctx=None):
    ws = await websockets.connect(url, ssl=ssl_ctx, proxy=None)
    first = json.loads(await ws.recv())
    return ws, first


def test_join_code_required_and_rate_limited(start):
    s = start()
    port = s["port"]

    async def run():
        fac, _ = await connect(port, KEY)
        code = (await until(fac, lambda m: m["type"] == "state"))["join_code"]
        assert len(code) == 6
        _, first = await raw(f"ws://127.0.0.1:{port}/ws")
        assert first == {"type": "need_code", "wrong": False}
        wrong = "000000" if code != "000000" else "111111"
        _, first = await raw(f"ws://127.0.0.1:{port}/ws?code={wrong}")
        assert first["type"] == "need_code" and first["wrong"]
        ws, first = await raw(f"ws://127.0.0.1:{port}/ws?code={code}")
        assert first["type"] == "hello" and first["role"] == "participant"
        st = await until(ws, lambda m: m["type"] == "state")
        assert st["join_code"] == ""                      # participants are not sent the code
        await ws.close()
        for _ in range(8):
            await raw(f"ws://127.0.0.1:{port}/ws?code={wrong}")
        _, first = await raw(f"ws://127.0.0.1:{port}/ws?code={code}")
        assert first == {"type": "need_code", "blocked": True}   # even the right code, after too many tries
        await fac.close()
    asyncio.run(run())


def test_facilitator_and_screen_only_from_this_computer(start):
    addr = lan_address()
    if not addr:
        pytest.skip("no network address to test from")
    s = start([("facilitator_from_phone: true", "facilitator_from_phone: false")])
    port = s["port"]

    async def run():
        code = None
        fac, role = await connect(port, KEY)
        assert role == "facilitator"                      # from this computer
        code = (await until(fac, lambda m: m["type"] == "state"))["join_code"]
        ws, first = await raw(f"ws://{addr}:{port}/ws?key={KEY}&code={code}")
        notes = [first]
        while first["type"] != "hello":
            first = json.loads(await ws.recv())
            notes.append(first)
        assert first["role"] == "participant"            # the key alone is not enough from a phone
        assert any(n["type"] == "notice" for n in notes)
        scr, first = await raw(f"ws://127.0.0.1:{port}/ws?view=screen")
        assert first["role"] == "screen"
        st = await until(scr, lambda m: m["type"] == "state")
        assert st["join_code"] == code
        far, first = await raw(f"ws://{addr}:{port}/ws?view=screen&code={code}")
        assert first["role"] == "participant"
        for w in (fac, ws, scr, far):
            await w.close()
    asyncio.run(run())
    assert httpx.get(f"http://127.0.0.1:{port}/screen", trust_env=False).status_code == 200
    assert httpx.get(f"http://{addr}:{port}/screen", trust_env=False).status_code == 403


def test_forget_now(start):
    s = start([("encrypt: false", "encrypt: true")])
    port = s["port"]
    st = asyncio.run(meeting(port, ["support"]))
    sid = st["receipt"]["session_id"]
    assert httpx.get(f"http://127.0.0.1:{port}/export/{sid}?key={KEY}").status_code == 200

    async def run():
        fac, _ = await connect(port, KEY)
        code = (await until(fac, lambda m: m["type"] == "state"))["join_code"]
        part, _ = await connect(port, code=code)
        await fac.send(json.dumps({"action": "start"}))
        await until(fac, lambda m: m["type"] == "caption")
        await fac.send(json.dumps({"action": "forget_now"}))
        gone = await until(part, lambda m: m["type"] == "gone")
        assert gone["en"]
        with pytest.raises(websockets.ConnectionClosed):
            await asyncio.wait_for(part.recv(), 5)        # the phone was sent away
        st = await until(fac, lambda m: m["type"] == "state" and m["locked"])
        assert st["captions"] == [] and st["status"] == "idle"
        assert st["join_code"] != code                    # a new code, so old guests cannot rejoin
        await fac.send(json.dumps({"action": "start"}))   # refused until a restart
        await asyncio.sleep(1)
        await fac.close()
        fac, _ = await connect(port, KEY)
        st = await until(fac, lambda m: m["type"] == "state")
        assert st["status"] == "idle" and st["locked"]
        await fac.close()
    asyncio.run(run())
    assert httpx.get(f"http://127.0.0.1:{port}/export/{sid}?key={KEY}").status_code == 423   # key forgotten
    assert (s["dir"] / f"data/minutes/{sid}.md.enc").exists()                                 # but not destroyed


def test_destroy_key(start):
    s = start([("encrypt: false", "encrypt: true"), ("destroy_key: false", "destroy_key: true")])
    port, data = s["port"], s["dir"] / "data"
    asyncio.run(meeting(port, ["support"]))
    assert (data / ".vault.json").exists() and any((data / "minutes").iterdir())

    async def run():
        fac, _ = await connect(port, KEY)
        await fac.send(json.dumps({"action": "destroy_key", "confirm": "yes"}))
        n = await until(fac, lambda m: m["type"] == "notice")
        assert "DESTRUIR" in n["es"]
        assert (data / ".vault.json").exists()            # nothing happened without the word
        await fac.send(json.dumps({"action": "destroy_key", "confirm": "destruir"}))
        n = await until(fac, lambda m: m["type"] == "notice" and "Files deleted" in m["en"])
        await fac.close()
    asyncio.run(run())
    assert not (data / ".vault.json").exists()
    assert not any((data / "minutes").iterdir())


def test_destroy_refused_when_charter_does_not_allow(start):
    s = start([("encrypt: false", "encrypt: true")])
    port, data = s["port"], s["dir"] / "data"
    asyncio.run(meeting(port, ["support"]))

    async def run():
        fac, _ = await connect(port, KEY)
        await fac.send(json.dumps({"action": "destroy_key", "confirm": "DESTRUIR"}))
        n = await until(fac, lambda m: m["type"] == "notice")
        assert "does not allow" in n["en"]
        await fac.close()
    asyncio.run(run())
    assert (data / ".vault.json").exists()


def test_memory_only_writes_nothing_to_the_data_folder(start):
    s = start([("memory_only: false", "memory_only: true")])
    st = asyncio.run(meeting(s["port"], ["support"]))
    saved = st["receipt"]["files"][0]
    assert "/dev/shm/comun-" in saved or "/tmp/comun-" in saved or "/Volumes/ComunMem" in saved
    assert not (s["dir"] / "data").exists()
    folder = saved.split("/minutes/")[0]
    sealed = next(Path(folder, "minutes").glob("*.md.enc"))
    assert b"Rosa" not in sealed.read_bytes()             # even in memory, encrypted
    s["proc"].terminate()
    s["proc"].wait(10)
    assert not Path(folder).exists()                      # gone when the program stops


def test_https_and_fingerprint(start):
    s = start([("https: false", "https: true")], https=True)
    port = s["port"]
    r = httpx.get(f"https://127.0.0.1:{port}/", verify=False)
    assert r.status_code == 200 and r.headers["Strict-Transport-Security"]
    with pytest.raises(httpx.HTTPError):
        httpx.get(f"http://127.0.0.1:{port}/", timeout=2)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    async def run():
        ws, first = await raw(f"wss://127.0.0.1:{port}/ws?key={KEY}", ctx)
        assert first["role"] == "facilitator"
        st = await until(ws, lambda m: m["type"] == "state")
        await ws.close()
        return st["fingerprint"]
    fp = asyncio.run(run())
    from comun.tls import fingerprint
    assert fp == fingerprint(s["dir"] / "data/tls/cert.pem") and fp.count(":") == 31


def test_security_headers_and_no_access_log(start):
    s = start()
    r = httpx.get(f"http://127.0.0.1:{s['port']}/")
    for h in ("Content-Security-Policy", "Cache-Control", "Referrer-Policy", "X-Frame-Options"):
        assert h in r.headers
    assert r.headers["Cache-Control"] == "no-store" and "server" not in r.headers
    s["proc"].terminate()
    out = s["proc"].communicate(timeout=10)[0]
    assert "GET /" not in out and "HTTP/1.1" not in out          # no request lines, no phone addresses


def test_auto_lock_after_idle(start):
    s = start([("auto_lock_minutes: 0 ", "auto_lock_minutes: 0.03")])

    async def run():
        fac, _ = await connect(s["port"], KEY)
        st = await until(fac, lambda m: m["type"] == "state" and m["locked"], timeout=15)
        await fac.close()
        return st
    assert asyncio.run(run())["locked"]


def test_other_websites_and_hostnames_are_refused(start):
    s = start()
    port = s["port"]
    r = httpx.get(f"http://127.0.0.1:{port}/", headers={"Host": "evil.example"}, trust_env=False)
    assert r.status_code == 421                                  # DNS rebinding
    csp = httpx.get(f"http://127.0.0.1:{port}/", trust_env=False).headers["Content-Security-Policy"]
    assert f"ws://127.0.0.1:{port}" in csp and "ws: " not in csp

    async def run():
        with pytest.raises(websockets.exceptions.InvalidStatus):  # a page from another site
            await websockets.connect(f"ws://127.0.0.1:{port}/ws?view=screen", origin="http://evil.example",
                                     proxy=None)
        ws, role = await connect(port, KEY)                       # no Origin: not a browser, allowed
        await ws.close()
        return role

    assert asyncio.run(run()) == "facilitator"


def test_charter_and_minutes_need_the_code_from_other_devices(start):
    addr = lan_address()
    if not addr:
        pytest.skip("no network address to test from")
    s = start()
    port = s["port"]
    base = f"http://{addr}:{port}"
    assert httpx.get(f"{base}/charter", trust_env=False).status_code == 403
    assert httpx.get(f"{base}/api/minutes", trust_env=False).status_code == 403
    assert httpx.get(f"{base}/charter?key={KEY}", trust_env=False).status_code == 200
    assert httpx.get(f"http://127.0.0.1:{port}/charter", trust_env=False).status_code == 200   # this computer

    async def code():
        fac, _ = await connect(port, KEY)
        st = await until(fac, lambda m: m["type"] == "state")
        await fac.close()
        return st["join_code"]

    assert httpx.get(f"{base}/charter?code={asyncio.run(code())}", trust_env=False).status_code == 200
