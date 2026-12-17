"""Entry point.

    python -m comun --charter charter.md            # engines already running
    python -m comun up --charter charter.md         # start the engines too
    python -m comun --mock                          # no models
    python -m comun --from-file reunion.wav         # recording instead of the mic
    python -m comun doctor                          # check the setup
"""

from __future__ import annotations

import argparse
import atexit
import getpass
import logging
import os
import secrets
import shutil
import re
import signal
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx
import uvicorn

from . import addons, audio
from .charter import CharterError, load_charter
from .engines import LocalLLM, MockEngines, WhisperServer
from .launcher import DEFAULT_HOME, EngineFiles, Engines, LaunchError, plan, swap_model
from .memdir import memory_dir
from .server import Room, create_app
from .speechmodels import SpeechModels, persist_in_engines_json
from .storage import Storage, Vault, VaultError
from .tls import ensure_certificate, fingerprint


def parse_ifconfig(text: str) -> list[str]:
    """IPv4 addresses from macOS `ifconfig`, without loopback and link-local ones."""
    return [a for a in re.findall(r"\binet (\d+\.\d+\.\d+\.\d+)", text) if not a.startswith(("127.", "169.254."))]


def local_addresses() -> list[str]:
    """Addresses phones on the same Wi-Fi can use to reach this computer."""
    found = []
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["ifconfig"], capture_output=True, text=True, timeout=3).stdout
            found = parse_ifconfig(out)
        else:
            out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=3).stdout
            found = [a for a in out.split() if "." in a and not a.startswith("127.")]
    except Exception:
        pass
    if not found:
        try:
            found = [socket.gethostbyname(socket.gethostname())]
        except Exception:
            found = []
    return found


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="comun", description="Sala Común: meeting captions under the group's charter.")
    p.add_argument("command", nargs="?", default="run", choices=["run", "up", "doctor"],
                   help="run (default; models already started), up (start the models too), or doctor")
    p.add_argument("--charter", default="charter.md", help="path to the group's charter (default: charter.md)")
    p.add_argument("--data-dir", default="data", help="where saved minutes live; can be a folder on a USB stick")
    p.add_argument("--host", default="0.0.0.0", help="0.0.0.0 lets phones on the hotspot connect")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--whisper-url", default="http://127.0.0.1:8081", help="whisper.cpp whisper-server")
    p.add_argument("--llm-url", default="http://127.0.0.1:8080", help="llama.cpp llama-server or llamafile")
    p.add_argument("--omni-url", default="http://127.0.0.1:8082", help="comun.omni_server, for codes like jmx_Latn")
    p.add_argument("--llm-model", default="local", help="model name, only needed for Ollama")
    p.add_argument("--no-think", action="store_true", help="tell Qwen3-style models to skip their thinking step")
    p.add_argument("--from-file", help="play a recording instead of using the microphone")
    p.add_argument("--mic-command", help="custom recorder command that writes 16 kHz mono s16le to stdout")
    p.add_argument("--chunk-seconds", type=float, default=6.0, help="length of each stretch sent to whisper")
    p.add_argument("--silence", type=float, default=0.01, help="skip stretches quieter than this (0 to 1)")
    p.add_argument("--mock", action="store_true", help="fake captions, no models or microphone needed")
    p.add_argument("--demo", action="store_true",
                   help="a made-up meeting to show people how it works: no models, nothing saved, a banner says so")
    p.add_argument("--key", help="facilitator key (default: a new random key each start)")
    p.add_argument("--engines", default=str(DEFAULT_HOME / "engines.json"),
                   help="for up: the engines.json written by scripts/install.sh")
    p.add_argument("--engine-output", action="store_true", help="for up: show the models' own messages")
    return p


def open_vault(data_dir: Path, needed: bool) -> Vault | None:
    """Ask for the group's passphrase if the charter wants encryption or encrypted files exist."""
    exists = Vault.exists(data_dir)
    if not needed and not exists:
        return None
    from_env = os.environ.get("COMUN_PASSPHRASE")
    try:
        if exists:
            phrase = from_env or getpass.getpass("Clave del grupo / Group passphrase: ")
            return Vault.unlock(data_dir, phrase)
        print("La carta pide cifrado. Elijan una clave del grupo (mínimo 8 caracteres).")
        print("The charter asks for encryption. Choose a group passphrase (at least 8 characters).")
        print("Si se pierde la clave, lo guardado no se puede recuperar. / If the passphrase is lost, "
              "what is saved cannot be recovered.")
        phrase = from_env or getpass.getpass("Nueva clave / New passphrase: ")
        if not from_env and getpass.getpass("Repetir / Repeat: ") != phrase:
            sys.exit("Las claves no coinciden. / The passphrases do not match.")
        return Vault.create(data_dir, phrase)
    except VaultError as exc:
        sys.exit(str(exc))


