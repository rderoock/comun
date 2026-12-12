"""Charter parsing, validation and amendment.

A charter is Markdown with YAML front matter. The YAML is enforced; the Markdown is the
group's own text.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from .prompts import LANGUAGE_NAMES, WELL_SUPPORTED, Word, fold, language_name, words_in  # noqa: F401

MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December")


LANGUAGE_CODE = re.compile(r"^[a-z]{2,3}(_[A-Z][a-z]{3})?$")     # es, haw, jmx_Latn


def _languages(value, source: str) -> tuple[str, ...]:
    if value in (None, ""):
        return ()
    if not isinstance(value, list):
        raise CharterError("'languages' must be a list, like [en, jmx_Latn].")
    out = []
    for code in value:
        code = str(code).strip()
        if not LANGUAGE_CODE.match(code):
            raise CharterError(f"'{code}' is not a language code (like 'es' or 'jmx_Latn').")
        if code != source and code not in out:
            out.append(code)
    return tuple(out)


def _names(value) -> tuple[tuple[str, str], ...]:
    """names: {ood_Latn: "O'odham ñi'okĭ"} -> sorted pairs. The group's own name for a language."""
    if value in (None, ""):
        return ()
    if not isinstance(value, dict):
        raise CharterError("'names' must map a language code to a name, like {ood_Latn: \"O'odham ñi'okĭ\"}.")
    out = {}
    for code, name in value.items():
        code, name = str(code).strip(), str(name or "").strip()
        if not LANGUAGE_CODE.match(code):
            raise CharterError(f"'{code}' is not a language code (like 'es' or 'jmx_Latn').")
        if not 0 < len(name) <= 60:
            raise CharterError(f"The name for {code} must be 1 to 60 characters.")
        out[code] = name
    return tuple(sorted(out.items()))


MODEL_ID = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{4}$")    # as Aprende names them: 20261211-031500-ab12


def _models(value, setting: str = "speech_models") -> tuple[tuple[str, str], ...]:
    """speech_models or text_addons: {jmx_Latn: 20261211-031500-ab12} -> sorted pairs."""
    if value in (None, ""):
        return ()
    if not isinstance(value, dict):
        raise CharterError(f"'{setting}' must map a language to a model, like {{jmx_Latn: 20261211-031500-ab12}}.")
    out = {}
    for code, model_id in value.items():
        code, model_id = str(code).strip(), str(model_id).strip()
        if not (LANGUAGE_CODE.match(code) and "_" in code):
            raise CharterError(f"'{code}': group models and add-ons are for Omnilingual languages, like jmx_Latn.")
        if not MODEL_ID.match(model_id):
            raise CharterError(f"'{model_id}' is not a model id from Aprende.")
        out[code] = model_id
    return tuple(sorted(out.items()))


DECISIONS = ("consensus", "majority", "facilitator")
AMEND_RULES = ("consensus", "majority")
WHO = ("anyone", "facilitator", "nobody")
# What members may carry to their own devices in the group's package (for Morral)
CARRY = {"nothing": set(), "words": {"words"}, "minutes": {"words", "minutes"},
         "speech": {"words", "speech", "addons"}, "all": {"words", "minutes", "speech", "addons"}}

# Settings the group may change by vote from the meeting page. Languages and encryption
# need a restart of the models or a passphrase, so they are changed by editing the file.
AMENDABLE = ("keep_audio", "keep_transcript", "keep_minutes", "retention_days",
             "decision", "export", "ask_records", "amendments", "words", "workshop", "samples", "training", "translations", "speech_models", "text_addons", "carry")

MAX_WORDS = 500
SHOWN_WORDS = 15     # how many of the group's words the rules list names before "and N more"


class CharterError(ValueError):
    pass


