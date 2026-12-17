"""`comun up`: start the engines in engines.json that the charter needs (bound to 127.0.0.1),
wait for them, run the server, and stop them on exit. Engine output is kept in memory only.
"""

from __future__ import annotations

import collections
import ctypes
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .charter import WELL_SUPPORTED

DEFAULT_HOME = Path(os.environ.get("COMUN_HOME", Path.home() / "comun-engines"))


class LaunchError(RuntimeError):
    pass


@dataclass
class EngineFiles:
    whisper_server: Path
    whisper_model: Path
    llama_server: Path
    llm_model: Path
    no_think: bool
    omni: bool
    omni_model: str
    llm_args: tuple[str, ...] = ()   # extra llama-server options a model needs
    llm_base: str | None = None      # the Hugging Face model the text model was made from; add-ons must match

    @classmethod
    def load(cls, path: Path) -> "EngineFiles":
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise LaunchError(f"{path} not found. Run scripts/install.sh first, or point --engines at it.") from None
        base = Path(path).resolve().parent

        def where(key):
            p = Path(raw[key])
            return p if p.is_absolute() else base / p

        return cls(where("whisper_server"), where("whisper_model"), where("llama_server"), where("llm_model"),
                   bool(raw.get("no_think", False)), bool(raw.get("omni", False)),
                   raw.get("omni_model", "omniASR_CTC_300M"), tuple(str(a) for a in raw.get("llm_args", [])),
                   raw.get("llm_base"))


def _die_with_parent():
    """PR_SET_PDEATHSIG: the engine gets SIGTERM if this process dies. Linux only; on macOS
    loading a library between fork and exec can hang, so Macs do without."""
    try:
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)   # PR_SET_PDEATHSIG
    except Exception:
        pass


def _port(url: str) -> int:
    return urlparse(url).port or 80


def _answers(url: str, path: str) -> bool:
    try:
        return httpx.get(url.rstrip("/") + path, timeout=2, trust_env=False).status_code == 200
    except httpx.HTTPError:
        return False


def _busy(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


class Engine:
    def __init__(self, name: str, cmd: list[str], url: str, health: str, show_output: bool = False):
        self.name, self.cmd, self.url, self.health = name, cmd, url, health
        self.show_output = show_output
        self.proc: subprocess.Popen | None = None
        self.reused = False
        self.tail: collections.deque[str] = collections.deque(maxlen=30)

    def start(self):
        port = _port(self.url)
        if _busy(port):
            if _answers(self.url, self.health):
                self.reused = True
                print(f"  {self.name}: ya está corriendo / already running at {self.url}")
                return
            raise LaunchError(f"Port {port} is taken by something that is not {self.name}. Stop it, or change the port.")
        if not Path(self.cmd[0]).exists() and self.cmd[0] != sys.executable:
            raise LaunchError(f"{self.cmd[0]} not found. Run scripts/install.sh.")
        self.proc = subprocess.Popen(self.cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, errors="replace",
                                     start_new_session=True, preexec_fn=_die_with_parent if sys.platform.startswith("linux") else None,
                                     cwd=Path(__file__).resolve().parent.parent)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            self.tail.append(line.rstrip())
            if self.show_output:
                print(f"  [{self.name}] {line.rstrip()}")

    def wait(self, deadline: float):
        if self.reused:
            return
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise LaunchError(f"{self.name} stopped while starting (exit {self.proc.returncode}). Last lines:\n    "
                                  + "\n    ".join(list(self.tail)[-12:]))
            if _answers(self.url, self.health):
                return
            time.sleep(0.5)
        raise LaunchError(f"{self.name} did not answer at {self.url} in time. Last lines:\n    "
                          + "\n    ".join(list(self.tail)[-12:]))

    def stop(self):
        if not self.proc or self.proc.poll() is not None:
            return
        try:
            os.killpg(self.proc.pid, signal.SIGTERM)
            self.proc.wait(timeout=10)
        except (ProcessLookupError, PermissionError):
            pass
        except subprocess.TimeoutExpired:
            os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait(timeout=5)


def needs_language_model(charter) -> bool:
    speech = charter.meeting_languages()
    return (charter.target_language != "none" or charter.ask_records != "nobody"
            or charter.workshop != "nobody" or any(c in WELL_SUPPORTED for c in speech))


def plan(charter, files: EngineFiles, whisper_url: str, llm_url: str, show_output: bool = False,
         omni_url: str = "http://127.0.0.1:8082", addons=()) -> list[Engine]:
    """Engines this charter needs: whisper and/or Omnilingual for its languages, and the LLM."""
    speech = charter.meeting_languages()
    omni = [c for c in speech if "_" in c]
    whisper = [c for c in speech if "_" not in c]
    needed = ([files.llm_model] if needs_language_model(charter) else []) + ([files.whisper_model] if whisper else [])
    missing = [str(f) for f in needed if not f.exists()]
    if missing:
        raise LaunchError("Model files missing: " + ", ".join(missing) + ". Run scripts/install.sh while online.")
    if omni and not files.omni:
        raise LaunchError(f"The charter's languages ({', '.join(omni)}) need Omnilingual speech. "
                          "Run scripts/install.sh --omnilingual while online.")
    engines = []
    if whisper:
        engines.append(Engine("whisper-server", [str(files.whisper_server), "-m", str(files.whisper_model),
                                                 "-l", whisper[0], "--host", "127.0.0.1",
                                                 "--port", str(_port(whisper_url))],
                              whisper_url, "/", show_output))
    if omni:
        engines.append(Engine("omnilingual", [sys.executable, "-m", "comun.omni_server", "--lang", omni[0],
                                              "--model", files.omni_model, "--host", "127.0.0.1",
                                              "--port", str(_port(omni_url))],
                              omni_url, "/", show_output))
    if needs_language_model(charter):
        # Each add-on is loaded switched off (scale 0); a request switches one on.
        lora = ["--lora-scaled", ",".join(f"{a.path}:0.0" for a in addons)] if addons else []
        engines.append(Engine("llama-server", [str(files.llama_server), "-m", str(files.llm_model),
                                               "--host", "127.0.0.1", "--port", str(_port(llm_url)), "-c", "8192",
                                               *files.llm_args, *lora],
                              llm_url, "/health", show_output))
    return engines


def swap_model(engine: Engine, path: Path, timeout: float = 180):
    """Stop a whisper-server and start it again on another model file. Blocking."""
    engine.stop()
    engine.cmd[engine.cmd.index("-m") + 1] = str(path)
    engine.proc, engine.reused = None, False
    engine.tail.clear()
    engine.start()
    engine.wait(time.monotonic() + timeout)


class Engines:
    """Start engines, wait for health checks, stop on exit."""

    def __init__(self, engines: list[Engine], timeout: float = 600):
        self.engines, self.timeout = engines, timeout

    def __enter__(self):
        try:
            for e in self.engines:
                e.start()
            print("  Cargando los modelos / Loading the models", flush=True)
            deadline = time.monotonic() + self.timeout
            for e in self.engines:
                e.wait(deadline)
                if not e.reused:
                    print(f"  {e.name}: listo / ready", flush=True)
        except BaseException:
            self.stop()
            raise
        return self

    def __exit__(self, *exc):
        self.stop()

    def stop(self):
        for e in self.engines:
            e.stop()