def doctor(args) -> int:
    ok_all = True

    def line(ok, es, en, hint=""):
        nonlocal ok_all
        mark = {True: "✓", False: "✗", None: "!"}[ok]
        if ok is False:
            ok_all = False
        print(f"  {mark} {es} / {en}")
        if hint and ok is not True:
            print(f"      → {hint}")

    print("\n  Sala Común: revisión / check\n")
    try:
        charter = load_charter(args.charter)
        line(True, f"Carta leída ({charter.group}, versión {charter.version})",
             f"Charter read ({charter.group}, version {charter.version})")
    except (OSError, CharterError) as exc:
        line(False, "La carta no se puede leer", "The charter cannot be read", str(exc))
        charter = None

    data = Path(args.data_dir).resolve()
    try:
        data.mkdir(parents=True, exist_ok=True)
        probe = data / ".write-test"
        probe.write_text("ok")
        probe.unlink()
        on_stick = any(str(data).startswith(p) for p in ("/run/media/", "/media/", "/mnt/"))
        line(True, f"Carpeta de datos: {data}" + (" (memoria USB)" if on_stick else ""),
             f"Data folder: {data}" + (" (USB stick)" if on_stick else ""))
    except OSError as exc:
        line(False, "No se puede escribir en la carpeta de datos", "Cannot write to the data folder", str(exc))

    if charter and not charter.memory_only:
        if charter.encrypt:
            line(True if Vault.exists(data) else None,
                 "Cifrado activado" + ("" if Vault.exists(data) else "; la clave se elegirá al iniciar"),
                 "Encryption on" + ("" if Vault.exists(data) else "; the passphrase will be chosen at start"))
        else:
            line(None, "Lo guardado no está cifrado", "Saved files are not encrypted",
                 "set storage: encrypt: true in the charter if the laptop or stick could be taken")

    if args.mock:
        line(True, "Modo de prueba: no se necesitan modelos", "Mock mode: no models needed")
    else:
        try:
            cmd = audio.default_mic_command()
            line(True, f"Grabadora: {cmd[0]}", f"Recorder: {cmd[0]}")
        except RuntimeError as exc:
            line(False, "No hay grabadora de audio", "No audio recorder", str(exc))
        line(bool(shutil.which("ffmpeg")) or None, "ffmpeg (para grabaciones)", "ffmpeg (for recordings)",
             "only needed for --from-file: sudo apt install ffmpeg")
        try:
            files = EngineFiles.load(Path(args.engines))
            installed = {"whisper-server": [files.whisper_server, files.whisper_model],
                         "llama-server": [files.llama_server, files.llm_model]}
        except (LaunchError, KeyError, ValueError):
            installed = {}
        for name, url, path in (("whisper-server", args.whisper_url, "/"), ("llama-server", args.llm_url, "/health")):
            try:
                httpx.get(url.rstrip("/") + path, timeout=3, trust_env=False)
                line(True, f"{name} responde en {url}", f"{name} answers at {url}")
            except httpx.HTTPError:
                missing = [str(f) for f in installed.get(name, []) if not f.exists()]
                if installed and not missing:
                    line(True, f"{name} instalado; `comun up` lo arranca", f"{name} installed; `comun up` starts it")
                elif installed:
                    line(False, f"Faltan archivos de {name}", f"{name} files missing", ", ".join(missing))
                else:
                    line(False, f"{name} no responde en {url}", f"{name} does not answer at {url}",
                         "run scripts/install.sh, then use `comun up`; or start it by hand (SETUP-fedora.md step 5)")

    if charter:
        line(True if charter.join_code else None, "Código para entrar activado" if charter.join_code else
             "Sin código para entrar", "Join code on" if charter.join_code else "No join code",
             "security: join_code: true keeps out people who only know the Wi-Fi password")
        line(True if charter.https else None, "Conexión cifrada (https)" if charter.https else "Conexión sin cifrar (http)",
             "Encrypted connection (https)" if charter.https else "Unencrypted connection (http)",
             "security: https: true stops others on the Wi-Fi from reading the captions")
        if charter.memory_only:
            line(True, "Solo en memoria: nada se escribe en el disco", "Memory only: nothing is written to disk")

    try:
        swaps = Path("/proc/swaps").read_text().strip().splitlines()[1:]
        line(True if not swaps else None, "Sin memoria de intercambio (swap)" if not swaps else "Hay memoria de intercambio (swap) activa",
             "No swap" if not swaps else "Swap is on",
             "memory can be written to disk through swap; use full-disk encryption, or turn swap off before high-risk meetings")
    except OSError:
        pass
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["fdesetup", "status"], capture_output=True, text=True, timeout=5).stdout
            crypt = "FileVault is On" in out
            hint = "turn on FileVault in System Settings > Privacy & Security, or keep data on an encrypted drive"
        else:
            out = subprocess.run(["lsblk", "-o", "TYPE"], capture_output=True, text=True, timeout=5).stdout
            crypt = "crypt" in out.split()
            hint = "turn on full-disk encryption (LUKS) when installing the system, or keep data on an encrypted stick"
        line(True if crypt else None, "Disco cifrado detectado" if crypt else "No se detectó disco cifrado",
             "Encrypted disk found" if crypt else "No encrypted disk found", hint)
    except (OSError, subprocess.SubprocessError):
        pass

    addrs = local_addresses()
    if not args.mock:
        exposed = []
        for addr in addrs:
            for port in (8080, 8081):
                with socket.socket() as probe:
                    probe.settimeout(0.5)
                    if probe.connect_ex((addr, port)) == 0:
                        exposed.append(f"{addr}:{port}")
        line(not exposed, "Los modelos solo escuchan en esta computadora" if not exposed else
             f"Un modelo se puede alcanzar desde la red: {', '.join(exposed)}",
             "Models listen only on this computer" if not exposed else "A model is reachable from the network",
             "start whisper-server and llama-server with --host 127.0.0.1")
    hotspot = "10.42.0.1" in addrs
    line(True if hotspot else None, "Punto de acceso Wi-Fi encendido (10.42.0.1)" if hotspot else
         f"Punto de acceso no detectado; direcciones: {', '.join(addrs) or 'ninguna'}",
         "Wi-Fi hotspot on (10.42.0.1)" if hotspot else "Hotspot not detected",
         "GNOME Settings > Wi-Fi > Turn On Wi-Fi Hotspot (on the host)")

    with socket.socket() as s:
        try:
            s.bind(("0.0.0.0", args.port))
            line(True, f"Puerto {args.port} libre", f"Port {args.port} free")
        except OSError:
            line(False, f"Puerto {args.port} ocupado", f"Port {args.port} in use", "another copy may be running")
    if sys.platform == "darwin":
        line(None, "Si el Mac pregunta por conexiones entrantes, elige Permitir", "If the Mac asks about incoming connections, choose Allow",
             "System Settings > Network > Firewall; Python must be allowed or phones cannot connect")
    else:
        line(None, "Abrir el puerto en el cortafuegos (en el host)", "Open the port in the firewall (on the host)",
             f"sudo firewall-cmd --zone=nm-shared --add-port={args.port}/tcp && sudo firewall-cmd --add-port={args.port}/tcp")
    print()
    return 0 if ok_all else 1