def _words(value) -> tuple[Word, ...]:
    """Read the words list: each item is 'term' or 'term = translation' (or a one-line mapping)."""
    if value in (None, ""):
        return ()
    if not isinstance(value, list):
        raise CharterError("'words' must be a list, one word per line starting with '- '.")
    out, seen = [], set()
    for item in value:
        if isinstance(item, dict) and len(item) == 1:
            term, translation = next(iter(item.items()))
        elif isinstance(item, (str, int, float)):
            term, _, translation = str(item).partition("=")
        else:
            raise CharterError(f"Could not read this word: {item!r}. Write 'word' or 'word = translation'.")
        term, translation = str(term).strip(), str(translation or "").strip()
        if not term:
            continue
        if len(term) > 80 or len(translation) > 120 or "\n" in term + translation:
            raise CharterError(f"'{term[:40]}' is too long for the words list.")
        if fold(term) in seen:
            raise CharterError(f"'{term}' is in the words list twice.")
        seen.add(fold(term))
        out.append(Word(term, translation))
    if len(out) > MAX_WORDS:
        raise CharterError(f"The words list can hold up to {MAX_WORDS} words.")
    return tuple(out)


@dataclass(frozen=True)
class Charter:
    group: str
    source_language: str
    target_language: str
    keep_audio: bool
    keep_transcript: bool
    keep_minutes: bool
    retention_days: int
    decision: str
    export: str
    ask_records: str
    amendments: str
    encrypt: bool
    https: bool
    join_code: bool
    facilitator_from_phone: bool
    destroy_key: bool
    memory_only: bool
    auto_lock_minutes: float
    text: str
    path: str
    version: str
    words: tuple[Word, ...] = ()
    workshop: str = "facilitator"     # who may use the model to translate and write: anyone | facilitator | nobody
    languages: tuple[str, ...] = ()   # other languages the facilitator may pick for a meeting
    samples: bool = False             # keep short voice samples, with consent, to test speech models
    training: bool = False            # samples may also train the group's own model, if each person agrees
    translations: bool = False        # samples may carry a translation that, with consent, teaches the text model
    speech_models: tuple[tuple[str, str], ...] = ()   # (language, model id): the group's own models, chosen by vote
    text_addons: tuple[tuple[str, str], ...] = ()     # (language, add-on id): translation add-ons for the text model, by vote
    names: tuple[tuple[str, str], ...] = ()   # (language, name): what the group calls its languages
    carry: str = "nothing"            # what members may carry to their own devices: see CARRY

    def language_name(self, code: str) -> dict:
        """The group's own name for a language if it gave one, otherwise the standard one."""
        own = dict(self.names).get(code)
        return {"es": own, "en": own} if own else language_name(code)

    def carried(self) -> set[str]:
        return set(CARRY[self.carry])

    def speech_model(self, language: str) -> str | None:
        return dict(self.speech_models).get(language)

    def text_addon(self, language: str) -> str | None:
        return dict(self.text_addons).get(language)

    def meeting_languages(self) -> list[str]:
        return [self.source_language, *self.languages]

    @property
    def drafts_minutes(self) -> bool:
        """Minutes are drafted only in languages the local model handles well."""
        return self.source_language in WELL_SUPPORTED

    def settings(self) -> dict:
        return {name: getattr(self, name) for name in (
            "group", "source_language", "target_language", "keep_audio", "keep_transcript",
            "keep_minutes", "retention_days", "decision", "export", "ask_records", "amendments", "encrypt",
            "https", "join_code", "facilitator_from_phone", "destroy_key", "memory_only", "auto_lock_minutes")} | {
            "words": [w.line() for w in self.words], "workshop": self.workshop,
            "languages": list(self.languages), "samples": self.samples, "training": self.training,
            "translations": self.translations,
            "speech_models": dict(self.speech_models), "text_addons": dict(self.text_addons),
            "names": dict(self.names), "carry": self.carry}

    def rules(self) -> list[dict]:
        """One statement per rule, in Spanish and English."""
        src = self.language_name(self.source_language)
        if self.target_language == "none":
            lang_rule = {"key": "languages",
                         "es": f"Subtítulos en {src['es']}, sin traducción automática. Nada sale de este cuarto.",
                         "en": f"Captions in {src['en']}, with no machine translation. Nothing leaves this room."}
        else:
            tgt = self.language_name(self.target_language)
            lang_rule = {"key": "languages",
                         "es": f"Subtítulos en {src['es']}, con {tgt['es']} debajo. Nada sale de este cuarto.",
                         "en": f"Captions in {src['en']}, with {tgt['en']} underneath. Nothing leaves this room."}
        if self.languages:
            names = [self.language_name(c) for c in self.meeting_languages()]
            lang_rule = dict(lang_rule)
            either = lambda words, word: ", ".join(words[:-1]) + f" {word} " + words[-1]   # noqa: E731
            lang_rule["es"] += " La reunión puede ser en " + either([n["es"] for n in names], "o") + "."
            lang_rule["en"] += " Meetings can be held in " + either([n["en"] for n in names], "or") + "."
        out = [lang_rule, {
            "key": "keep_audio",
            "es": "Se guarda una grabación de la reunión." if self.keep_audio else "No se guarda ninguna grabación.",
            "en": "A recording of the meeting is saved." if self.keep_audio else "No recording is saved.",
        }, {
            "key": "keep_transcript",
            "es": "Los subtítulos completos se guardan." if self.keep_transcript else "Los subtítulos se borran al terminar.",
            "en": "The full captions are saved." if self.keep_transcript else "Captions are erased at the end.",
        }]
        if self.keep_minutes:
            how = {
                "consensus": ("por consenso (ningún bloqueo)", "by consensus (no blocks)"),
                "majority": ("por mayoría", "by majority"),
                "facilitator": ("por la persona facilitadora", "by the facilitator"),
            }[self.decision]
            out.append({
                "key": "keep_minutes",
                "es": f"El acta se guarda solo si se aprueba {how[0]}, y se borra a los {self.retention_days} días.",
                "en": f"Minutes are saved only if approved {how[1]}, and are deleted after {self.retention_days} days.",
            })
        else:
            out.append({"key": "keep_minutes", "es": "No se guarda el acta.", "en": "Minutes are not saved."})
        export = {
            "anyone": ("Cualquier participante puede llevarse una copia del acta.", "Any participant can take a copy of the minutes."),
            "facilitator": ("Solo la persona facilitadora puede sacar una copia del acta.", "Only the facilitator can take a copy of the minutes."),
            "nobody": ("Nadie puede sacar el acta de esta computadora.", "No one can take the minutes off this computer."),
        }[self.export]
        out.append({"key": "export", "es": export[0], "en": export[1]})
        ask = {
            "anyone": ("Cualquier participante puede hacer preguntas sobre las actas guardadas.", "Any participant can ask questions about saved minutes."),
            "facilitator": ("Solo la persona facilitadora puede hacer preguntas sobre las actas guardadas.", "Only the facilitator can ask questions about saved minutes."),
            "nobody": ("Nadie puede hacer preguntas sobre las actas guardadas.", "No one can ask questions about saved minutes."),
        }[self.ask_records]
        out.append({"key": "ask_records", "es": ask[0], "en": ask[1]})
        if self.memory_only:
            out.append({"key": "encrypt",
                        "es": "Lo que existe durante la reunión se cifra con una clave que nunca toca el disco.",
                        "en": "What exists during the meeting is encrypted with a key that never touches disk."})
        else:
            out.append({
                "key": "encrypt",
                "es": "Lo guardado está cifrado con la clave del grupo." if self.encrypt else "Lo guardado no está cifrado.",
                "en": "What is saved is encrypted with the group's passphrase." if self.encrypt else "What is saved is not encrypted.",
            })
        if self.memory_only:
            out.append({"key": "memory_only",
                        "es": "Nada se escribe en el disco: todo desaparece al apagar el programa.",
                        "en": "Nothing is written to disk: everything disappears when the program stops."})
        if self.https:
            out.append({"key": "https", "es": "La conexión entre los teléfonos y esta computadora va cifrada.",
                        "en": "The connection between phones and this computer is encrypted."})
        if self.join_code:
            out.append({"key": "join_code", "es": "Para entrar hay que escribir el código que se ve en la sala.",
                        "en": "To join, you type the code shown in the room."})
        if not self.facilitator_from_phone:
            out.append({"key": "facilitator_from_phone", "es": "La reunión solo se controla desde esta computadora.",
                        "en": "The meeting is controlled only from this computer."})
        if self.destroy_key:
            out.append({"key": "destroy_key", "es": "En una emergencia, la clave se puede destruir y nada guardado se podrá leer.",
                        "en": "In an emergency, the key can be destroyed so nothing saved can be read."})
        workshop = {
            "anyone": ("Cualquier participante puede usar el taller: el modelo de esta computadora ayuda a traducir "
                       "y escribir, y nada de eso se guarda.",
                       "Any participant can use the workshop: the model on this computer helps translate and write, "
                       "and none of it is saved."),
            "facilitator": ("Solo la persona facilitadora usa el taller para traducir y escribir; nada de eso se guarda.",
                            "Only the facilitator uses the workshop to translate and write; none of it is saved."),
            "nobody": ("El taller para traducir y escribir está apagado.",
                       "The workshop for translating and writing is off."),
        }[self.workshop]
        out.append({"key": "workshop", "es": workshop[0], "en": workshop[1]})
        carry = self.carried()
        if not carry:
            out.append({"key": "carry", "es": "Nada de estas reuniones se lleva a dispositivos personales.",
                        "en": "Nothing from these meetings goes to personal devices."})
        else:
            es = {"words": "las palabras del grupo", "minutes": "las actas aprobadas, hasta su fecha de borrado",
                  "speech": "los modelos de voz del grupo"}
            en = {"words": "the group's words", "minutes": "the approved minutes, until they are due for deletion",
                  "speech": "the group's speech models"}
            order = [k for k in ("words", "minutes", "speech") if k in carry]
            out.append({"key": "carry",
                        "es": "La persona facilitadora puede hacer un paquete cifrado para Morral con "
                              + ", ".join(es[k] for k in order) + ".",
                        "en": "The facilitator can make an encrypted package for Morral with "
                              + ", ".join(en[k] for k in order) + "."})
        out.append({"key": "samples",
                    "es": "Se pueden guardar muestras cortas de voz, con permiso de cada persona, para probar el modelo."
                    if self.samples else "No se guardan muestras de voz.",
                    "en": "Short voice samples can be kept, with each person's permission, to test the model."
                    if self.samples else "No voice samples are kept."})
        if self.samples:
            out.append({"key": "training",
                        "es": "Las muestras pueden entrenar un modelo propio del grupo, si la persona grabada lo permite."
                        if self.training else "Las muestras no se usan para entrenar ningún modelo.",
                        "en": "Samples can train the group's own model, if the person recorded agrees."
                        if self.training else "Samples are not used to train any model."})
            if self.translations:
                out.append({"key": "translations",
                            "es": "Una muestra puede llevar su traducción. Con permiso de la persona, esos pares enseñan "
                                  "la lengua del grupo al modelo de texto.",
                            "en": "A sample can carry its translation. With the person's consent, those pairs teach the "
                                  "text model the group's language."})
        for code in self.meeting_languages():
            if "_" not in code:
                continue
            model_id, name = self.speech_model(code), self.language_name(code)
            if model_id:
                day = dt.date(int(model_id[:4]), int(model_id[4:6]), int(model_id[6:8]))
                es = (f"En {name['es']}, los subtítulos usan el modelo propio del grupo "
                      f"(entrenado el {day.day} de {MESES[day.month - 1]} de {day.year}, {model_id}).")
                en = (f"In {name['en']}, captions use the group's own model "
                      f"(trained {MONTHS[day.month - 1]} {day.day}, {day.year}, {model_id}).")
            else:
                es = f"En {name['es']}, los subtítulos usan el modelo de Meta sin cambios."
                en = f"In {name['en']}, captions use Meta's model as it comes."
            out.append({"key": f"speech_model:{code}", "es": es, "en": en})
        for code in self.meeting_languages() if self.translations else ():
            if "_" not in code:
                continue
            addon_id, name = self.text_addon(code), self.language_name(code)
            if addon_id:
                day = dt.date(int(addon_id[:4]), int(addon_id[4:6]), int(addon_id[6:8]))
                es = (f"Para traducir desde y hacia {name['es']}, el taller usa el complemento del grupo "
                      f"(entrenado el {day.day} de {MESES[day.month - 1]} de {day.year}, {addon_id}).")
                en = (f"To translate from and into {name['en']}, the workshop uses the group's add-on "
                      f"(trained {MONTHS[day.month - 1]} {day.day}, {day.year}, {addon_id}).")
            else:
                es = f"Para traducir desde y hacia {name['es']}, el taller usa el modelo de texto sin cambios."
                en = f"To translate from and into {name['en']}, the workshop uses the text model as it comes."
            out.append({"key": f"text_addon:{code}", "es": es, "en": en})
        if self.words:
            named = ", ".join(w.shown() for w in self.words[:SHOWN_WORDS])
            more = len(self.words) - SHOWN_WORDS
            out.append({
                "key": "words",
                "es": f"El grupo escribe a su manera estas palabras: {named}" + (f", y {more} más." if more > 0 else "."),
                "en": f"The group writes these words its own way: {named}" + (f", and {more} more." if more > 0 else "."),
            })
        amend = {"consensus": ("por consenso", "by consensus"), "majority": ("por mayoría", "by majority")}[self.amendments]
        out.append({
            "key": "amendments",
            "es": f"El grupo cambia estas reglas {amend[0]}.",
            "en": f"The group changes these rules {amend[1]}.",
        })
        return out

    def summary(self) -> dict:
        return {"group": self.group, "version": self.version, "rules": self.rules()}


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def _split_front_matter(raw: str) -> tuple[dict, str]:
    if not raw.startswith("---"):
        raise CharterError("The charter must start with a settings block between '---' lines.")
    parts = raw.split("\n---", 1)
    if len(parts) != 2:
        raise CharterError("Could not find the closing '---' line of the settings block.")
    head = parts[0][3:]
    body = parts[1].lstrip("-").lstrip("\n")
    try:
        settings = yaml.safe_load(head) or {}
    except yaml.YAMLError as exc:
        raise CharterError(f"The settings block has a typing error: {exc}") from exc
    if not isinstance(settings, dict):
        raise CharterError("The settings block must be a list of 'name: value' lines.")
    return settings, body


