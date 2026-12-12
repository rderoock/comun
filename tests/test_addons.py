"""Translation add-ons: on the drive, loaded switched off, compared by speakers, voted in, used by the workshop."""
import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from comun import addons, package
from comun.charter import CharterError, differences, load_charter, proposed, write_amended
from comun.engines import LocalLLM, MockEngines
from comun.launcher import EngineFiles, plan
from comun.storage import Storage, Vault
from test_e2e import KEY, connect, free_port, until

ROOT = Path(__file__).resolve().parents[1]
PASSPHRASE = "una clave larga"
ADDON = "20261212-010000-cd34"
OLDER = "20261210-010000-aa11"
BASE = "Qwen/Qwen3-4B"
PAIRS = [(f"ñuu {i}", f"pueblo {i}") for i in range(12)]


@pytest.fixture
def mixteco(tmp_path):
    shutil.copy(ROOT / "charters" / "mixteco.md", tmp_path / "charter.md")
    return load_charter(tmp_path / "charter.md")


def fill(root: Path, base: str = BASE, ids=(ADDON,), held=6) -> Storage:
    """A drive with a vault, translation pairs, and add-ons trained on most of them."""
    store = Storage(root, Vault.create(root, PASSPHRASE))
    sample_ids = [store.save_sample("jmx_Latn", b"RIFF", said, True, translation=meant, translation_language="es",
                                    teach=True) for said, meant in PAIRS]
    for addon_id in ids:
        report = {"kind": "text", "language": "jmx_Latn", "into": "es", "base": base, "created": "2026-12-12T01:00:00",
                  "trained_on": sample_ids[held:], "held_out": sample_ids[:held],
                  "before": {"chrf": 20.5}, "after": {"chrf": 31.0}}
        folder = store.addons_dir / "jmx_Latn"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{addon_id}.gguf.enc").write_bytes(store.vault.seal(b"GGUF-" + addon_id.encode()))
        (folder / f"{addon_id}.json.enc").write_bytes(store.vault.seal(json.dumps(report).encode()))
    return store


# -- the charter -------------------------------------------------------------------

def test_the_group_votes_on_the_addon_and_the_charter_says_so(mixteco, tmp_path):
    new = proposed(mixteco, {"text_addons": {"jmx_Latn": ADDON}})
    [change] = differences(mixteco, new)
    assert change["key"] == "text_addon:jmx_Latn" and ADDON in change["new"]["en"]
    assert write_amended(mixteco, new, tmp_path / "archive").text_addon("jmx_Latn") == ADDON
    with pytest.raises(CharterError, match="not a model id"):
        proposed(mixteco, {"text_addons": {"jmx_Latn": "../../etc"}})
    with pytest.raises(CharterError, match="not one of the charter's languages"):
        proposed(mixteco, {"text_addons": {"trq_Latn": ADDON}})
    with pytest.raises(CharterError, match="translations: true"):
        proposed(proposed(mixteco, {"text_addons": {"jmx_Latn": ADDON}}), {"translations": False})


def test_add_ons_travel_with_speech_models_only():
    from comun.charter import CARRY
    assert "addons" in CARRY["speech"] and "addons" in CARRY["all"] and "addons" not in CARRY["minutes"]


# -- the drive ---------------------------------------------------------------------

def test_the_drive_lists_what_speakers_said_and_flags_withdrawn_pairs(tmp_path):
    store = fill(tmp_path / "data")
    [a] = store.list_addons()
    assert (a["id"], a["pairs"], a["held_out"], a["withdrawn"], a["rated"]) == (ADDON, 6, 6, 0, {})
    for i, choice in enumerate(["addon", "addon", "base", "same"]):
        store.rate_addon("jmx_Latn", ADDON, f"s{i}:from", choice)
    store.rate_addon("jmx_Latn", ADDON, "s0:from", "neither")             # a sentence counts once
    assert store.list_addons()[0]["rated"] == {"addon": 1, "base": 1, "same": 1, "neither": 1}
    with pytest.raises(ValueError):
        store.rate_addon("jmx_Latn", ADDON, "s9:from", "better")
    trained = store.addon_report("jmx_Latn", ADDON)["trained_on"][0]
    store.delete_sample("jmx_Latn", trained)
    assert store.list_addons()[0]["withdrawn"] == 1


def test_everything_about_an_addon_is_encrypted_and_destroyed_with_the_key(tmp_path):
    store = fill(tmp_path / "data")
    store.rate_addon("jmx_Latn", ADDON, "s0:from", "addon")
    files = list((store.addons_dir / "jmx_Latn").iterdir())
    assert len(files) == 3 and all(f.name.endswith(".enc") for f in files)
    assert store.destroy() >= 3 and not list((store.addons_dir / "jmx_Latn").iterdir())


# -- loading ---------------------------------------------------------------------

