"""The group's package: what the charter lets members carry to their own devices, for Morral.

A package is one file, `<group>-<date>.comun`: a tar archive encrypted with GnuPG (AES-256) under a
passphrase Sala makes up and shows once. It holds the charter, a manifest, a SHA256SUMS list and,
as the charter's `carry` setting allows, the group's words, its approved minutes and its own speech
models. Anyone with the passphrase can open it by hand: gpg -d FILE.comun | tar x

Morral keeps a copy of this file in vendor/comun, so it must run on Tails with only the standard
library and gpg.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import tarfile
import tempfile

FORMAT = "comun-paquete/1"
SUFFIX = ".comun"
CONSONANTS = "bdfgjklmnprstvz"
VOWELS = "aeiou"


class PackageError(Exception):
    pass


def passphrase(groups: int = 6) -> str:
    """Six groups of two syllables (about 70 bits), easy to read aloud and type: 'bako-mire-…'."""
    syllable = lambda: secrets.choice(CONSONANTS) + secrets.choice(VOWELS)  # noqa: E731
    return "-".join(syllable() + syllable() for _ in range(groups))


def _gpg(args: list[str], data: bytes, secret: str) -> bytes:
    if not shutil.which("gpg"):
        raise PackageError("gpg is needed for packages. / Hace falta gpg para los paquetes.")
    read, write = os.pipe()
    os.write(write, secret.encode("utf-8"))
    os.close(write)
    with tempfile.TemporaryDirectory(prefix="comun-gpg-") as home:
        try:
            done = subprocess.run(
                ["gpg", "--homedir", home, "--batch", "--quiet", "--no-tty", "--pinentry-mode", "loopback",
                 "--no-symkey-cache", "--passphrase-fd", str(read), *args],
                input=data, capture_output=True, pass_fds=(read,), timeout=600)
        finally:
            os.close(read)
    if done.returncode != 0:
        if b"decrypt" in done.stderr.lower() or b"bad session key" in done.stderr.lower():
            raise PackageError("Wrong passphrase, or not a Común package. / "
                               "Clave incorrecta, o no es un paquete de Común.")
        raise PackageError("gpg: " + done.stderr.decode("utf-8", "replace").strip()[-300:])
    return done.stdout


def encrypt(data: bytes, secret: str) -> bytes:
    return _gpg(["--symmetric", "--cipher-algo", "AES256", "--s2k-digest-algo", "SHA512",
                 "--s2k-count", "65011712", "--compress-algo", "none", "--output", "-"], data, secret)


def decrypt(blob: bytes, secret: str) -> bytes:
    return _gpg(["--decrypt", "--output", "-"], blob, secret)


def _title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        if line.startswith("#"):
            return line.lstrip("#").strip()[:120] or fallback
    return fallback


def contents(charter, storage, today: dt.date | None = None) -> dict[str, bytes]:
    """The files the charter allows into a package, by path, with manifest.json and SHA256SUMS."""
    today = today or dt.date.today()
    carry = charter.carried()
    if not carry:
        raise PackageError("The charter does not let anything be carried to personal devices. / "
                           "La carta no permite llevar nada a dispositivos personales.")
    files: dict[str, bytes] = {"carta.md": open(charter.path, "rb").read()}
    manifest = {"format": FORMAT, "group": charter.group, "made": today.isoformat(),
                "charter": charter.version, "carry": sorted(carry), "names": dict(charter.names),
                "words": None, "documents": [], "speech": [], "addons": []}
    if "words" in carry and charter.words:
        files["palabras.txt"] = ("".join(w.line() + "\n" for w in charter.words)).encode("utf-8")
        manifest["words"] = "palabras.txt"
    if "minutes" in carry:
        index = {m["id"]: m for m in storage.list_minutes()}
        for session_id, text in storage.readable_minutes():
            after = index.get(session_id, {}).get("delete_after")
            if after and str(after) < today.isoformat():
                continue
            path = f"documentos/{session_id}.md"
            files[path] = text.encode("utf-8")
            manifest["documents"].append({"file": path, "title": _title(text, session_id),
                                          "delete_after": str(after) if after else None})
    if "speech" in carry:
        reports = {(m["language"], m["id"]): m for m in storage.list_models()}
        for language, model_id in charter.speech_models:
            weights = storage.read_model_weights(language, model_id)
            if weights is None:
                continue
            path = f"voz/{language}-{model_id}.pt"
            files[path] = weights
            report = reports.get((language, model_id), {})
            manifest["speech"].append({"file": path, "language": language, "model": model_id,
                                       "base": report.get("base")})
    if "addons" in carry:
        for language, addon_id in charter.text_addons:
            data, report = storage.read_addon(language, addon_id), storage.addon_report(language, addon_id)
            if data is None or not report:
                continue
            path = f"complementos/{language}-{addon_id}.gguf"
            files[path] = data
            manifest["addons"].append({"file": path, "language": language, "id": addon_id,
                                       "base": report.get("base"), "into": report.get("into")})
    files["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8")
    files["SHA256SUMS"] = sums(files)
    return files


def pack(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for path in sorted(files):
            info = tarfile.TarInfo(path)
            info.size, info.mode, info.mtime = len(files[path]), 0o600, 0
            tar.addfile(info, io.BytesIO(files[path]))
    return out.getvalue()


def unpack(data: bytes) -> dict[str, bytes]:
    """Files from a package, after checking every one against SHA256SUMS and the manifest's format."""
    files = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
            for member in tar.getmembers():
                name = member.name
                if not member.isfile() or name.startswith("/") or ".." in name.split("/"):
                    raise PackageError(f"Unexpected item in the package: {name}")
                files[name] = tar.extractfile(member).read()
    except tarfile.TarError as exc:
        raise PackageError(f"Not a Común package: {exc}") from None
    listed = {}
    for line in files.get("SHA256SUMS", b"").decode("utf-8", "replace").splitlines():
        digest, _, name = line.partition("  ")
        listed[name] = digest
    if set(listed) != set(files) - {"SHA256SUMS"}:
        raise PackageError("The package's file list does not match its contents. / La lista no coincide.")
    bad = [n for n, d in listed.items() if hashlib.sha256(files[n]).hexdigest() != d]
    if bad:
        raise PackageError("Damaged files in the package: " + ", ".join(bad))
    manifest = json.loads(files["manifest.json"])
    if manifest.get("format") != FORMAT:
        raise PackageError(f"Unknown package format: {manifest.get('format')}")
    return files