def _choice(value, allowed, name, default):
    value = str(value if value is not None else default).strip().lower()
    if value not in allowed:
        raise CharterError(f"'{name}' must be one of: {', '.join(allowed)}.")
    return value


def from_settings(settings: dict, body: str = "", path: str = "", version: str = "") -> Charter:
    """Build and validate a charter from settings (files and proposed changes)."""

    def section(name: str) -> dict:
        value = settings.get(name, {}) or {}
        if not isinstance(value, dict):
            raise CharterError(f"'{name}' must contain indented settings.")
        return value

    audio, transcript, minutes = section("audio"), section("transcript"), section("minutes")
    records, storage, security = section("records"), section("storage"), section("security")
    try:
        retention = int(minutes.get("retention_days", 90))
    except (TypeError, ValueError) as exc:
        raise CharterError("'retention_days' must be a whole number.") from exc
    if not 1 <= retention <= 3650:
        raise CharterError("'retention_days' must be between 1 and 3650.")
    charter = Charter(
        group=str(settings.get("group", "Sala Común")),
        source_language=str(settings.get("source_language", "es")),
        target_language=str(settings.get("target_language", "en")),
        languages=_languages(settings.get("languages"), str(settings.get("source_language", "es"))),
        keep_audio=bool(audio.get("keep", False)),
        keep_transcript=bool(transcript.get("keep", False)),
        keep_minutes=bool(minutes.get("keep", True)),
        retention_days=retention,
        decision=_choice(settings.get("decision"), DECISIONS, "decision", "consensus"),
        export=_choice(settings.get("export"), WHO, "export", "facilitator"),
        ask_records=_choice(records.get("ask"), WHO, "records: ask", "facilitator"),
        amendments=_choice(settings.get("amendments"), AMEND_RULES, "amendments", "consensus"),
        encrypt=bool(storage.get("encrypt", False)),
        https=bool(security.get("https", False)),
        join_code=bool(security.get("join_code", False)),
        facilitator_from_phone=bool(security.get("facilitator_from_phone", True)),
        destroy_key=bool(security.get("destroy_key", False)),
        memory_only=bool(storage.get("memory_only", False)),
        auto_lock_minutes=_minutes(security.get("auto_lock_minutes", 0)),
        text=body,
        path=path,
        version=version,
        words=_words(settings.get("words")),
        workshop=_choice(settings.get("workshop"), WHO, "workshop", "facilitator"),
        samples=bool(settings.get("samples", False)),
        training=bool(settings.get("training", False)) and bool(settings.get("samples", False)),
        translations=bool(settings.get("translations", False)) and bool(settings.get("samples", False)),
        speech_models=_models(settings.get("speech_models")),
        text_addons=_models(settings.get("text_addons"), "text_addons"),
        names=_names(settings.get("names")),
        carry=_choice(settings.get("carry"), tuple(CARRY), "carry", "nothing"),
    )
    if "minutes" in charter.carried() and charter.export == "nobody":
        raise CharterError("'carry' includes the minutes, but 'export: nobody' says no one can take them off "
                           "this computer. Change one of the two.")
    stray = [code for code, _ in charter.speech_models if code not in charter.meeting_languages()]
    if stray:
        raise CharterError(f"speech_models names {', '.join(stray)}, which is not one of the charter's languages.")
    stray = [code for code, _ in charter.text_addons if code not in charter.meeting_languages()]
    if stray:
        raise CharterError(f"text_addons names {', '.join(stray)}, which is not one of the charter's languages.")
    if charter.text_addons and not charter.translations:
        raise CharterError("text_addons needs 'translations: true': the add-ons are trained on the group's translations.")
    return charter