def main(argv=None):
    args = parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if args.command == "doctor":
        sys.exit(doctor(args))

    try:
        charter = load_charter(args.charter)
    except (OSError, CharterError) as exc:
        sys.exit(f"Could not read the charter: {exc}")

    if args.demo:
        args.mock = True
        if charter.encrypt or charter.memory_only:
            sys.exit("--demo needs a charter without encryption, such as the example charter.md. / "
                     "--demo necesita una carta sin cifrado, como la carta de ejemplo charter.md.")
    if args.command == "up" and not args.mock:
        try:
            files = EngineFiles.load(Path(args.engines))
            args.no_think = args.no_think or files.no_think
            # uvicorn re-raises SIGTERM after shutdown; exit normally so the engines get stopped.
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
            storage = open_storage(args, charter)   # before the models start: add-ons live on the drive
            found = addons.stage(storage, charter, files.llm_base)
            plan_ = plan(charter, files, args.whisper_url, args.llm_url, args.engine_output, args.omni_url, found)
            with Engines(plan_):
                serve(args, charter, storage, found, speech_models(charter, files, plan_, Path(args.engines)))
        except LaunchError as exc:
            sys.exit(f"\n  {exc}\n")
    else:
        serve(args, charter, open_storage(args, charter))


def speech_models(charter, files, engines, engines_path: Path) -> SpeechModels | None:
    """The page's list of speech models. Only when this program started whisper itself."""
    engine = next((e for e in engines if e.name == "whisper-server"), None)
    if engine is None or engine.reused:
        return None
    off = charter.memory_only
    return SpeechModels(
        files.whisper_model.parent, files.whisper_model.name, lambda path: swap_model(engine, path),
        persist_in_engines_json(engines_path),
        can_download=not off,
        why_not_es="Esta carta es de solo memoria: la computadora no debe conectarse a internet." if off else "",
        why_not_en="This charter is memory-only: the computer should stay off the internet." if off else "")


