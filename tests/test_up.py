"""`comun up`: engine startup, loopback binding, shutdown."""
import json
import os
import signal
import subprocess
import sys
import time

import httpx
import pytest

from comun.charter import load_charter
from comun.launcher import EngineFiles, plan
from test_e2e import KEY, ROOT, free_port

FAKE = ROOT / "tests" / "fake_engine.py"


def get(port, path="/"):
    try:
        return httpx.get(f"http://127.0.0.1:{port}{path}", timeout=2, trust_env=False)
    except httpx.HTTPError:
        return None


def engines_file(folder, omni=False):
    for name in ("whisper-server", "llama-server"):
        script = folder / "bin" / name
        script.parent.mkdir(exist_ok=True)
        script.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n')
        script.chmod(0o755)
    (folder / "models").mkdir(exist_ok=True)
    for model in ("w.bin", "q.gguf"):
        (folder / "models" / model).write_bytes(b"stand-in")
    path = folder / "engines.json"
    path.write_text(json.dumps({"whisper_server": "bin/whisper-server", "whisper_model": "models/w.bin",
                                "llama_server": "bin/llama-server", "llm_model": "models/q.gguf",
                                "no_think": True, "omni": omni, "omni_model": "omniASR_CTC_300M"}))
    return path


@pytest.fixture
def up(tmp_path):
    procs = []

    def _up(charter="charter.md", env=None):
        engines = engines_file(tmp_path)
        port, wport, lport = free_port(), free_port(), free_port()
        proc = subprocess.Popen(
            [sys.executable, "-m", "comun", "up", "--engines", str(engines), "--charter", str(ROOT / charter),
             "--data-dir", str(tmp_path / "data"), "--port", str(port), "--key", KEY, "--engine-output", "--mic-command", "sleep 600",
             "--whisper-url", f"http://127.0.0.1:{wport}", "--llm-url", f"http://127.0.0.1:{lport}"],
            cwd=ROOT, env=dict(os.environ, PYTHONUNBUFFERED="1", **(env or {})), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        procs.append(proc)
        return proc, port, wport, lport

    yield _up
    for p in procs:
        if p.poll() is None:
            p.kill()
            p.wait()


def wait_for(check, seconds=30):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.2)
    return False


def test_up_starts_models_locally_and_stops_them(up):
    proc, port, wport, lport = up()
    if not wait_for(lambda: get(port) is not None):
        proc.kill()
        pytest.fail("Común did not answer:\n" + proc.communicate()[0])
    whisper, llama = get(wport).json(), get(lport).json()
    for argv in (whisper["argv"], llama["argv"]):
        assert argv[argv.index("--host") + 1] == "127.0.0.1"
    assert whisper["argv"][whisper["argv"].index("-l") + 1] == "es"
    proc.send_signal(signal.SIGTERM)
    proc.wait(timeout=20)
    assert wait_for(lambda: get(wport) is None and get(lport) is None, 10), "models still running after Común stopped"


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux can stop engines when their parent is killed")
def test_models_stop_even_if_comun_is_killed(up):
    proc, port, wport, lport = up()
    assert wait_for(lambda: get(port) is not None)
    proc.kill()
    proc.wait()
    assert wait_for(lambda: get(wport) is None and get(lport) is None, 10)


def test_engine_that_fails_is_explained(up):
    proc, *_ = up(env={"FAKE_ENGINE_FAIL": "1"})
    out, _ = proc.communicate(timeout=30)
    assert proc.returncode != 0
    assert "stopped while starting" in out and "broken.gguf" in out


def test_mixtec_charter_without_omnilingual_says_how_to_install(up):
    proc, *_ = up(charter="charters/mixteco.md")
    out, _ = proc.communicate(timeout=30)
    assert proc.returncode != 0 and "--omnilingual" in out


def test_plan_follows_the_charter(tmp_path):
    files = EngineFiles.load(engines_file(tmp_path, omni=True))
    names = lambda c: [e.name for e in plan(load_charter(ROOT / c), files, "http://127.0.0.1:8081", "http://127.0.0.1:8080")]
    assert names("charter.md") == ["whisper-server", "llama-server"]
    mixtec = plan(load_charter(ROOT / "charters/mixteco.md"), files, "http://127.0.0.1:8081", "http://127.0.0.1:8080")
    assert [e.name for e in mixtec] == ["whisper-server", "omnilingual", "llama-server"]   # Mixtec or Spanish
    omni = mixtec[1].cmd
    assert omni[omni.index("--lang") + 1] == "jmx_Latn" and omni[omni.index("--port") + 1] == "8082"
    # Mixtec only, no translation, no questions, no workshop: no language model at all.
    text = (ROOT / "charters/mixteco.md").read_text().replace("languages: [es]", "languages: []")
    text = text.replace("  ask: facilitator", "  ask: nobody").replace("workshop: anyone", "workshop: nobody")
    (tmp_path / "quiet.md").write_text(text)
    assert [e.name for e in plan(load_charter(tmp_path / "quiet.md"), files, "http://127.0.0.1:8081",
                                 "http://127.0.0.1:8080")] == ["omnilingual"]


def test_missing_model_says_to_install(tmp_path):
    files = EngineFiles.load(engines_file(tmp_path))
    (tmp_path / "models" / "q.gguf").unlink()
    with pytest.raises(Exception, match="install.sh"):
        plan(load_charter(ROOT / "charter.md"), files, "http://127.0.0.1:8081", "http://127.0.0.1:8080")