def _minutes(value) -> float:
    try:
        value = float(value or 0)
    except (TypeError, ValueError) as exc:
        raise CharterError("'auto_lock_minutes' must be a number (0 means never).") from exc
    if value < 0:
        raise CharterError("'auto_lock_minutes' cannot be negative.")
    return value


def load_charter(path: str | Path) -> Charter:
    path = Path(path)
    raw = path.read_text(encoding="utf-8")
    settings, body = _split_front_matter(raw)
    version = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]
    return from_settings(settings, body, str(path), version)


# ---------------------------------------------------------------------------
# Changing
# ---------------------------------------------------------------------------

def proposed(current: Charter, changes: dict) -> Charter:
    """The charter as it would read with `changes` applied. Raises CharterError if invalid."""
    unknown = set(changes) - set(AMENDABLE)
    if unknown:
        raise CharterError(f"These settings can only be changed in the file: {', '.join(sorted(unknown))}.")
    values = current.settings() | changes
    as_settings = {
        "group": values["group"],
        "source_language": values["source_language"],
        "target_language": values["target_language"],
        "audio": {"keep": _bool(values["keep_audio"])},
        "transcript": {"keep": _bool(values["keep_transcript"])},
        "minutes": {"keep": _bool(values["keep_minutes"]), "retention_days": values["retention_days"]},
        "decision": values["decision"],
        "export": values["export"],
        "records": {"ask": values["ask_records"]},
        "storage": {"encrypt": values["encrypt"], "memory_only": values["memory_only"]},
        "security": {"https": values["https"], "join_code": values["join_code"],
                     "facilitator_from_phone": values["facilitator_from_phone"],
                     "destroy_key": values["destroy_key"], "auto_lock_minutes": values["auto_lock_minutes"]},
        "amendments": values["amendments"],
        "words": list(values["words"]),
        "workshop": values["workshop"],
        "languages": list(values["languages"]),
        "samples": _bool(values["samples"]),
        "training": _bool(values["training"]),
        "translations": _bool(values["translations"]),
        "speech_models": values["speech_models"],
        "text_addons": values["text_addons"],
        "names": values["names"],
        "carry": values["carry"],
    }
    return from_settings(as_settings, current.text, current.path, current.version)


