"""Downloading and switching speech models."""
import asyncio
import hashlib
import json

import httpx
import pytest

from comun.speechmodels import Entry, ModelError, SpeechModels, catalog, persist_in_engines_json

BODY = b"model-bytes" * 1000
GOOD = hashlib.sha256(BODY).hexdigest()


def manager(tmp_path, sha=GOOD, handler=None, **kw):
    entries = [Entry("whisper-small", "small.bin", "https://example.org/small.bin", "-"),
               Entry("whisper-turbo", "turbo.bin", "https://example.org/turbo.bin", sha)]
    (tmp_path / "small.bin").write_bytes(b"x")
    calls = []
    transport = httpx.MockTransport(handler or (lambda request: httpx.Response(200, content=BODY)))
    sm = SpeechModels(tmp_path, "small.bin", calls.append, entries=entries, transport=transport, **kw)
    return sm, calls


def test_the_catalog_lists_the_whisper_models_of_the_installer():
    names = [e.name for e in catalog()]
    assert "whisper-small" in names and "whisper-turbo" in names and all(e.url.startswith("https://") for e in catalog())


def test_download_checks_the_pinned_fingerprint_and_installs(tmp_path):
    sm, _ = manager(tmp_path)
    seen = []

    async def progress():
        seen.append(sm.working["percent"])
    asyncio.run(sm.download("whisper-turbo", progress))
    assert (tmp_path / "turbo.bin").read_bytes() == BODY and not list(tmp_path.glob("*.part"))
    assert seen and sm.working is None
    assert f"{GOOD}  turbo.bin" in (tmp_path / "SHA256SUMS").read_text()
    assert [m["installed"] for m in sm.state()["models"]] == [True, True]


def test_a_wrong_fingerprint_deletes_the_file(tmp_path):
    sm, _ = manager(tmp_path, sha="0" * 64)
    with pytest.raises(ModelError):
        asyncio.run(sm.download("whisper-turbo"))
    assert not (tmp_path / "turbo.bin").exists() and not list(tmp_path.glob("*.part"))
    assert "fingerprint" in sm.state()["message"]["en"]


def test_an_unpinned_model_is_held_to_the_fingerprint_the_first_copy_left(tmp_path):
    sm, _ = manager(tmp_path, sha="-")
    asyncio.run(sm.download("whisper-turbo"))
    (tmp_path / "turbo.bin").unlink()
    sm.transport = httpx.MockTransport(lambda request: httpx.Response(200, content=BODY + b"tampered"))
    with pytest.raises(ModelError):
        asyncio.run(sm.download("whisper-turbo"))
    assert not (tmp_path / "turbo.bin").exists()


def test_no_internet_says_so_and_leaves_nothing(tmp_path):
    def down(request):
        raise httpx.ConnectError("no route")
    sm, _ = manager(tmp_path, handler=down)
    with pytest.raises(ModelError):
        asyncio.run(sm.download("whisper-turbo"))
    assert "internet" in sm.state()["message"]["en"] and sm.working is None and not list(tmp_path.glob("turbo*"))


def test_a_redirect_to_plain_http_is_refused(tmp_path):
    def handler(request):
        if request.url.scheme == "https":
            return httpx.Response(302, headers={"location": "http://example.org/turbo.bin"})
        return httpx.Response(200, content=BODY)
    sm, _ = manager(tmp_path, handler=handler)
    with pytest.raises(ModelError):
        asyncio.run(sm.download("whisper-turbo"))
    assert not (tmp_path / "turbo.bin").exists()


def test_only_models_on_the_list_and_only_when_allowed(tmp_path):
    sm, _ = manager(tmp_path)
    with pytest.raises(ModelError):
        asyncio.run(sm.download("evil-model"))
    off, _ = manager(tmp_path, can_download=False, why_not_es="no", why_not_en="no")
    with pytest.raises(ModelError):
        asyncio.run(off.download("whisper-turbo"))
    assert off.state()["can_download"] is False and not (tmp_path / "turbo.bin").exists()


def test_switching_restarts_the_engine_and_remembers_the_choice(tmp_path):
    kept = []
    sm, calls = manager(tmp_path, persist=None)
    sm._persist = kept.append
    with pytest.raises(ModelError):                       # not downloaded yet
        asyncio.run(sm.switch("whisper-turbo"))
    asyncio.run(sm.download("whisper-turbo"))
    asyncio.run(sm.switch("whisper-turbo"))
    assert calls == [tmp_path / "turbo.bin"] and kept == ["turbo.bin"]
    assert [m["active"] for m in sm.state()["models"]] == [False, True]


def test_a_model_that_will_not_start_goes_back_to_the_old_one(tmp_path):
    sm, _ = manager(tmp_path)
    asyncio.run(sm.download("whisper-turbo"))
    ran = []

    def restart(path):
        ran.append(path.name)
        if path.name == "turbo.bin":
            raise RuntimeError("out of memory")
    sm._restart = restart
    with pytest.raises(ModelError):
        asyncio.run(sm.switch("whisper-turbo"))
    assert ran == ["turbo.bin", "small.bin"] and sm.active == "small.bin" and sm.working is None


def test_the_choice_is_written_into_engines_json(tmp_path):
    path = tmp_path / "engines.json"
    path.write_text(json.dumps({"whisper_model": "models/ggml-small.bin", "no_think": True}))
    persist_in_engines_json(path)("ggml-large-v3-turbo-q5_0.bin")
    assert json.loads(path.read_text()) == {"whisper_model": "models/ggml-large-v3-turbo-q5_0.bin", "no_think": True}
