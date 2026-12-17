"""Speech models the facilitator can download and switch between from the page.

Only the whisper models listed in scripts/models.txt can be fetched: fixed https addresses, checked against
the pinned SHA-256 where there is one, and against the fingerprint the first copy left in models/SHA256SUMS
where there is not. Nothing from the meeting is ever sent.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

import httpx

CATALOG_FILE = Path(__file__).resolve().parent.parent / "scripts" / "models.txt"

# What each model is like, in plain words. Sizes are rough: the real size is shown once it is on the disk.
DESCRIPTIONS = {
    "whisper-small": (("Más rápido, menos exacto.", "Faster, less accurate."), 470),
    "whisper-turbo": (("Más exacto, pero más lento: puede tardar unos 10 segundos por frase en una laptop sin tarjeta gráfica.",
                       "More accurate, but slower: it can take about 10 seconds a sentence on a laptop without a graphics card."), 550),
}
# Used if scripts/models.txt is not next to the program (a copied folder).
FALLBACK = (
    ("whisper-small", "ggml-small.bin", "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin",
     "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b"),
    ("whisper-turbo", "ggml-large-v3-turbo-q5_0.bin",
     "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin", "-"),
)


class ModelError(RuntimeError):
    def __init__(self, es: str, en: str):
        super().__init__(en)
        self.es, self.en = es, en


@dataclass(frozen=True)
class Entry:
    name: str
    file: str
    url: str
    sha256: str      # "-" when not pinned


def catalog(path: Path = CATALOG_FILE) -> list[Entry]:
    rows = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[0].startswith("whisper-"):
                rows.append(Entry(*parts[:4]))
    except OSError:
        pass
    return rows or [Entry(*r) for r in FALLBACK]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class SpeechModels:
    def __init__(self, models_dir: Path, active_file: str, restart, persist=None, entries=None, transport=None,
                 can_download: bool = True, why_not_es: str = "", why_not_en: str = ""):
        """`restart(path)` runs the speech engine on that model file (blocking; raises if it will not start);
        `persist(file)` remembers the choice for the next start."""
        self.dir = Path(models_dir)
        self.active = active_file
        self._restart, self._persist = restart, persist
        self.entries = list(entries) if entries is not None else catalog()
        self.transport = transport
        self.can_download = can_download
        self.why_not = (why_not_es, why_not_en)
        self.working: dict | None = None      # {"name", "what": "download"|"switch", "percent"}
        self.message: dict | None = None      # the last problem, for the page to show
        self.remembered = True

    # -- what the page shows ------------------------------------------------------

    def _entry(self, name: str) -> Entry:
        for e in self.entries:
            if e.name == name:
                return e
        raise ModelError("Ese modelo no está en la lista.", "That model is not on the list.")

    def state(self) -> dict:
        models = []
        for e in self.entries:
            path = self.dir / e.file
            desc, approx = DESCRIPTIONS.get(e.name, (("", ""), 0))
            models.append({
                "name": e.name, "es": desc[0], "en": desc[1],
                "installed": path.is_file(),
                "size_mb": round(path.stat().st_size / 1e6) if path.is_file() else approx,
                "active": e.file == self.active,
            })
        return {"models": models, "working": self.working, "message": self.message,
                "can_download": self.can_download, "why_not": {"es": self.why_not[0], "en": self.why_not[1]},
                "remembered": self.remembered}

    # -- actions ------------------------------------------------------------------

    async def download(self, name: str, progress=None):
        """Fetch one model into the models folder. Raises ModelError with a message for the page."""
        e = self._entry(name)
        if not self.can_download:
            raise ModelError(self.why_not[0] or "Las descargas están apagadas.", self.why_not[1] or "Downloads are off.")
        if self.working:
            raise ModelError("Ya hay algo en curso.", "Something is already in progress.")
        dest, part = self.dir / e.file, self.dir / (e.file + ".part")
        if dest.is_file():
            return
        self.working = {"name": name, "what": "download", "percent": 0}
        self.message = None
        try:
            if progress:
                await progress()
            if not e.url.startswith("https://"):
                raise ModelError("La dirección no es https.", "The address is not https.")
            self.dir.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            try:
                async with httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(30, read=60),
                                             transport=self.transport) as client:
                    async with client.stream("GET", e.url) as resp:
                        if resp.url.scheme != "https":
                            raise ModelError("La descarga se desvió a una dirección sin https.",
                                             "The download was redirected to an address without https.")
                        resp.raise_for_status()
                        total = int(resp.headers.get("content-length") or 0)
                        got, last = 0, -1
                        with open(part, "wb") as out:
                            async for block in resp.aiter_bytes(1 << 20):
                                out.write(block)
                                digest.update(block)
                                got += len(block)
                                pct = int(got * 100 / total) if total else 0
                                if pct != last:
                                    last = pct
                                    self.working["percent"] = pct
                                    if progress:
                                        await progress()
            except OSError as exc:
                raise ModelError(f"No se pudo escribir el archivo: {exc}", f"Could not write the file: {exc}") from exc
            except httpx.TransportError as exc:
                raise ModelError("No hay internet, o la página no responde. Conecte la computadora a internet y vuelva a intentar.",
                                 "No internet, or the site does not answer. Connect the computer to the internet and try again.") from exc
            except httpx.HTTPStatusError as exc:
                raise ModelError(f"La página respondió con un error ({exc.response.status_code}).",
                                 f"The site answered with an error ({exc.response.status_code}).") from exc
            got_sum = digest.hexdigest()
            sums = self.dir / "SHA256SUMS"
            known = ""
            try:
                for line in sums.read_text().splitlines():
                    h, _, f = line.partition("  ")
                    if f == e.file:
                        known = h
            except OSError:
                pass
            want = e.sha256 if e.sha256 != "-" else known
            if want and got_sum != want:
                raise ModelError("El archivo descargado no coincide con su huella. Se borró; no lo use.",
                                 "The downloaded file does not match its fingerprint. It was deleted; do not use it.")
            os.replace(part, dest)
            if not known:
                with open(sums, "a") as f:
                    f.write(f"{got_sum}  {e.file}\n")
        except ModelError as exc:
            self.message = {"es": exc.es, "en": exc.en}
            raise
        except asyncio.CancelledError:
            self.message = {"es": "Descarga cancelada.", "en": "Download cancelled."}
            raise
        finally:
            self.working = None
            try:
                part.unlink()
            except OSError:
                pass

    async def switch(self, name: str, progress=None):
        """Run the speech engine on another installed model. Goes back to the old one if the new one will not start."""
        e = self._entry(name)
        if self.working:
            raise ModelError("Ya hay algo en curso.", "Something is already in progress.")
        path = self.dir / e.file
        if not path.is_file():
            raise ModelError("Ese modelo todavía no está en esta computadora.", "That model is not on this computer yet.")
        if e.file == self.active:
            return
        old = self.active
        self.working = {"name": name, "what": "switch", "percent": None}
        self.message = None
        try:
            if progress:
                await progress()
            try:
                await asyncio.to_thread(self._restart, path)
            except Exception as exc:
                try:
                    await asyncio.to_thread(self._restart, self.dir / old)
                except Exception:
                    pass
                raise ModelError("El modelo no arrancó; se volvió al anterior.",
                                 f"The model did not start; went back to the previous one. ({exc})") from exc
            self.active = e.file
            self.remembered = True
            if self._persist:
                try:
                    self._persist(e.file)
                except OSError:
                    self.remembered = False
        except ModelError as exc:
            self.message = {"es": exc.es, "en": exc.en}
            raise
        finally:
            self.working = None


def persist_in_engines_json(path: Path):
    """Write the chosen speech model into engines.json so the next `comun up` starts with it."""
    def write(file: str):
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw["whisper_model"] = str(Path(raw["whisper_model"]).with_name(file))
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    return write
