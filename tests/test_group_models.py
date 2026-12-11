"""The group's own speech models: chosen in the charter, read from the drive, loaded into the speech server."""
import asyncio
import json
import shutil
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from comun import omni_server
from comun.charter import CharterError, differences, load_charter, proposed, write_amended
from comun.engines import MockEngines, WhisperServer
from comun.server import Room
from comun.storage import Storage, Vault
from test_e2e import free_port

ROOT = Path(__file__).resolve().parents[1]
MODEL = "20261211-031500-ab12"


@pytest.fixture
def mixteco(tmp_path):
    shutil.copy(ROOT / "charters" / "mixteco.md", tmp_path / "charter.md")
    return load_charter(tmp_path / "charter.md")


def put_model(store: Storage, vault: Vault, model_id: str = MODEL, weights: bytes = b"weights") -> None:
    folder = store.models_dir / "jmx_Latn"
    folder.mkdir(parents=True, exist_ok=True)
    report = {"base": "omniASR_CTC_300M", "created": "2026-12-11T03:15:00", "trained_on": ["a", "b", "c"],
              "held_out": ["d"], "before": {"cer": 21.0}, "after": {"cer": 15.2}}
    (folder / f"{model_id}.json.enc").write_bytes(vault.seal(json.dumps(report).encode()))
    (folder / f"{model_id}.pt.enc").write_bytes(vault.seal(weights))


def test_the_charter_names_the_model_and_the_group_votes_on_it(mixteco, tmp_path):
    new = proposed(mixteco, {"speech_models": {"jmx_Latn": MODEL}})
    [change] = differences(mixteco, new)
    assert change["key"] == "speech_model:jmx_Latn"
    assert "Meta's model as it comes" in change["old"]["en"] and "December 11, 2026" in change["new"]["en"]
    assert write_amended(mixteco, new, tmp_path / "archive").speech_model("jmx_Latn") == MODEL
    with pytest.raises(CharterError, match="not a model id"):
        proposed(mixteco, {"speech_models": {"jmx_Latn": "../../etc"}})
    with pytest.raises(CharterError, match="not one of the charter's languages"):
        proposed(mixteco, {"speech_models": {"trq_Latn": MODEL}})


def test_models_on_the_drive_are_listed_read_and_destroyed(tmp_path):
    vault = Vault.create(tmp_path, "una clave larga")
    store = Storage(tmp_path, vault)
    put_model(store, vault)
    [m] = store.list_models()
    assert (m["id"], m["language"], m["samples"], m["before"], m["after"]) == (MODEL, "jmx_Latn", 3, 21.0, 15.2)
    assert m["withdrawn"] == 3     # none of a, b, c is on this drive


def test_a_model_trained_on_a_deleted_sample_says_so(tmp_path):
    vault = Vault.create(tmp_path, "una clave larga")
    store = Storage(tmp_path, vault)
    ids = [store.save_sample("jmx_Latn", b"RIFF", f"palabra {i}", True, train=True) for i in range(3)]
    put_model(store, vault)
    folder = store.models_dir / "jmx_Latn"
    report = json.loads(vault.open((folder / f"{MODEL}.json.enc").read_bytes())) | {"trained_on": ids}
    (folder / f"{MODEL}.json.enc").write_bytes(vault.seal(json.dumps(report).encode()))
    assert store.list_models()[0]["withdrawn"] == 0
    store.delete_sample("jmx_Latn", ids[0])
    assert store.list_models()[0]["withdrawn"] == 1
    assert store.read_model_weights("jmx_Latn", MODEL) == b"weights"
    assert store.read_model_weights("jmx_Latn", "../x") is None
    store.destroy()
    assert not list((tmp_path / "models" / "jmx_Latn").iterdir())


class FakeWeights:
    current = None
    got = b""

    def load(self, data, model_id):
        self.got, self.current = data, model_id

    def reset(self):
        self.current = None


def test_the_room_loads_the_model_the_charter_chose(mixteco, tmp_path):
    weights = FakeWeights()
    port = free_port()
    app = omni_server.create_app(lambda wav, lang: "", "jmx_Latn", weights, "omniASR_CTC_300M")
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(50):
        try:
            httpx.get(f"http://127.0.0.1:{port}/", trust_env=False)
            break
        except httpx.HTTPError:
            time.sleep(0.1)
    vault = Vault.create(tmp_path / "data", "una clave larga")
    store = Storage(tmp_path / "data", vault)
    put_model(store, vault, weights=b"trained weights")
    mock = MockEngines(delay=0)
    engines = {"stt": mock, "llm": mock, "stt_omni": WhisperServer(f"http://127.0.0.1:{port}", "jmx_Latn")}

    async def run():
        room = Room(proposed(mixteco, {"speech_models": {"jmx_Latn": MODEL}}), store, engines, None, 6, 0.01, "k")
        assert await room.use_group_model("jmx_Latn")
        assert (weights.current, weights.got) == (MODEL, b"trained weights")
        room.charter = mixteco                                       # the group went back to Meta's model
        assert await room.use_group_model("jmx_Latn") and weights.current is None
        room.charter = proposed(mixteco, {"speech_models": {"jmx_Latn": "20261212-010000-cd34"}})
        assert not await room.use_group_model("jmx_Latn")            # not on this drive: Meta's model stays
        assert weights.current is None

    try:
        asyncio.run(run())
    finally:
        server.should_exit = True


def test_weights_change_only_from_this_computer():
    client = TestClient(omni_server.create_app(lambda wav, lang: "", "jmx_Latn", FakeWeights(), "x"))
    assert client.put("/weights", content=b"x", headers={"x-model": MODEL}).status_code == 403
    assert TestClient(omni_server.create_app(lambda wav, lang: "", "jmx_Latn")).delete("/weights").status_code == 404