def test_only_addons_for_this_text_model_are_loaded_into_ram(mixteco, tmp_path, monkeypatch):
    monkeypatch.setattr(addons, "memory_dir", lambda: str(tmp_path))
    store = fill(tmp_path / "data", ids=(OLDER, ADDON))
    chosen = proposed(mixteco, {"text_addons": {"jmx_Latn": OLDER}})
    said = []
    found = addons.stage(store, chosen, BASE, said.append)
    assert [a.id for a in found] == [OLDER, ADDON]                      # the one in use, then the newest to try
    assert found[0].path.read_bytes() == b"GGUF-" + OLDER.encode()
    assert oct(found[0].path.stat().st_mode & 0o777) == "0o600" and oct(found[0].path.parent.stat().st_mode & 0o777) == "0o700"
    assert addons.stage(store, chosen, "someone/other-model", said.append) == [] and "not loaded" in said[0]
    assert addons.stage(store, chosen, None, lambda *_: None) == []
    off = proposed(mixteco, {"translations": False})
    assert addons.stage(store, off, BASE) == []


def test_llama_server_starts_with_each_addon_switched_off(mixteco, tmp_path):
    model = tmp_path / "model.gguf"
    model.write_bytes(b"GGUF")
    files = EngineFiles(Path("/bin/true"), model, Path("/bin/true"), model, False,
                        True, "x", llm_base=BASE)
    cmd = next(e.cmd for e in plan(mixteco, files, "http://127.0.0.1:1", "http://127.0.0.1:2", False,
                                   "http://127.0.0.1:3", [addons.Addon("jmx_Latn", ADDON, Path("/ram/a.gguf")),
                                                         addons.Addon("jmx_Latn", OLDER, Path("/ram/b.gguf"))])
               if e.name == "llama-server")
    assert cmd[cmd.index("--lora-scaled") + 1] == "/ram/a.gguf:0.0,/ram/b.gguf:0.0"
    assert "--lora-scaled" not in next(e.cmd for e in plan(mixteco, files, "http://127.0.0.1:1", "http://127.0.0.1:2")
                                       if e.name == "llama-server")


def test_a_request_switches_one_addon_on(monkeypatch):
    sent = {}

    class Stream:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        def raise_for_status(self):
            pass

        async def aiter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"hola"}}]}'
            yield "data: [DONE]"

    llm = LocalLLM("http://127.0.0.1:9", no_think=True, addons={ADDON: 1})
    llm.client.stream = lambda method, url, json: (sent.update(body=json), Stream())[1]

    async def run(**kw):
        return "".join([p async for p in llm.workshop("translate", "ñuu", "es", **kw)])

    assert asyncio.run(run(addon=ADDON)) == "hola" and sent["body"]["lora"] == [{"id": 1, "scale": 1.0}]
    asyncio.run(run())
    assert "lora" not in sent["body"]                                    # llama-server keeps it off
    asyncio.run(run(addon="20250101-000000-ffff"))
    assert "lora" not in sent["body"]
    assert sent["body"]["messages"][0]["content"].endswith(" /no_think")


# -- the meeting page and the workshop --------------------------------------------

@pytest.fixture
def room(tmp_path):
    root = tmp_path / "data"
    fill(root)
    shutil.copy(ROOT / "charters" / "mixteco.md", tmp_path / "charter.md")
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "comun", "--mock", "--key", KEY, "--port", str(port),
                             "--charter", str(tmp_path / "charter.md"), "--data-dir", str(root)],
                            cwd=ROOT, env=dict(os.environ, COMUN_PASSPHRASE=PASSPHRASE, COMUN_MOCK_DELAY="0"),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            httpx.get(f"http://127.0.0.1:{port}/", timeout=0.5)
            break
        except httpx.HTTPError:
            time.sleep(0.1)
    yield {"port": port, "base": f"http://127.0.0.1:{port}", "dir": tmp_path}
    proc.terminate()
    proc.wait(5)


def call(room, method, path, **kw):
    return httpx.request(method, f"{room['base']}{path}{'&' if '?' in path else '?'}key={KEY}", trust_env=False, **kw)


def compare_one(room, verdict="a"):
    got = call(room, "POST", f"/api/addons/jmx_Latn/{ADDON}/next").json()
    if got.get("done"):
        return got
    assert {"token", "source", "reference", "a", "b", "left"} <= set(got) and got["a"] != got["b"]
    assert call(room, "POST", f"/api/addons/jmx_Latn/{ADDON}/rate", json={"token": got["token"], "verdict": verdict}).status_code == 200
    return got


