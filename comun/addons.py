"""Translation add-ons: the files llama-server loads on top of the text model.

Aprende trains an add-on from the group's own translations and saves it, encrypted, on the drive. At
start Sala decrypts the ones it may use into a RAM folder, so llama-server can read them, and the
folder is removed on exit. llama-server loads each add-on switched off. A workshop request switches
one on for that request alone, so summaries and minutes never go through an add-on.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .memdir import memory_dir

MAX_BYTES = 200_000_000     # the RAM disk on a Mac holds 256 MB


@dataclass
class Addon:
    language: str
    id: str
    path: Path


def stage(storage, charter, llm_base: str | None, say=print) -> list[Addon]:
    """Decrypt into RAM the add-ons Sala may load: for each language, the one the charter chose and the
    newest other one, which the group can try before voting. Only add-ons trained on the same base model
    as the one running are loaded; any other would not fit."""
    if not charter.translations:
        return []
    found = [a for a in storage.list_addons() if a["language"] in charter.meeting_languages()]
    wanted = []
    for language in dict.fromkeys(a["language"] for a in found):
        mine = [a for a in found if a["language"] == language]
        chosen = charter.text_addon(language)
        wanted += [a for a in mine if a["id"] == chosen] + [a for a in mine if a["id"] != chosen][:1]
    if not wanted:
        return []
    folder = Path(tempfile.mkdtemp(prefix="comun-addons-", dir=memory_dir()))
    os.chmod(folder, 0o700)
    atexit.register(shutil.rmtree, folder, True)
    out, used = [], 0
    for a in wanted:
        if not llm_base or a["base"] != llm_base:
            say(f"  Complemento {a['id']} no se carga: es para {a['base']}, y este modelo de texto es {llm_base or 'otro'}. "
                f"/ Add-on {a['id']} not loaded: it is for {a['base']}, not this text model ({llm_base or 'unknown'}).")
            continue
        data = storage.read_addon(a["language"], a["id"])
        if data is None or used + len(data) > MAX_BYTES:
            say(f"  Complemento {a['id']} no se carga. / Add-on {a['id']} not loaded.")
            continue
        path = folder / f"{a['id']}.gguf"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        used += len(data)
        out.append(Addon(a["language"], a["id"], path))
    return out
