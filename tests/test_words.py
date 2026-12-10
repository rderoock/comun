"""Glossary parsing, amendments, and use in prompts and captions."""
import asyncio
import json

import httpx
import pytest

from comun.charter import (CharterError, differences, from_settings, load_charter, proposed, words_in,
                           write_amended)
from comun.engines import LocalLLM, WhisperServer
from test_e2e import KEY, ROOT, amend, connect, server, until  # noqa: F401  (server is a fixture)


def charter_with(words):
    return from_settings({"words": words})


def test_words_are_read_in_both_forms_and_named_in_the_rules():
    c = charter_with(["tequio", "asamblea = assembly", {"Ñuu Savi": ""}, {"faena": "community work"}])
    assert [(w.term, w.translation) for w in c.words] == [
        ("tequio", ""), ("asamblea", "assembly"), ("Ñuu Savi", ""), ("faena", "community work")]
    rule = next(r for r in c.rules() if r["key"] == "words")
    assert "tequio" in rule["es"] and "asamblea (assembly)" in rule["en"]
    many = charter_with([f"palabra{i}" for i in range(20)])
    assert "y 5 más" in next(r for r in many.rules() if r["key"] == "words")["es"]
    assert not any(r["key"] == "words" for r in charter_with([]).rules())


@pytest.mark.parametrize("bad", [["tequio", "Tequio"], "tequio", [["a", "b"]], ["x" * 81]])
def test_bad_word_lists_are_refused(bad):
    with pytest.raises(CharterError):
        charter_with(bad)


def test_matching_ignores_case_and_accents():
    c = charter_with(["Doña Rosa", "asamblea = assembly", "Tlahuitoltepec"])
    assert [w.term for w in words_in(c.words, "La ASAMBLEA de dona rosa")] == ["Doña Rosa", "asamblea"]


def test_a_change_says_which_words_come_and_go():
    old = charter_with(["tequio", "Doña Rosa", "asamblea = assembly"])
    new = proposed(old, {"words": ["tequio", "asamblea = community assembly", "Tlahuitoltepec"]})
    (d,) = differences(old, new)
    assert d["key"] == "words"
    assert d["new"]["es"] == "Se agrega: Tlahuitoltepec. Cambia: asamblea (community assembly). Se quita: Doña Rosa."


def test_words_survive_being_written_to_the_file(tmp_path):
    path = tmp_path / "charter.md"
    path.write_text((ROOT / "charter.md").read_text())
    current = load_charter(path)
    tricky = ["faena: trabajo", "#1 = first", "Ñuu Savi", "Tu'un Savi", "- dash"]
    new = write_amended(current, proposed(current, {"words": tricky}), tmp_path / "archive")
    assert [w.line() for w in new.words] == tricky
    assert new.text == current.text


def test_speech_and_translation_are_told_the_words():
    seen = {}

    def handler(request: httpx.Request):
        if request.url.path == "/inference":
            seen["speech"] = request.content.decode("utf-8", "replace")
            return httpx.Response(200, json={"text": "hola"})
        seen["llm"] = json.loads(request.content)["messages"][0]["content"]
        return httpx.Response(200, json={"choices": [{"message": {"content": "hello"}}]})

    words = charter_with(["Tlahuitoltepec", "asamblea = assembly", "tequio"]).words
    stt = WhisperServer("http://127.0.0.1:1", "es")
    llm = LocalLLM("http://127.0.0.1:1")
    stt.client = llm.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def run():
        await stt.transcribe(b"RIFF", words)
        await llm.translate("Mañana es la asamblea del tequio.", "es", "en", words)

    asyncio.run(run())
    assert 'name="prompt"' in seen["speech"] and "Tlahuitoltepec, asamblea, tequio." in seen["speech"]
    assert "asamblea -> assembly" in seen["llm"] and "tequio" in seen["llm"]
    assert "Tlahuitoltepec" not in seen["llm"]        # only the words in this line


def test_the_group_adds_a_word_and_captions_follow(server):
    port, folder = server["port"], server["dir"]
    diff, st = asyncio.run(amend(port, {"words": ["mixteco = Tu'un Savi"]}, ["support", "support"]))
    assert diff[0]["key"] == "words" and st["charter_notice"]["approved"]
    assert "mixteco = Tu'un Savi" in (folder / "charter.md").read_text()

    async def meeting_line():
        fac, _ = await connect(port, KEY)
        await until(fac, lambda m: m["type"] == "state")
        await fac.send(json.dumps({"action": "start"}))
        m = await until(fac, lambda m: m["type"] == "caption" and "mixteco" in m["src"], timeout=60)
        await fac.send(json.dumps({"action": "discard"}))
        await fac.close()
        return m

    m = asyncio.run(meeting_line())
    assert "Tu'un Savi" in m["tgt"] and "Mixtec" not in m["tgt"]