def demo_speech_models() -> SpeechModels:
    """For --mock and --demo: a pretend model list, so the page can be tried without a download or a restart."""
    folder = Path(tempfile.mkdtemp(prefix="comun-models-"))
    atexit.register(shutil.rmtree, folder, True)
    (folder / "ggml-small.bin").write_bytes(b"demo")
    fake = httpx.MockTransport(lambda request: httpx.Response(200, content=b"demo" * 250_000))
    return SpeechModels(folder, "ggml-small.bin", lambda path: None, transport=fake)


def open_storage(args, charter) -> Storage:
    if getattr(args, "demo", False):
        # A demo never touches the real data folder: everything lives in a folder that is removed at exit.
        demo_dir = Path(tempfile.mkdtemp(prefix="comun-demo-"))
        atexit.register(shutil.rmtree, demo_dir, True)
        return Storage(demo_dir, None)
    if charter.memory_only:
        # Memory-only: data in /dev/shm, encrypted with an ephemeral key, removed on shutdown.
        base = memory_dir()
        data_dir = Path(tempfile.mkdtemp(prefix="comun-", dir=base))
        atexit.register(shutil.rmtree, data_dir, True)
        return Storage(data_dir, Vault.ephemeral(), always_encrypt=True)
    data_dir = Path(args.data_dir)
    return Storage(data_dir, open_vault(data_dir, charter.encrypt))


def serve(args, charter, storage, found=(), speech=None):
    data_dir, vault = storage.root, storage.vault
    if args.mock:
        mock = MockEngines(delay=float(os.environ.get("COMUN_MOCK_DELAY", "0.3")))   # tests speed it up
        try:
            mock.addons = {a["id"]: i for i, a in enumerate(storage.list_addons())}   # so the add-on pages can be tried
        except Exception:   # a locked vault: no add-ons to show
            pass
        engines = {"stt": mock, "llm": mock}
        source = audio.mock_chunks
        chunk = min(args.chunk_seconds, 3.0)
    else:
        engines = {"stt": WhisperServer(args.whisper_url, charter.source_language),
                   "stt_omni": WhisperServer(args.omni_url, charter.source_language),
                   "llm": LocalLLM(args.llm_url, args.llm_model, args.no_think,
                                        {a.id: i for i, a in enumerate(found)})}
        command = audio.file_command(args.from_file) if args.from_file else (
            args.mic_command.split() if args.mic_command else audio.default_mic_command())
        source = lambda seconds: audio.chunks(command, seconds)  # noqa: E731
        chunk = args.chunk_seconds

    key = args.key or secrets.token_urlsafe(12)
    room = Room(charter, storage, engines, source, chunk, args.silence, key)
    room.demo = bool(getattr(args, "demo", False))
    room.speech_models = demo_speech_models() if args.mock else speech
    app = create_app(room)
    if charter.memory_only:
        # Remove the tmpfs folder on shutdown.
        app.router.on_shutdown.append(lambda: shutil.rmtree(data_dir, ignore_errors=True))

    addresses = local_addresses()
    tls = {}
    scheme = "http"
    if charter.https:
        key_file, cert_file = ensure_certificate(data_dir / "tls", addresses)
        tls = {"ssl_keyfile": str(key_file), "ssl_certfile": str(cert_file)}
        room.fingerprint = fingerprint(cert_file)
        scheme = "https"

    print("\n  Sala Común" + ("   [DEMO / DEMOSTRACIÓN: reunión inventada, no se guarda nada]" if getattr(args, "demo", False) else ""))
    print(f"  Charter / Carta: {charter.path}  ({charter.group}, version {charter.version})")
    if charter.memory_only:
        print("  Memory only: nothing is written to disk. / Solo en memoria: nada se escribe en el disco.")
    else:
        print(f"  Data / Datos: {data_dir.resolve()}" + ("  [encrypted / cifrado]" if vault else ""))
    for addr in addresses or ["<this computer's address>"]:
        print(f"  Participants / Participantes:  {scheme}://{addr}:{args.port}/")
    if room.join_code:
        print(f"  Join code / Código para entrar: {room.join_code}")
    if charter.facilitator_from_phone:
        for addr in addresses:
            print(f"  Facilitator / Facilitación:    {scheme}://{addr}:{args.port}/facilitator?key={key}")
    print(f"  Facilitator on this computer / Facilitación aquí: {scheme}://127.0.0.1:{args.port}/facilitator?key={key}")
    print(f"  Room screen / Pantalla de la sala:  {scheme}://127.0.0.1:{args.port}/screen")
    if room.fingerprint:
        print(f"  Certificate fingerprint / Huella del certificado:\n    {room.fingerprint}")
    print("  Keep the facilitator link private. / No compartas el enlace de facilitación.\n")

    # No access log, so client IPs are never recorded.
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning", access_log=False,
                server_header=False, date_header=False, ws_max_size=256 * 1024, **tls)


if __name__ == "__main__":
    main()