def _bool(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "1", "sí", "si")
    return bool(value)


def differences(old: Charter, new: Charter) -> list[dict]:
    """The rules that read differently after a change, old and new, in both languages."""
    before = {r["key"]: r for r in old.rules()}
    out = []
    for rule in new.rules():
        prev = before.get(rule["key"])
        if rule["key"] != "words" and prev and (prev["es"] != rule["es"]):
            out.append({"key": rule["key"], "old": {"es": prev["es"], "en": prev["en"]},
                        "new": {"es": rule["es"], "en": rule["en"]}})
    if old.words != new.words:
        out.append(_word_changes(old, new, before.get("words")))
    return out


def _word_changes(old: Charter, new: Charter, old_rule: dict | None) -> dict:
    """Added, changed and removed glossary terms."""
    was = {fold(w.term): w for w in old.words}
    now = {fold(w.term): w for w in new.words}
    added = [w.shown() for k, w in now.items() if k not in was]
    removed = [w.shown() for k, w in was.items() if k not in now]
    changed = [w.shown() for k, w in now.items() if k in was and was[k] != w]
    es, en = [], []
    if added:
        es.append(f"Se agrega: {', '.join(added)}.")
        en.append(f"Added: {', '.join(added)}.")
    if changed:
        es.append(f"Cambia: {', '.join(changed)}.")
        en.append(f"Changed: {', '.join(changed)}.")
    if removed:
        es.append(f"Se quita: {', '.join(removed)}.")
        en.append(f"Removed: {', '.join(removed)}.")
    old_text = old_rule or {"es": "El grupo no tiene palabras propias en la lista.",
                            "en": "The group has no words of its own on the list."}
    return {"key": "words", "old": {"es": old_text["es"], "en": old_text["en"]},
            "new": {"es": " ".join(es), "en": " ".join(en)}}