def test_speakers_compare_without_knowing_which_is_which_and_the_vote_waits_for_them(room, monkeypatch):
    assert call(room, "GET", "/api/addons").status_code == 200
    assert httpx.get(f"{room['base']}/api/addons?key=wrong", trust_env=False).status_code == 403
    listing = call(room, "GET", "/api/addons").json()
    assert [a["id"] for a in listing["addons"]] == [ADDON] and listing["loaded"] == [ADDON] and listing["need"] == 5

    async def propose():
        ws, _ = await connect(room["port"], KEY)
        await ws.send(json.dumps({"action": "propose", "changes": {"text_addons": {"jmx_Latn": ADDON}}}))
        out = await until(ws, lambda m: m["type"] in ("notice", "state") and (m["type"] == "notice" or m["amendment"]))
        await ws.close()
        return out

    assert "al menos 5 frases" in asyncio.run(propose())["es"]
    import itertools
    import secrets
    flips = itertools.cycle([0, 1])
    monkeypatch.setattr(secrets, "randbelow", lambda n: next(flips))     # a fair coin, made certain
    sides = set()
    for _ in range(5):
        got = compare_one(room, "a")
        sides.add("con complemento" in got["a"])
    assert sides == {True, False}                      # the add-on is sometimes A and sometimes B
    rated = call(room, "GET", "/api/addons").json()["addons"][0]["rated"]
    assert sum(rated.values()) == 5 and set(rated) <= {"addon", "base"}
    assert asyncio.run(propose())["amendment"] is not None
    bad = call(room, "POST", f"/api/addons/jmx_Latn/{ADDON}/rate", json={"token": "nope", "verdict": "a"})
    assert bad.status_code == 400


def test_every_held_out_sentence_is_compared_once_in_each_direction(room):
    seen = []
    while True:
        got = compare_one(room, "same")
        if got.get("done"):
            break
        seen.append(got["source"])
    assert len(seen) == 12 and len(set(seen)) == 12     # 6 held out, both ways
    assert call(room, "GET", "/api/addons").json()["addons"][0]["rated"] == {"same": 12}


def test_the_workshop_uses_the_addon_only_once_the_group_chose_it_and_only_for_that_language(room):
    async def run(task, source, target):
        ws, _ = await connect(room["port"], KEY)
        await ws.send(json.dumps({"action": "workshop", "task": task, "source": source, "target": target, "text": "ñuu"}))
        pieces = []
        while True:
            m = await until(ws, lambda m: m["type"] == "workshop")
            if m["state"] == "chunk":
                pieces.append(m["text"])
            elif m["state"] in ("done", "refused"):
                await ws.close()
                return m["state"], "".join(pieces)

    assert asyncio.run(run("translate", "jmx_Latn", "es"))[1].count("complemento") == 0     # not voted in yet
    assert asyncio.run(run("translate", "", "jmx_Latn"))[0] == "refused"                    # Mixtec as a target needs it
    for _ in range(5):
        compare_one(room)

    async def vote():
        fac, _ = await connect(room["port"], KEY)
        await fac.send(json.dumps({"action": "propose", "changes": {"text_addons": {"jmx_Latn": ADDON}}}))
        await until(fac, lambda m: m["type"] == "state" and m["amendment"])
        await fac.send(json.dumps({"action": "amend_vote", "vote": "support"}))
        await fac.send(json.dumps({"action": "decide_amendment"}))
        state = await until(fac, lambda m: m["type"] == "state" and not m["amendment"] and m["addons"])
        await fac.close()
        return state

    state = asyncio.run(vote())
    assert [a["code"] for a in state["addons"]] == ["jmx_Latn"]
    assert "con complemento" in asyncio.run(run("translate", "jmx_Latn", "es"))[1]
    assert "con complemento" in asyncio.run(run("translate", "", "jmx_Latn"))[1]
    assert "con complemento" not in asyncio.run(run("translate", "", "en"))[1]              # other languages: off
    assert "con complemento" not in asyncio.run(run("summary", "jmx_Latn", "en"))[1]        # other tasks: off


def test_the_package_carries_the_chosen_addon(mixteco, tmp_path):
    store = fill(tmp_path / "data")
    charter = proposed(proposed(mixteco, {"text_addons": {"jmx_Latn": ADDON}}), {"carry": "speech"})
    files = package.contents(charter, store)
    manifest = json.loads(files["manifest.json"])
    [entry] = manifest["addons"]
    assert entry["id"] == ADDON and entry["base"] == BASE and entry["into"] == "es"
    assert files[entry["file"]] == b"GGUF-" + ADDON.encode()
    plain = package.contents(proposed(charter, {"carry": "words"}), store)
    assert json.loads(plain["manifest.json"])["addons"] == [] and not any(p.startswith("complementos/") for p in plain)


def test_two_saves_in_one_second_never_share_an_id(tmp_path, monkeypatch):
    import datetime
    import types

    import comun.storage as st
    frozen = datetime.datetime(2026, 12, 12, 1, 2, 3, tzinfo=datetime.timezone.utc)
    clock = type("Clock", (datetime.datetime,), {"now": classmethod(lambda cls, tz=None: frozen)})
    monkeypatch.setattr(st, "dt", types.SimpleNamespace(datetime=clock, timezone=datetime.timezone,
                                                        timedelta=datetime.timedelta, date=datetime.date))
    ids = iter(["aaaa", "aaaa", "bbbb"])
    monkeypatch.setattr(st.secrets, "token_hex", lambda n=0: next(ids))
    store = st.Storage(tmp_path, None)
    first = store.save_sample("es", b"RIFF", "uno", False)
    second = store.save_sample("es", b"RIFF", "dos", False)
    assert first == "20261212-010203-aaaa" and second == "20261212-010203-bbbb"
    assert store.read_sample("es", first)[1].strip() == "uno"
