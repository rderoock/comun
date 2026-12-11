"""Workshop streaming, access rules, and that nothing is stored."""
import asyncio
import json

import httpx
import pytest

from comun.charter import from_settings
from comun.engines import LocalLLM, workshop_prompt
from test_e2e import KEY, connect, join_code, server, until  # noqa: F401  (server is a fixture)

SECRET = "Texto privado 7731: la asamblea se reúne en la casa de Doña Rosa."


async def run_job(ws, task="translate", text=SECRET, target="en"):
    await ws.send(json.dumps({"action": "workshop", "task": task, "target": target, "text": text}))
    pieces, first = [], await until(ws, lambda m: m["type"] == "workshop")
    if first["state"] != "start":
        return first, ""
    while True:
        m = await until(ws, lambda m: m["type"] == "workshop")
        if m["state"] == "chunk":
            pieces.append(m["text"])
        else:
            return m, "".join(pieces)


def test_workshop_writes_back_and_keeps_nothing(server):
    async def run():
        ws, role = await connect(server["port"], code=await join_code(server["port"]))
        assert role == "participant"
        end, text = await run_job(ws)
        await ws.close()
        return end, text

    end, text = asyncio.run(run())
    assert end["state"] == "done" and "Modo de prueba" in text
    for path in (server["dir"] / "data").rglob("*") if (server["dir"] / "data").exists() else []:
        if path.is_file():
            assert b"7731" not in path.read_bytes(), path


def test_workshop_waits_for_the_meeting_to_end_and_a_meeting_stops_it(server):
    async def run():
        port = server["port"]
        fac, _ = await connect(port, KEY)
        ws, _ = await connect(port, code=await join_code(port))
        # a meeting starting stops a job that is running
        await ws.send(json.dumps({"action": "workshop", "task": "letter", "target": "en", "text": SECRET}))
        await until(ws, lambda m: m["type"] == "workshop" and m["state"] == "start")
        await fac.send(json.dumps({"action": "start"}))
        stopped = await until(ws, lambda m: m["type"] == "workshop" and m["state"] in ("stopped", "done"))
        # and during the meeting the workshop is refused
        refused, _ = await run_job(ws, task="summary")
        await fac.send(json.dumps({"action": "discard"}))
        for w in (fac, ws):
            await w.close()
        return stopped, refused

    stopped, refused = asyncio.run(run())
    assert stopped["state"] == "stopped"
    assert refused["state"] == "refused" and "subtítulos" in refused["es"]


@pytest.mark.parametrize("server", [[("workshop: anyone", "workshop: facilitator")]], indirect=True)
def test_charter_can_keep_the_workshop_to_the_facilitator(server):
    async def run():
        port = server["port"]
        ws, _ = await connect(port, code=await join_code(port))
        refused, _ = await run_job(ws, task="ask", text="¿Qué es el tequio?")
        fac, _ = await connect(port, KEY)
        done, _ = await run_job(fac, task="ask", text="¿Qué es el tequio?")
        for w in (fac, ws):
            await w.close()
        return refused, done

    refused, done = asyncio.run(run())
    assert refused["state"] == "refused" and done["state"] == "done"


def test_prompts_carry_the_groups_words_and_streaming_drops_the_think_block():
    words = from_settings({"words": ["asamblea = assembly", "tequio"]}).words
    assert "asamblea -> assembly" in workshop_prompt("translate", "La asamblea del tequio", "en", words)
    letter = workshop_prompt("letter", "carta sobre el tequio y la asamblea", "en", words)
    assert "tequio" in letter and "assembly" not in letter   # outside translation, words are only kept

    sse = "".join(f"data: {json.dumps({'choices': [{'delta': {'content': c}}]})}\n\n"
                  for c in ["<think>", "\n\n</think>", "\n\nThe ", "assembly ", "meets."]) + "data: [DONE]\n\n"
    llm = LocalLLM("http://127.0.0.1:1", no_think=True)
    llm.client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})))

    async def run():
        return "".join([p async for p in llm.workshop("translate", "La asamblea se reúne.", "en", words)])

    assert asyncio.run(run()) == "The assembly meets."


def test_prompts_need_only_the_standard_library():
    # Taller runs on Tails, where nothing can be installed; it imports comun.prompts on its own.
    import subprocess
    import sys
    code = ("import sys\nfor name in ('yaml', 'httpx', 'fastapi', 'cryptography'):\n    sys.modules[name] = None\n"
            "from comun.prompts import workshop_prompt, ThinkFilter\nprint(workshop_prompt('plain', 'x', 'es')[:7])")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=str(__import__('pathlib').Path(__file__).parents[1]))
    assert out.returncode == 0, out.stderr
    assert out.stdout.startswith("Rewrite")