SETTINGS_TEMPLATE = """---
# Sala Común charter / Carta del grupo
# The software reads the settings below and enforces them.
# El programa lee estos ajustes y los hace cumplir.
# Last changed / Último cambio: {changed}

group: {group}

# Language spoken in the meeting, and the language of the second caption line.
# Changing these needs a restart of the speech model.
# Idioma que se habla en la reunión, y el idioma de la segunda línea de subtítulos.
source_language: {source_language}
target_language: {target_language}
# Other languages a meeting can be in; the facilitator picks before starting. / Otros idiomas posibles.
languages: {languages}
# What the group calls its languages, in its own words: {{ood_Latn: "O'odham ñi'okĭ"}}
# Cómo nombra el grupo sus lenguas, con sus propias palabras.
names: {names}

audio:
  keep: {keep_audio}          # save a recording / guardar una grabación

transcript:
  keep: {keep_transcript}          # save the full captions / guardar los subtítulos completos

minutes:
  keep: {keep_minutes}           # save the approved minutes / guardar el acta aprobada
  retention_days: {retention_days}   # delete saved minutes after this many days / borrar el acta después de estos días

# How the group approves the minutes: consensus | majority | facilitator
# Cómo aprueba el grupo el acta: consenso | mayoría | facilitación
decision: {decision}

# Who can take a copy of saved minutes off this computer: anyone | facilitator | nobody
# Quién puede sacar una copia del acta: cualquiera | facilitación | nadie
export: {export}

records:
  ask: {ask_records}   # who can ask questions about saved minutes / quién puede preguntar sobre las actas

storage:
  encrypt: {encrypt}       # encrypt what is saved; asks for the group's passphrase at start / cifrar lo guardado
  memory_only: {memory_only}   # write nothing to disk; everything disappears when the program stops / no escribir nada en el disco

# Security settings change only by editing this file at the computer, never from the page.
# Los ajustes de seguridad solo se cambian editando este archivo en la computadora.
security:
  https: {https}                  # encrypt the connection to phones / cifrar la conexión con los teléfonos
  join_code: {join_code}              # type the code shown in the room to join / escribir el código de la sala para entrar
  facilitator_from_phone: {facilitator_from_phone}  # false = control only from this computer / false = controlar solo desde esta computadora
  destroy_key: {destroy_key}            # allow destroying the key in an emergency / permitir destruir la clave en una emergencia
  auto_lock_minutes: {auto_lock_minutes}          # forget the key after this many idle minutes; 0 = never / olvidar la clave tras estos minutos sin uso

# How the group changes these rules from the meeting page: consensus | majority
# Cómo cambia el grupo estas reglas: consenso | mayoría
amendments: {amendments}

# Who can use the workshop (translate and write; nothing saved): anyone | facilitator | nobody
# Quién puede usar el taller (traducir y escribir; nada se guarda).
workshop: {workshop}

# Keep short voice samples, with consent, to test how well the model hears a language: true | false
# Guardar muestras cortas de voz, con permiso, para probar el modelo.
samples: {samples}

# Samples may also train the group's own model, if the person recorded agrees: true | false
# Las muestras pueden entrenar un modelo propio del grupo, si la persona lo permite.
training: {training}

# Samples may carry a translation into Spanish or English. With the person's consent, the pairs teach the
# text model the group's language (as examples, and to train an add-on): true | false
# Las muestras pueden llevar una traducción; con permiso, los pares enseñan la lengua del grupo al modelo de texto.
translations: {translations}

# The group's own speech models, trained by Aprende and chosen by vote: {{jmx_Latn: 20261211-031500-ab12}}
# Modelos de voz propios del grupo, entrenados con Aprende y elegidos por votación.
speech_models: {speech_models}

# Translation add-ons for the text model, trained by Aprende on the group's translations and chosen by vote.
# Complementos de traducción para el modelo de texto, entrenados con Aprende y elegidos por votación.
text_addons: {text_addons}

# What members may carry to their own devices, in an encrypted package for Morral:
# nothing | words | minutes (words and approved minutes) | speech (words, speech models and translation add-ons) | all
# Qué se puede llevar a dispositivos personales, en un paquete cifrado para Morral.
carry: {carry}

# The group's own words, spelled this way in captions. 'asamblea = assembly' sets a translation.
# Not encrypted; everyone sees it. / Palabras propias del grupo. No está cifrada; todos la ven.
words:{words}
---

"""


