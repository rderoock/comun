"""Storage of minutes, transcripts and audio under the charter's retention rules.

With `encrypt: true`, files are AES-256-GCM encrypted with a scrypt key derived from the
passphrase. Only ids and deletion dates stay in plaintext so expired files can be purged
while locked.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import secrets
import math
import os
import re
import unicodedata
from collections import Counter
from pathlib import Path

import yaml
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .audio import to_wav
from .charter import MESES, MONTHS, Charter

MAGIC = b"CMN1"


def _now() -> dt.datetime:
    return dt.datetime.now().replace(microsecond=0)


class VaultError(Exception):
    pass


class Vault:
    """A key made from the group's passphrase. The passphrase itself is never stored."""

    CHECK = b"comun-sala"

    def __init__(self, key: bytes):
        self._aead = AESGCM(key)

    @staticmethod
    def _derive(passphrase: str, salt: bytes) -> bytes:
        return Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(passphrase.encode("utf-8"))

    @classmethod
    def exists(cls, root: Path) -> bool:
        return (Path(root) / ".vault.json").exists()

    @classmethod
    def create(cls, root: Path, passphrase: str) -> "Vault":
        if len(passphrase) < 8:
            raise VaultError("The passphrase must be at least 8 characters. / La clave debe tener al menos 8 caracteres.")
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        salt = os.urandom(16)
        vault = cls(cls._derive(passphrase, salt))
        record = {"salt": base64.b64encode(salt).decode(), "check": base64.b64encode(vault.seal(cls.CHECK)).decode()}
        (root / ".vault.json").write_text(json.dumps(record), encoding="utf-8")
        return vault

    @classmethod
    def unlock(cls, root: Path, passphrase: str) -> "Vault":
        record = json.loads((Path(root) / ".vault.json").read_text(encoding="utf-8"))
        vault = cls(cls._derive(passphrase, base64.b64decode(record["salt"])))
        try:
            if vault.open(base64.b64decode(record["check"])) != cls.CHECK:
                raise VaultError("wrong passphrase")
        except (InvalidTag, VaultError):
            raise VaultError("Wrong passphrase. / Clave incorrecta.") from None
        return vault

    @classmethod
    def ephemeral(cls) -> "Vault":
        """A random key that exists only in this program's memory (memory-only mode)."""
        return cls(AESGCM.generate_key(bit_length=256))

    def seal(self, data: bytes) -> bytes:
        nonce = os.urandom(12)
        return MAGIC + nonce + self._aead.encrypt(nonce, data, None)

    def open(self, blob: bytes) -> bytes:
        if not blob.startswith(MAGIC):
            raise VaultError("Not a Común encrypted file.")
        return self._aead.decrypt(blob[4:16], blob[16:], None)


# ---------------------------------------------------------------------------
# Search over saved minutes (no model needed to find; the model only writes the answer)
# ---------------------------------------------------------------------------

STOPWORDS = set("""
a al algo como con de del el ella ellas ellos en era es esa ese eso esta este esto fue
ha han hay la las le les lo los mas me mi muy no nos o para pero por que se si sin sobre
son su sus te tu un una uno y ya yo
the and for are was were with that this from have has had not but you your our they them
what which who when where how why can could will would should about into than then there
""".split())