def expired(manifest: dict, today: dt.date | None = None) -> list[str]:
    """Documents whose deletion date under the charter has passed."""
    today = (today or dt.date.today()).isoformat()
    return [d["file"] for d in manifest.get("documents", []) if d.get("delete_after") and d["delete_after"] < today]


def sums(files: dict[str, bytes]) -> bytes:
    return "".join(f"{hashlib.sha256(files[p]).hexdigest()}  {p}\n"
                   for p in sorted(files) if p != "SHA256SUMS").encode("utf-8")


def prune(files: dict[str, bytes], today: dt.date | None = None) -> tuple[dict[str, bytes], list[str]]:
    """The package without documents past their deletion date, and the ones removed."""
    manifest = json.loads(files["manifest.json"])
    gone = expired(manifest, today)
    if not gone:
        return files, []
    manifest["documents"] = [d for d in manifest["documents"] if d["file"] not in gone]
    kept = {p: b for p, b in files.items() if p not in gone}
    kept["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8")
    kept["SHA256SUMS"] = sums(kept)
    return kept, gone


def make(charter, storage, out_dir, today: dt.date | None = None) -> tuple[str, str, dict]:
    """Write an encrypted package into out_dir. Returns (path, passphrase, manifest)."""
    files = contents(charter, storage, today)
    secret = passphrase()
    blob = encrypt(pack(files), secret)
    slug = re.sub(r"[^a-z0-9]+", "-", charter.group.lower()).strip("-")[:40] or "grupo"
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{slug}-{(today or dt.date.today()).isoformat()}{SUFFIX}")
    with open(path, "wb") as f:
        f.write(blob)
    return path, secret, json.loads(files["manifest.json"])
