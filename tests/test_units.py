"""Charter and storage rules, tested without a server."""
import datetime as dt
import shutil
import re
from pathlib import Path

import pytest

from comun.charter import CharterError, differences, load_charter, proposed, write_amended
from comun.storage import Storage, Vault, VaultError, rank

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def charter(tmp_path):
    shutil.copy(ROOT / "charter.md", tmp_path / "charter.md")
    return load_charter(tmp_path / "charter.md")


def test_sample_charter_defaults(charter):
    assert (charter.keep_audio, charter.keep_transcript, charter.keep_minutes) == (False, False, True)
    assert (charter.decision, charter.export, charter.ask_records, charter.amendments) == \
        ("consensus", "facilitator", "facilitator", "consensus")
    assert not charter.encrypt and len(charter.version) == 8


def test_amendment_rewrites_file_and_keeps_old(charter, tmp_path):
    new = proposed(charter, {"retention_days": 30, "export": "anyone"})
    keys = {d["key"] for d in differences(charter, new)}
    assert keys == {"keep_minutes", "export"}
    loaded = write_amended(charter, new, tmp_path / "archive")
    assert loaded.retention_days == 30 and loaded.export == "anyone"
    assert loaded.version != charter.version
    assert loaded.text == charter.text                      # the group's own words are untouched
    archived = list((tmp_path / "archive").iterdir())
    assert len(archived) == 1 and charter.version in archived[0].name


@pytest.mark.parametrize("change", [{"encrypt": True}, {"source_language": "en"},
                                    {"retention_days": 0}, {"decision": "dictator"}])
def test_invalid_or_file_only_changes_refused(charter, change):
    with pytest.raises(CharterError):
        proposed(charter, change)


def test_plain_storage_roundtrip_and_expiry(charter, tmp_path):
    st = Storage(tmp_path / "data")
    r = st.save(charter, "2026-12-10-100000", "## Acta\n- Pedir el aviso en español", {"support": 2, "stand_aside": 0, "block": 0}, [], b"")
    assert r["approved"] and r["charter_version"] == charter.version
    assert "Pedir el aviso" in st.read_minutes("2026-12-10-100000")
    assert st.purge_expired(today=dt.date.today()) == []
    assert st.purge_expired(today=dt.date.today() + dt.timedelta(days=91)) == ["2026-12-10-100000"]
    assert st.read_minutes("2026-12-10-100000") is None and not list((tmp_path / "data/minutes").iterdir())


def test_encrypted_storage(charter, tmp_path):
    enc = proposed(charter, {})
    enc = enc.__class__(**{**enc.__dict__, "encrypt": True, "keep_transcript": True})
    data = tmp_path / "data"
    vault = Vault.create(data, "una clave larga")
    st = Storage(data, vault)
    st.save(enc, "2026-12-10-110000", "## Acta\n- Doña Rosa explica el aviso", {"support": 1, "stand_aside": 0, "block": 0},
            [("hola", "hello")], b"")
    sealed = (data / "minutes/2026-12-10-110000.md.enc").read_bytes()
    assert b"Rosa" not in sealed and sealed.startswith(b"CMN1")
    assert b"hola" not in (data / "transcripts/2026-12-10-110000.txt.enc").read_bytes()
    with pytest.raises(VaultError):
        Vault.unlock(data, "clave equivocada")
    locked = Storage(data)                       # started without the passphrase
    with pytest.raises(VaultError):
        locked.read_minutes("2026-12-10-110000")
    assert locked.search("Rosa") == []           # cannot search what it cannot read
    reopened = Storage(data, Vault.unlock(data, "una clave larga"))
    assert "Doña Rosa" in reopened.read_minutes("2026-12-10-110000")
    assert reopened.search("¿Quién explica el aviso?")[0]["id"] == "2026-12-10-110000"
    # expiry still works while locked, because only dates are readable
    assert locked.purge_expired(today=dt.date.today() + dt.timedelta(days=365)) == ["2026-12-10-110000"]
    assert not any((data / "minutes").iterdir()) and not any((data / "transcripts").iterdir())


def test_short_passphrase_refused(tmp_path):
    with pytest.raises(VaultError):
        Vault.create(tmp_path, "corta")


def test_rank_ignores_accents_and_stopwords():
    docs = [("a", "Pedir a la escuela el aviso en español"), ("b", "Comprar café para la próxima reunión")]
    assert [d[0] for d in rank("cafe reunion", docs)] == ["b"]
    assert [d[0] for d in rank("¿Qué pasó con el aviso de la escuela?", docs)] == ["a"]
    assert rank("de la el", docs) == []