def _tokens(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return [w for w in re.findall(r"[a-z0-9ñ]+", text) if len(w) > 2 and w not in STOPWORDS]


def _own_words(text: str) -> list[str]:
    """Words as the group writes them: tones, saltillo (') and long-vowel colons kept, short words too."""
    text = unicodedata.normalize("NFC", text.lower()).replace("\u2019", "'").replace("\ua78c", "'")
    return [w.strip("':") for w in re.findall(r"[\w'\u02bc:]+", text) if w.strip("':")]


def rank(question: str, docs: list[tuple[str, str]], k: int = 3) -> list[tuple[str, str, float]]:
    """BM25 ranking of (id, text) pairs against a question."""
    q = _tokens(question)
    if not q or not docs:
        return []
    toks = [_tokens(t) for _, t in docs]
    avg = sum(len(t) for t in toks) / len(toks) or 1
    df = Counter(w for t in toks for w in set(t))
    n = len(docs)
    scored = []
    for (doc_id, text), words in zip(docs, toks):
        tf = Counter(words)
        score = 0.0
        for w in q:
            if w not in tf:
                continue
            idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
            score += idf * tf[w] * 2.5 / (tf[w] + 1.5 * (0.25 + 0.75 * len(words) / avg))
        if score > 0:
            scored.append((doc_id, text, score))
    return sorted(scored, key=lambda x: x[2], reverse=True)[:k]


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

def fecha(d: dt.date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def date_en(d: dt.date) -> str:
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"


ADDON_CHOICES = ("addon", "base", "same", "neither")


def _fresh_id(folder: Path) -> str:
    """A time-stamped id no file in `folder` already uses, so two saves in one second never overwrite each other."""
    while True:
        found = dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
        if not any(folder.glob(f"{found}.*")):
            return found


class Storage:
    def __init__(self, root: str | Path, vault: Vault | None = None, always_encrypt: bool = False):
        self.root = Path(root)
        self.vault = vault
        self.always_encrypt = always_encrypt      # memory-only mode: encrypt with a key that never touches disk
        self.minutes_dir = self.root / "minutes"
        self.audio_dir = self.root / "audio"
        self.transcript_dir = self.root / "transcripts"
        self.charter_dir = self.root / "charters"
        self.samples_dir = self.root / "samples"
        self.models_dir = self.root / "models"
        self.addons_dir = self.root / "addons"
        for d in (self.minutes_dir, self.audio_dir, self.transcript_dir, self.charter_dir, self.samples_dir):
            d.mkdir(parents=True, exist_ok=True)

    def _write(self, path: Path, data: bytes, encrypt: bool) -> Path:
        if encrypt:
            if not self.vault:
                raise VaultError("The charter asks for encryption but the vault is locked.")
            path = path.with_name(path.name + ".enc")
            data = self.vault.seal(data)
        path.write_bytes(data)
        return path

    # -- saving ---------------------------------------------------------------

    def save(self, charter: Charter, session_id: str, minutes: str, tally: dict,
             transcript: list[tuple[str, str]], pcm: bytes) -> dict:
        """Save what the charter allows and return a receipt in Spanish and English."""
        created = _now()
        delete_after = (created + dt.timedelta(days=charter.retention_days)).date()
        enc = charter.encrypt or self.always_encrypt
        lock_es = " (cifrada)" if enc else ""
        lock_en = " (encrypted)" if enc else ""
        saved_es, saved_en, not_saved_es, not_saved_en, files = [], [], [], [], []

        meta = {
            "id": session_id,
            "group": charter.group,
            "created": created.isoformat(),
            "delete_after": delete_after.isoformat(),
            "decision_rule": charter.decision,
            "votes": tally,
            "charter_version": charter.version,
            "encrypted": enc,
        }
        if charter.keep_minutes:
            body = "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False) + "---\n\n" + minutes.strip() + "\n"
            path = self._write(self.minutes_dir / f"{session_id}.md", body.encode("utf-8"), enc)
            files.append(str(path))
            saved_es.append(f"El acta{lock_es}, en esta computadora. Se borra el {fecha(delete_after)}.")
            saved_en.append(f"The minutes{lock_en}, on this computer. Deleted on {date_en(delete_after)}.")
        else:
            not_saved_es.append("El acta no se guardó (la carta no lo permite).")
            not_saved_en.append("The minutes were not saved (the charter does not allow it).")

        if charter.keep_transcript and transcript:
            text = "\n".join(f"{es}\n  {en}" for es, en in transcript) + "\n"
            path = self._write(self.transcript_dir / f"{session_id}.txt", text.encode("utf-8"), enc)
            files.append(str(path))
            saved_es.append(f"Los subtítulos completos{lock_es}, en esta computadora.")
            saved_en.append(f"The full captions{lock_en}, on this computer.")
        else:
            not_saved_es.append("Los subtítulos se borraron de la memoria.")
            not_saved_en.append("The captions were erased from memory.")

        if charter.keep_audio and pcm:
            path = self._write(self.audio_dir / f"{session_id}.wav", to_wav(pcm), enc)
            files.append(str(path))
            saved_es.append(f"La grabación{lock_es}, en esta computadora.")
            saved_en.append(f"The recording{lock_en}, on this computer.")
        else:
            not_saved_es.append("No se guardó ninguna grabación.")
            not_saved_en.append("No recording was saved.")

        if saved_es:
            # The index file holds only dates, so expired files can be found and deleted while locked.
            (self.minutes_dir / f"{session_id}.json").write_text(json.dumps(
                {k: meta[k] for k in ("id", "created", "delete_after", "encrypted")}), encoding="utf-8")

        export = {
            "anyone": ("Cualquier participante puede descargar el acta.", "Any participant can download the minutes."),
            "facilitator": ("Solo la persona facilitadora puede descargar el acta.", "Only the facilitator can download the minutes."),
            "nobody": ("Nadie puede sacar el acta de esta computadora.", "No one can take the minutes off this computer."),
        }[charter.export]

        return {
            "session_id": session_id,
            "approved": True,
            "time": created.isoformat(),
            "votes": tally,
            "charter_version": charter.version,
            "saved": {"es": saved_es, "en": saved_en},
            "not_saved": {"es": not_saved_es, "en": not_saved_en},
            "files": files,                  # shown to the facilitator only
            "export": {"es": export[0], "en": export[1]},
            "downloadable": charter.keep_minutes and charter.export == "anyone",
        }

    @staticmethod
    def rejected_receipt(session_id: str, tally: dict, reason_es: str, reason_en: str, version: str = "") -> dict:
        return {
            "session_id": session_id,
            "approved": False,
            "time": _now().isoformat(),
            "votes": tally,
            "charter_version": version,
            "saved": {"es": [], "en": []},
            "not_saved": {
                "es": [reason_es, "Nada se guardó. Los subtítulos se borraron de la memoria."],
                "en": [reason_en, "Nothing was saved. The captions were erased from memory."],
            },
            "export": {"es": "", "en": ""},
            "downloadable": False,
        }

    # -- reading ----------------------------------------------------------------

    @staticmethod
    def _safe(session_id: str) -> bool:
        return bool(session_id) and session_id.replace("-", "").isalnum()

    def read_minutes(self, session_id: str) -> str | None:
        """The minutes as text, decrypted if needed. None if missing; VaultError if locked."""
        if not self._safe(session_id):
            return None
        plain = self.minutes_dir / f"{session_id}.md"
        sealed = self.minutes_dir / f"{session_id}.md.enc"
        if sealed.exists():
            if not self.vault:
                raise VaultError("These minutes are encrypted and the vault is locked.")
            return self.vault.open(sealed.read_bytes()).decode("utf-8")
        if plain.exists():
            return plain.read_text(encoding="utf-8")
        return None

    def _index(self) -> list[dict]:
        items = {}
        for path in self.minutes_dir.glob("*.json"):
            try:
                items[path.stem] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
        for path in self.minutes_dir.glob("*.md"):   # minutes saved before the index existed
            if path.stem not in items:
                meta = self._front_matter(path.read_text(encoding="utf-8"))
                items[path.stem] = {"id": path.stem, "created": meta.get("created"),
                                    "delete_after": meta.get("delete_after"), "encrypted": False}
        return sorted(items.values(), key=lambda m: str(m.get("created")), reverse=True)

    def list_minutes(self) -> list[dict]:
        return [{"id": m["id"], "created": m.get("created"), "delete_after": m.get("delete_after"),
                 "encrypted": bool(m.get("encrypted"))} for m in self._index()]

    def readable_minutes(self) -> list[tuple[str, str]]:
        """(id, text) for every saved minutes file this program can read right now."""
        out = []
        for m in self._index():
            try:
                text = self.read_minutes(m["id"])
            except (VaultError, InvalidTag):
                continue
            if text:
                out.append((m["id"], text))
        return out

    def search(self, question: str, k: int = 3) -> list[dict]:
        hits = rank(question, self.readable_minutes(), k)
        return [{"id": doc_id, "date": doc_id[:10], "text": self._strip_front_matter(text), "score": round(score, 3)}
                for doc_id, text, score in hits]

    # -- deleting -----------------------------------------------------------------

    def purge_expired(self, today: dt.date | None = None) -> list[str]:
        """Delete minutes, recordings and transcripts whose date has arrived."""
        today = today or dt.date.today()
        removed = []
        for m in self._index():
            try:
                due = dt.date.fromisoformat(str(m.get("delete_after")))
            except ValueError:
                continue
            if due <= today:
                sid = m["id"]
                for related in (self.minutes_dir / f"{sid}.md", self.minutes_dir / f"{sid}.md.enc",
                                self.minutes_dir / f"{sid}.json",
                                self.audio_dir / f"{sid}.wav", self.audio_dir / f"{sid}.wav.enc",
                                self.transcript_dir / f"{sid}.txt", self.transcript_dir / f"{sid}.txt.enc"):
                    if related.exists():
                        related.unlink()
                removed.append(sid)
        return removed

    # -- emergencies ------------------------------------------------------------------

    def lock(self):
        """Forget the key. Encrypted files stay on disk and need the passphrase (and a restart) to read."""
        self.vault = None

    def destroy(self) -> int:
        """Destroy the key record and every saved file. Returns how many files were deleted.

        Deleting the key record is what matters: without its salt, no passphrase can rebuild the key,
        so encrypted files that a flash drive keeps in hidden copies stay unreadable. Files saved
        without encryption are deleted, but a flash drive may keep traces of them.
        """
        self.vault = None
        count = 0
        record = self.root / ".vault.json"
        if record.exists():
            record.unlink()
            count += 1
        for folder in (self.minutes_dir, self.audio_dir, self.transcript_dir, *self.samples_dir.glob("*/"),
                       *self.models_dir.glob("*/"), *self.addons_dir.glob("*/")):
            for path in folder.iterdir():
                if path.is_file():
                    path.unlink()
                    count += 1
        return count

    # -- language samples ----------------------------------------------------------

    def keep_charter(self, charter: Charter) -> None:
        """A copy of the charter in force, so the drive carries its own rules (Aprende reads it)."""
        (self.root / "charter.md").write_text(Path(charter.path).read_text(encoding="utf-8"), encoding="utf-8")

    def save_sample(self, language: str, wav: bytes, text: str, encrypt: bool, train: bool = False,
                    translation: str = "", translation_language: str = "", teach: bool = False) -> str:
        """A short recording and what was said, for testing a speech model. Encrypted like minutes.

        `train` records that the person also agreed to the group training its own model on it. A
        `translation` is kept only with `teach`: the person agreed that the pair may teach the text model.
        """
        folder = self.samples_dir / language
        folder.mkdir(parents=True, exist_ok=True)
        sample_id = _fresh_id(folder)
        encrypt = encrypt or self.always_encrypt
        self._write(folder / f"{sample_id}.wav", wav, encrypt)
        self._write(folder / f"{sample_id}.txt", text.encode("utf-8"), encrypt)
        uses = ["test", "train"] if train else ["test"]
        meta = {"uses": uses, "created": _now().isoformat()}
        if teach and translation.strip():
            uses.append("text")
            meta["translation"] = {"language": translation_language, "text": translation.strip()}
        self._write(folder / f"{sample_id}.json", json.dumps(meta).encode("utf-8"), encrypt)
        return sample_id

    def sample_uses(self, language: str, sample_id: str) -> list[str]:
        """What the person recorded agreed to. Samples saved before this existed are test-only."""
        if not (self._safe(sample_id) and self._safe(language.replace("_", ""))):
            return []
        plain = self.samples_dir / language / f"{sample_id}.json"
        sealed = plain.with_name(plain.name + ".enc")
        if sealed.exists():
            if not self.vault:
                raise VaultError("Locked.")
            raw = self.vault.open(sealed.read_bytes())
        elif plain.exists():
            raw = plain.read_bytes()
        else:
            return ["test"]
        return list(json.loads(raw).get("uses", ["test"]))

    def _sample_meta(self, language: str, sample_id: str) -> dict:
        plain = self.samples_dir / language / f"{sample_id}.json"
        raw = self._read(plain)
        return json.loads(raw) if raw else {}

    def translation_pairs(self, translation_language: str | None = None) -> list[dict]:
        """Samples whose person agreed that they may teach the text model: what was said, and its translation."""
        out = []
        for s in self.list_samples():
            try:
                meta = self._sample_meta(s["language"], s["id"])
                if "text" not in meta.get("uses", []) or "translation" not in meta:
                    continue
                tr = meta["translation"]
                if translation_language and tr.get("language") != translation_language:
                    continue
                said = self.read_sample(s["language"], s["id"])
            except (VaultError, InvalidTag):
                continue
            if said:
                out.append({"id": s["id"], "language": s["language"], "text": said[1],
                            "translation": tr["text"], "translation_language": tr.get("language")})
        return out

    def translation_examples(self, text: str, translation_language: str, k: int = 8) -> list[tuple[str, str]]:
        """The group's pairs that share the most words with `text`, for a translation request."""
        pairs = self.translation_pairs(translation_language)
        words = [set(_own_words(p["text"])) for p in pairs]
        df = Counter(w for ws in words for w in ws)
        asked = set(_own_words(text))
        scored = [(sum(math.log(1 + len(pairs) / df[w]) for w in ws & asked), i) for i, ws in enumerate(words)]
        best = sorted((x for x in scored if x[0] > 0), reverse=True)[:k]
        return [(pairs[i]["text"], pairs[i]["translation"]) for _, i in best]

    def list_samples(self) -> list[dict]:
        out = []
        for folder in sorted(self.samples_dir.glob("*/")):
            for wav in sorted(folder.glob("*.wav*")):
                sample_id = wav.name.split(".")[0]
                out.append({"id": sample_id, "language": folder.name, "encrypted": wav.name.endswith(".enc")})
        return out

    def read_sample(self, language: str, sample_id: str) -> tuple[bytes, str] | None:
        if not (self._safe(sample_id) and self._safe(language.replace("_", ""))):
            return None
        folder = self.samples_dir / language
        parts = []
        for name in (f"{sample_id}.wav", f"{sample_id}.txt"):
            plain, sealed = folder / name, folder / (name + ".enc")
            if sealed.exists():
                if not self.vault:
                    raise VaultError("Locked.")
                parts.append(self.vault.open(sealed.read_bytes()))
            elif plain.exists():
                parts.append(plain.read_bytes())
            else:
                return None
        return parts[0], parts[1].decode("utf-8")

    # -- the group's own models (written by Aprende) -------------------------------

    def _read(self, path: Path) -> bytes | None:
        sealed = path.with_name(path.name + ".enc")
        if sealed.exists():
            if not self.vault:
                raise VaultError("Locked.")
            return self.vault.open(sealed.read_bytes())
        return path.read_bytes() if path.exists() else None

    def list_models(self) -> list[dict]:
        """Reports of the models Aprende trained, newest first, without the per-sample details.

        `withdrawn` counts samples a model was trained on that have since been deleted or lost their
        training consent. A model can't forget them, so it shouldn't be proposed again.
        """
        out = []
        for folder in sorted(self.models_dir.glob("*/")):
            consented = {s["id"] for s in self.list_samples() if s["language"] == folder.name
                         and "train" in self.sample_uses(folder.name, s["id"])}
            for path in sorted(folder.glob("*.json*"), reverse=True):
                model_id = path.name.split(".")[0]
                if not self._safe(model_id):
                    continue
                report = json.loads(self._read(folder / f"{model_id}.json") or b"{}")
                out.append({"id": model_id, "language": folder.name, "base": report.get("base"),
                            "created": report.get("created"), "samples": len(report.get("trained_on", [])),
                            "held_out": len(report.get("held_out", [])),
                            "withdrawn": sum(1 for i in report.get("trained_on", []) if i not in consented),
                            "before": report.get("before", {}).get("cer"), "after": report.get("after", {}).get("cer")})
        return out

    def read_model_weights(self, language: str, model_id: str) -> bytes | None:
        if not (self._safe(model_id) and self._safe(language.replace("_", ""))):
            return None
        return self._read(self.models_dir / language / f"{model_id}.pt")

    # -- translation add-ons (trained by Aprende, loaded into the text model) -----------

    def _seal_addons(self) -> bool:
        return self.vault is not None or self.always_encrypt

    def save_addon(self, language: str, gguf: bytes, report: dict) -> str:
        """Write a trained add-on and its report to addons/<language>/. Returns its id."""
        folder = self.addons_dir / language
        folder.mkdir(parents=True, exist_ok=True)
        addon_id = _fresh_id(folder)
        seal = self._seal_addons()
        self._write(folder / f"{addon_id}.gguf", gguf, seal)
        self._write(folder / f"{addon_id}.json", json.dumps(report, ensure_ascii=False, indent=1).encode("utf-8"), seal)
        return addon_id

    def addon_report(self, language: str, addon_id: str) -> dict | None:
        if not (self._safe(addon_id) and self._safe(language.replace("_", ""))):
            return None
        raw = self._read(self.addons_dir / language / f"{addon_id}.json")
        return json.loads(raw) if raw else None

    def read_addon(self, language: str, addon_id: str) -> bytes | None:
        if not (self._safe(addon_id) and self._safe(language.replace("_", ""))):
            return None
        return self._read(self.addons_dir / language / f"{addon_id}.gguf")

    def addon_ratings(self, language: str, addon_id: str) -> list[dict]:
        raw = self._read(self.addons_dir / language / f"{addon_id}.ratings.json") if self._safe(addon_id) else None
        return json.loads(raw) if raw else []

    def rate_addon(self, language: str, addon_id: str, item: str, choice: str) -> None:
        """One speaker verdict on one held-out sentence: addon | base | same | neither. A sentence is rated once."""
        if choice not in ADDON_CHOICES or not (self._safe(addon_id) and self._safe(language.replace("_", ""))):
            raise ValueError("Not a verdict.")
        rows = [r for r in self.addon_ratings(language, addon_id) if r["item"] != item] + [{"item": item, "choice": choice}]
        self._write(self.addons_dir / language / f"{addon_id}.ratings.json", json.dumps(rows).encode("utf-8"),
                    self._seal_addons())

    def list_addons(self) -> list[dict]:
        """Reports of the add-ons Aprende trained, newest first: what was trained on, the automatic score,
        and what speakers said. `withdrawn` counts pairs it learned from that have since been deleted or
        lost their consent; an add-on can't forget them, so it shouldn't be proposed."""
        current = {p["id"] for p in self.translation_pairs()}
        out = []
        for folder in sorted(self.addons_dir.glob("*/")):
            for path in sorted(folder.glob("*.json*"), reverse=True):
                addon_id = path.name.split(".")[0]
                if not self._safe(addon_id) or ".ratings." in path.name:
                    continue
                report = self.addon_report(folder.name, addon_id)
                if not report:
                    continue
                tally = Counter(r["choice"] for r in self.addon_ratings(folder.name, addon_id))
                out.append({"id": addon_id, "language": folder.name, "into": report.get("into"),
                            "base": report.get("base"), "created": report.get("created"),
                            "pairs": len(report.get("trained_on", [])), "held_out": len(report.get("held_out", [])),
                            "withdrawn": sum(1 for i in report.get("trained_on", []) if i not in current),
                            "before": report.get("before", {}).get("chrf"), "after": report.get("after", {}).get("chrf"),
                            "rated": dict(tally)})
        return out

    def delete_sample(self, language: str, sample_id: str) -> bool:
        if not (self._safe(sample_id) and self._safe(language.replace("_", ""))):
            return False
        found = list((self.samples_dir / language).glob(f"{sample_id}.*"))
        for path in found:
            path.unlink()
        return bool(found)

    # -- helpers --------------------------------------------------------------------

    @staticmethod
    def _front_matter(text: str) -> dict:
        if not text.startswith("---"):
            return {}
        try:
            return yaml.safe_load(text.split("\n---", 1)[0][3:]) or {}
        except yaml.YAMLError:
            return {}

    @staticmethod
    def _strip_front_matter(text: str) -> str:
        if text.startswith("---"):
            parts = text.split("\n---", 1)
            if len(parts) == 2:
                return parts[1].lstrip("-").strip()
        return text.strip()
