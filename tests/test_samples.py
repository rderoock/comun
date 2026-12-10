"""Language samples: saved with consent, encrypted like minutes, scored against the speech model."""
import base64
import io
import math
import socket
import struct
import wave

import httpx
import pytest

from comun.storage import Storage, Vault
from test_e2e import KEY, server  # noqa: F401  (server is a fixture)


def tone(seconds=1.0, rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 8))) for i in range(int(seconds * rate))))
    return buf.getvalue()


def post(base, key=KEY, **fields):
    sent = {"language": "es", "text": "hola a todos", "consent": "yes",
            "audio": base64.b64encode(tone()).decode(), **fields}
    return httpx.post(f"{base}/api/samples?key={key}", json=sent, trust_env=False)


def test_samples_are_saved_scored_and_deleted(server):
    base = f"http://127.0.0.1:{server['port']}"
    assert post(base, key="wrong").status_code == 403
    assert post(base, consent="").status_code == 400
    assert post(base, language="fr").status_code == 400            # not one of the charter's languages
    assert post(base).status_code == 200
    listed = httpx.get(f"{base}/api/samples?key={KEY}", trust_env=False).json()
    assert [s["language"] for s in listed] == ["es"]
    result = httpx.post(f"{base}/api/samples/test?key={KEY}&language=es", trust_env=False).json()
    assert len(result["samples"]) == 1 and 0 <= result["cer"] <= 100
    assert result["samples"][0]["said"] == "hola a todos"
    gone = httpx.delete(f"{base}/api/samples/es/{listed[0]['id']}?key={KEY}", trust_env=False).json()
    assert gone["deleted"] and httpx.get(f"{base}/api/samples?key={KEY}", trust_env=False).json() == []


def test_uploads_are_refused_before_they_are_read(server):
    base = f"http://127.0.0.1:{server['port']}"
    # Says it is 64 MB and sends nothing more: refused at once.
    with socket.create_connection(("127.0.0.1", server["port"]), timeout=5) as sock:
        sock.sendall(f"POST /api/samples?key={KEY} HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                     f"Content-Type: application/json\r\nContent-Length: {64 * 1024 * 1024}\r\n\r\n".encode())
        assert sock.recv(64).startswith(b"HTTP/1.1 413")

    def endless():
        yield b"x" * 1024 * 1024
    refused = httpx.post(f"{base}/api/samples?key=wrong", content=endless(), trust_env=False)
    assert refused.status_code == 411
    assert post(base, audio="not base64!").status_code == 400


@pytest.mark.parametrize("server", [[("samples: true", "samples: false")]], indirect=True)
def test_charter_can_refuse_samples(server):
    assert post(f"http://127.0.0.1:{server['port']}").status_code == 403


@pytest.mark.parametrize("server", [[("training: false", "training: true")]], indirect=True)
def test_training_needs_the_rule_and_the_persons_consent(server):
    base = f"http://127.0.0.1:{server['port']}"
    trained = post(base, train="yes").json()["id"]
    tested = post(base).json()["id"]
    store = Storage(server["dir"] / "data")
    assert store.sample_uses("es", trained) == ["test", "train"]
    assert store.sample_uses("es", tested) == ["test"]
    assert "training: true" in (server["dir"] / "data" / "charter.md").read_text()   # the drive carries its rules


def test_training_consent_is_ignored_without_the_rule(server):
    sample_id = post(f"http://127.0.0.1:{server['port']}", train="yes").json()["id"]
    assert Storage(server["dir"] / "data").sample_uses("es", sample_id) == ["test"]


def test_samples_are_encrypted_when_the_charter_asks(tmp_path):
    vault = Vault.create(tmp_path, "una clave larga")
    store = Storage(tmp_path, vault)
    sample_id = store.save_sample("jmx_Latn", b"RIFF-audio", "ñuu savi", encrypt=True)
    files = sorted(p.name for p in (tmp_path / "samples" / "jmx_Latn").iterdir())
    assert all(name.endswith(".enc") for name in files)
    assert b"savi" not in b"".join((tmp_path / "samples" / "jmx_Latn" / n).read_bytes() for n in files)
    assert store.read_sample("jmx_Latn", sample_id) == (b"RIFF-audio", "ñuu savi")
    assert store.read_sample("../x", sample_id) is None
    assert store.sample_uses("jmx_Latn", sample_id) == ["test"]
    assert store.sample_uses("jmx_Latn", store.save_sample("jmx_Latn", b"RIFF", "x", True, train=True)) == ["test", "train"]