def test_a_phone_that_stops_reading_does_not_hold_up_the_room():
    import asyncio
    from comun.server import OUTBOX_LIMIT, Outbox

    class Phone:
        def __init__(self, stuck):
            self.stuck, self.got, self.closed = stuck, [], False

        async def send_json(self, message):
            if self.stuck:
                await asyncio.Event().wait()      # never returns, like a full network buffer
            self.got.append(message)

        async def close(self, code=1000):
            self.closed = True

    async def run():
        stuck, fine = Phone(True), Phone(False)
        a, b = Outbox(stuck), Outbox(fine)
        for i in range(OUTBOX_LIMIT + 5):    # one message at a time, as captions arrive
            a.put({"n": i})
            b.put({"n": i})
            await asyncio.sleep(0)
        await asyncio.sleep(0.05)
        await b.flush()
        return a, stuck, fine

    a, stuck, fine = asyncio.run(run())
    assert len(fine.got) == OUTBOX_LIMIT + 5 and [m["n"] for m in fine.got][:3] == [0, 1, 2]
    assert a.gone and stuck.closed and not stuck.got


def test_a_long_meeting_is_summarized_part_by_part():
    import asyncio
    import json as _json
    import httpx
    from comun.engines import MINUTES_PART_WORDS, LocalLLM, split_transcript

    line = "La asamblea habló del agua del pozo y de quién arregla la bomba esta semana"   # 16 words
    transcript = "\n".join([line] * 400)                                                 # 6,400 words
    parts = split_transcript(transcript, MINUTES_PART_WORDS)
    assert len(parts) == 3 and all(len(p.split()) <= MINUTES_PART_WORDS for p in parts)
    assert "\n".join(parts) == transcript

    calls = []

    def handler(request):
        body = _json.loads(request.content)
        calls.append(body["messages"])
        return httpx.Response(200, json={"choices": [{"message": {"content": f"nota {len(calls)}"}}]})

    llm = LocalLLM("http://127.0.0.1:1")
    llm.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    asyncio.run(llm.minutes(transcript, "es", "en"))
    assert len(calls) == 4                               # three parts, then the minutes
    final_system, final_user = calls[-1][0]["content"], calls[-1][1]["content"]
    assert "notes taken on consecutive parts" in final_system
    assert "[Part 1 of 3]\nnota 1" in final_user and "[Part 3 of 3]\nnota 3" in final_user