def render(charter: Charter) -> str:
    s = charter.settings()
    return SETTINGS_TEMPLATE.format(
        changed=dt.datetime.now().replace(microsecond=0).isoformat(),
        group=yaml.safe_dump(s["group"], allow_unicode=True).strip().removesuffix("\n..."),
        source_language=s["source_language"], target_language=s["target_language"],
        languages="[" + ", ".join(s["languages"]) + "]",
        keep_audio=str(s["keep_audio"]).lower(), keep_transcript=str(s["keep_transcript"]).lower(),
        keep_minutes=str(s["keep_minutes"]).lower(), retention_days=s["retention_days"],
        decision=s["decision"], export=s["export"], ask_records=s["ask_records"],
        encrypt=str(s["encrypt"]).lower(), amendments=s["amendments"],
        memory_only=str(s["memory_only"]).lower(), https=str(s["https"]).lower(),
        join_code=str(s["join_code"]).lower(), facilitator_from_phone=str(s["facilitator_from_phone"]).lower(),
        destroy_key=str(s["destroy_key"]).lower(), auto_lock_minutes=_fmt(s["auto_lock_minutes"]),
        words=_words_block(s["words"]), workshop=s["workshop"], samples=str(s["samples"]).lower(),
        training=str(s["training"]).lower(), carry=s["carry"], translations=str(s["translations"]).lower(),
        speech_models="{" + ", ".join(f"{k}: {v}" for k, v in sorted(s["speech_models"].items())) + "}",
        text_addons="{" + ", ".join(f"{k}: {v}" for k, v in sorted(s["text_addons"].items())) + "}",
        names=yaml.safe_dump(s["names"], allow_unicode=True, default_flow_style=True, width=1000).strip()
        if s["names"] else "{}",
    ) + charter.text


def _words_block(lines: list[str]) -> str:
    if not lines:
        return " []"
    dumped = yaml.safe_dump(lines, allow_unicode=True, default_flow_style=False, width=1000)
    return "\n" + "".join(f"  {line}\n" for line in dumped.splitlines()).rstrip("\n")


def _fmt(n: float) -> str:
    return str(int(n)) if float(n).is_integer() else str(n)


def write_amended(current: Charter, new: Charter, archive_dir: Path) -> Charter:
    """Archive the current charter file, write the new one, and return it as loaded from disk."""
    path = Path(current.path)
    archive_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
    (archive_dir / f"{stamp}-{current.version}.md").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    tmp = path.with_suffix(".md.tmp")
    tmp.write_text(render(new), encoding="utf-8")
    tmp.replace(path)
    return load_charter(path)