def test_captions_catch_up_when_the_computer_falls_behind(tmp_path):
    import asyncio
    from comun.charter import load_charter
    from comun.server import Room
    from comun.storage import Storage

    heard = []

    class SlowModels:
        async def transcribe(self, wav, words=(), language=None):
            heard.append(len(wav) - 44)              # audio bytes, without the WAV header
            await asyncio.sleep(0.2)                  # slower than the room speaks
            return "hola"

        async def translate(self, text, source, target, words=()):
            return "hello"

    chunk = int(16000 * 2 * 0.1)

    async def room_audio(seconds):                   # 5 seconds of speech, arriving every 10 ms
        for _ in range(50):
            await asyncio.sleep(0.01)
            yield b"\x10\x00" * (chunk // 2)

    async def run():
        models = SlowModels()
        room = Room(load_charter(ROOT / "charter.md"), Storage(tmp_path), {"stt": models, "llm": models},
                    room_audio, 0.1, 0.0, "k")
        room.session.status = "live"
        await asyncio.wait_for(room.caption_loop(), 10)
        return room

    room = asyncio.run(run())
    assert sum(heard) == 50 * chunk                  # nothing lost
    assert len(heard) <= 8                           # waiting speech heard together, not one chunk at a time
    assert len(room.session.captions) == len(heard)


def test_the_group_names_its_language_and_the_name_survives_an_amendment(tmp_path):
    text = (ROOT / "charter.md").read_text(encoding="utf-8").replace(
        "source_language: es", "source_language: ood_Latn", 1).replace(
        "names: {}", "names: {ood_Latn: \"O'odham ñi'okĭ\"}", 1)
    (tmp_path / "charter.md").write_text(text, encoding="utf-8")
    charter = load_charter(tmp_path / "charter.md")
    assert charter.language_name("ood_Latn") == {"es": "O'odham ñi'okĭ", "en": "O'odham ñi'okĭ"}
    assert charter.language_name("jmx_Latn")["en"] == "Western Juxtlahuaca Mixtec"   # the standard name
    assert "O'odham ñi'okĭ" in charter.rules()[0]["en"]
    loaded = write_amended(charter, proposed(charter, {"retention_days": 30}), tmp_path / "archive")
    assert loaded.names == (("ood_Latn", "O'odham ñi'okĭ"),) and loaded.retention_days == 30
    with pytest.raises(CharterError):
        proposed(charter, {"names": {}})                     # changed only in the file


def test_every_omnilingual_language_has_a_name():
    from comun.prompts import language_name
    assert language_name("ood_Latn")["en"] == "Tohono O'odham"
    assert language_name("jmx_Latn")["es"] == "mixteco (Western Juxtlahuaca)"


@pytest.mark.parametrize("names", [["ood_Latn"], {"odham": "O'odham"}, {"ood_Latn": ""}, {"ood_Latn": "x" * 61}])
def test_bad_names_are_refused(tmp_path, names):
    from comun.charter import from_settings
    with pytest.raises(CharterError):
        from_settings({"names": names})


def test_no_translation_is_offered_from_a_language_the_text_model_does_not_know(tmp_path):
    import asyncio
    from comun.engines import MockEngines
    from comun.server import Room
    text = (ROOT / "charter.md").read_text(encoding="utf-8").replace(
        "source_language: es", "source_language: ood_Latn", 1).replace("target_language: en", "target_language: none", 1)
    (tmp_path / "charter.md").write_text(text, encoding="utf-8")
    charter = load_charter(tmp_path / "charter.md")

    async def run():
        mock = MockEngines(delay=0)
        room = Room(charter, Storage(tmp_path / "data"), {"stt": mock, "llm": mock}, None, 3, 0.5, "k")
        assert room.language_state()["caption_choices"] == []
        await room.set_languages("ood_Latn", "es")             # refused: it would be invented
        assert room.caption_language == "none"
        await room.set_languages("en", "es")                   # English can be translated
        assert (room.speech_language, room.caption_language) == ("en", "es")
        assert room.language_state()["caption_choices"]
    asyncio.run(run())


def test_parse_ifconfig_skips_loopback_and_link_local():
    from comun.__main__ import parse_ifconfig
    text = """lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384
\tinet 127.0.0.1 netmask 0xff000000
en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet6 fe80::1c%en0 prefixlen 64 scopeid 0x6
\tinet 192.168.8.23 netmask 0xffffff00 broadcast 192.168.8.255
en1: flags=8863<UP> mtu 1500
\tinet 169.254.3.4 netmask 0xffff0000
"""
    assert parse_ifconfig(text) == ["192.168.8.23"]


def test_mac_records_with_ffmpeg_avfoundation(monkeypatch):
    from comun import audio
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    monkeypatch.setattr(audio.shutil, "which", lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None)
    monkeypatch.delenv("COMUN_MIC", raising=False)
    cmd = audio.default_mic_command()
    assert cmd[0] == "ffmpeg" and "avfoundation" in cmd and ":default" in cmd
    assert cmd[-1] == "-"
    monkeypatch.setenv("COMUN_MIC", ":1")
    assert ":1" in audio.default_mic_command()


def test_memory_dir_prefers_dev_shm_on_linux():
    from comun.memdir import memory_dir
    import sys
    if sys.platform.startswith("linux") and __import__("os").path.isdir("/dev/shm"):
        assert memory_dir() == "/dev/shm"


# --- The group's package for Morral ---------------------------------------------------------

def _charter_with(tmp_path, **changes):
    from comun.charter import load_charter
    text = (ROOT / "charter.md").read_text(encoding="utf-8")
    for key, value in changes.items():
        text = re.sub(rf"(?m)^{key}: .*$", f"{key}: {value}", text, count=1)
    path = tmp_path / "charter.md"
    path.write_text(text, encoding="utf-8")
    return load_charter(path)


def test_carry_defaults_to_nothing_and_says_so():
    from comun.charter import load_charter
    charter = load_charter(ROOT / "charter.md")
    assert charter.carry == "nothing" and charter.carried() == set()
    assert any(r["key"] == "carry" and "Nothing" in r["en"] for r in charter.rules())


def test_carrying_minutes_needs_export(tmp_path):
    from comun.charter import CharterError
    with pytest.raises(CharterError, match="export"):
        _charter_with(tmp_path, carry="minutes", export="nobody")


@pytest.mark.skipif(not shutil.which("gpg"), reason="needs gpg")
def test_package_round_trip_keeps_only_what_the_charter_allows(tmp_path):
    import datetime as dt
    from comun import package
    from comun.storage import Storage
    charter = _charter_with(tmp_path, carry="minutes", export="facilitator")
    storage = Storage(tmp_path / "data")
    today = dt.date(2026, 12, 12)
    (storage.minutes_dir).mkdir(parents=True, exist_ok=True)
    for sid, after in (("2026-12-01-100000", "2027-03-01"), ("2026-08-01-100000", "2026-11-01")):
        (storage.minutes_dir / f"{sid}.md").write_text(
            f"---\ncreated: {sid[:10]}\ndelete_after: {after}\n---\n# Asamblea {sid[:10]}\nAcuerdos.\n", encoding="utf-8")
    path, secret, manifest = package.make(charter, storage, tmp_path / "out", today)
    blob = Path(path).read_bytes()
    assert b"Acuerdos" not in blob and len(secret.split("-")) == 6
    files = package.unpack(package.decrypt(blob, secret))
    assert [d["file"] for d in manifest["documents"]] == ["documentos/2026-12-01-100000.md"]
    assert set(files) >= {"manifest.json", "carta.md", "SHA256SUMS", "documentos/2026-12-01-100000.md"}
    assert manifest["documents"][0]["title"] == "Asamblea 2026-12-01"
    assert package.expired(manifest, dt.date(2027, 3, 2)) == ["documentos/2026-12-01-100000.md"]
    kept, gone = package.prune(files, dt.date(2027, 3, 2))
    assert gone and "documentos/2026-12-01-100000.md" not in package.unpack(package.pack(kept))
    with pytest.raises(package.PackageError):
        package.decrypt(blob, "wrong-pass")


def test_package_refuses_tampering():
    from comun import package
    files = {"manifest.json": b'{"format": "comun-paquete/1"}', "carta.md": b"rules"}
    import hashlib
    files["SHA256SUMS"] = "".join(f"{hashlib.sha256(files[p]).hexdigest()}  {p}\n" for p in sorted(files)).encode()
    assert package.unpack(package.pack(files))["carta.md"] == b"rules"
    with pytest.raises(package.PackageError):
        package.unpack(package.pack({**files, "carta.md": b"other rules"}))
    with pytest.raises(package.PackageError):
        package.unpack(package.pack({**files, "extra.txt": b"x"}))


# --- Translation pairs (teaching the text model the group's language) -------------------------

def test_translation_kept_only_with_consent_and_found_by_shared_words(tmp_path):
    storage = Storage(tmp_path / "data")
    wav = b"RIFF0000WAVEfmt "
    storage.save_sample("jmx_Latn", wav, "Ve'e tu'un ñuu", False, translation="La casa de la palabra del pueblo",
                        translation_language="es", teach=True)
    storage.save_sample("jmx_Latn", wav, "Ñuu savi", False, translation="Pueblo de la lluvia",
                        translation_language="es", teach=False)
    storage.save_sample("jmx_Latn", wav, "Tu'un savi", False, translation="Rain words",
                        translation_language="en", teach=True)
    pairs = storage.translation_pairs()
    assert sorted(p["text"] for p in pairs) == ["Tu'un savi", "Ve'e tu'un ñuu"]
    assert all("text" in storage.sample_uses("jmx_Latn", p["id"]) for p in pairs)
    assert storage.translation_examples("ñuu kuu ve'e", "es") == [("Ve'e tu'un ñuu", "La casa de la palabra del pueblo")]
    assert storage.translation_examples("nada que ver", "es") == []
    assert storage.translation_examples("tu'un", "en") == [("Tu'un savi", "Rain words")]


def test_translations_rule_needs_samples_and_examples_reach_the_prompt(tmp_path):
    from comun.prompts import workshop_prompt
    charter = _charter_with(tmp_path, samples="false", translations="true")
    assert charter.translations is False
    prompt = workshop_prompt("translate", "ve'e", "es", (), [("Ve'e tu'un", "Casa de la palabra")])
    assert "Ve'e tu'un\n=> Casa de la palabra" in prompt
    assert "translated these sentences" not in workshop_prompt("translate", "ve'e", "es")
