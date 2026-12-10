"""Clients for whisper-server and an OpenAI-compatible LLM server (both on 127.0.0.1), plus mocks."""

from __future__ import annotations

import asyncio
import itertools
import json
import re

import httpx

from .charter import LANGUAGE_NAMES, fold, words_in

THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)

# Whisper sometimes invents these on silence or noise.
WHISPER_FILLER = {
    "", "gracias.", "gracias por ver el video.", "subtítulos realizados por la comunidad de amara.org",
    "thank you.", "thanks for watching!", "[música]", "[music]", "(música)",
}


def _lang(code: str) -> str:
    return LANGUAGE_NAMES.get(code, {"en": code})["en"]


def _lang_es(code: str) -> str:
    return LANGUAGE_NAMES.get(code, {"es": code})["es"]


def _clean(text: str) -> str:
    return THINK_BLOCK.sub("", text).strip()


def speech_hint(words, limit: int = 40) -> str:
    """Glossary terms as a Whisper initial prompt (Whisper keeps ~220 prompt tokens)."""
    return ", ".join(w.term for w in list(words)[:limit]) + "."


def glossary_instructions(words, target: str) -> str:
    """Glossary instructions for the system prompt."""
    keep = [w.term for w in words if not w.translation]
    use = [f"{w.term} -> {w.translation}" for w in words if w.translation]
    out = ""
    if keep:
        out += (" These are the group's own words, names and places: keep them exactly as written, "
                f"do not translate them: {'; '.join(keep)}.")
    if use:
        out += f" Translate these words into {_lang(target)} exactly this way: {'; '.join(use)}."
    return out


# ~3,500 tokens of Spanish per part, well inside an 8K context.
MINUTES_PART_WORDS = 2500


def split_transcript(transcript: str, words_per_part: int) -> list[str]:
    """Cut a transcript into parts of about `words_per_part` words, at line breaks."""
    parts, current, count = [], [], 0
    for line in transcript.splitlines():
        n = len(line.split())
        if current and count + n > words_per_part:
            parts.append("\n".join(current))
            current, count = [], 0
        current.append(line)
        count += n
    if current:
        parts.append("\n".join(current))
    return parts


# Workshop tasks.
WORKSHOP_TASKS = ("translate", "plain", "letter", "summary", "ask")
WORKSHOP_MAX_CHARS = 6000


def workshop_prompt(task: str, text: str, target: str, words=()) -> str:
    found = words_in(words, text)
    if task == "translate":
        return (f"Translate the user's text into {_lang(target)}. Keep the meaning, the tone and the paragraphs. "
                "Reply with the translation only.") + glossary_instructions(found, target)
    keep = glossary_instructions([w for w in found if not w.translation], target)
    if task == "plain":
        return ("Rewrite the user's text in plain, simple words, in the same language as the text, for someone "
                "reading it once. Keep every fact, date, amount, deadline and obligation. Reply with the rewritten "
                "text only.") + keep
    if task == "letter":
        return ("Write a short, clear letter from the user's notes, in the same language as the notes. Use only "
                "what the notes say. Where something the letter needs is missing, such as a name, a date or an "
                "address, leave a blank in square brackets. Reply with the letter only.") + keep
    if task == "summary":
        return ("Summarize the user's text in a few short points, in the same language as the text. Use only "
                "what the text says. Reply with the points only.") + keep
    return ("Answer the user's question plainly and briefly, in the language of the question. You are a small "
            "model running offline on this computer: you do not know recent events, and you say so when you "
            "are not sure.") + keep


class ThinkFilter:
    """Drop a leading <think>...</think> block from streamed text (Qwen3 sends an empty one)."""

    def __init__(self):
        self.buffer, self.started, self.leading = "", False, True

    def feed(self, piece: str) -> str:
        if self.started:
            return self._trim(piece)
        self.buffer += piece
        stripped = self.buffer.lstrip()
        if stripped.startswith("<think>"):
            end = stripped.find("</think>")
            if end < 0:
                return ""
            self.started = True
            return self._trim(stripped[end + len("</think>"):])
        if len(stripped) >= len("<think>") or (stripped and not "<think>".startswith(stripped)):
            self.started = True
            return self._trim(stripped)
        return ""

    def _trim(self, piece: str) -> str:
        """Strip leading whitespace."""
        if self.leading:
            piece = piece.lstrip()
            self.leading = not piece
        return piece


class WhisperServer:
    def __init__(self, url: str, language: str):
        self.url = url.rstrip("/") + "/inference"
        self.language = language
        self.client = httpx.AsyncClient(timeout=60)

    async def transcribe(self, wav_bytes: bytes, words=(), language: str | None = None) -> str:
        files = {"file": ("chunk.wav", wav_bytes, "audio/wav")}
        data = {"response_format": "json", "language": language or self.language, "temperature": "0.0"}
        if words:
            # Initial prompt biases Whisper toward these spellings.
            data["prompt"] = speech_hint(words)
        resp = await self.client.post(self.url, files=files, data=data)
        resp.raise_for_status()
        text = " ".join(resp.json().get("text", "").split())     # one line, even when Whisper breaks it up
        return "" if text.lower() in WHISPER_FILLER else text


class LocalLLM:
    """Any OpenAI-compatible server on this machine (llama.cpp, llamafile, Ollama)."""

    def __init__(self, url: str, model: str = "local", no_think: bool = False):
        self.url = url.rstrip("/") + "/v1/chat/completions"
        self.model = model
        self.no_think = no_think   # Qwen3 models skip their slow "thinking" step when told /no_think
        self.client = httpx.AsyncClient(timeout=300)

    async def _chat(self, system: str, user: str, max_tokens: int) -> str:
        if self.no_think:
            system += " /no_think"
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.2,
            "max_tokens": max_tokens,
        }
        resp = await self.client.post(self.url, json=body)
        resp.raise_for_status()
        return _clean(resp.json()["choices"][0]["message"]["content"])

    async def translate(self, text: str, source: str, target: str, words=()) -> str:
        system = (
            f"You translate live meeting captions from {_lang(source)} to {_lang(target)}. "
            "Reply with the translation only, no notes, no quotation marks."
        ) + glossary_instructions(words_in(words, text), target)
        return await self._chat(system, text, max_tokens=200)

    async def minutes(self, transcript: str, source: str, target: str, words=()) -> str:
        glossary = glossary_instructions(words_in(words, transcript), target)
        parts = split_transcript(transcript, MINUTES_PART_WORDS)
        material = "a transcript"
        if len(parts) > 1:
            # Too long for the context window: summarize each part, then write minutes from the notes.
            notes = []
            for part in parts:
                notes.append(await self._chat(
                    f"These are the captions of one part of a longer meeting, in {_lang(source)}. Write brief "
                    f"notes in {_lang(source)}: topics discussed, decisions made, and next steps with who agreed "
                    "to do them. Use only what is in the text. Do not invent names, decisions, dates or numbers."
                    + glossary, part, max_tokens=500))
            transcript = "\n\n".join(f"[Part {i} of {len(parts)}]\n{n}" for i, n in enumerate(notes, 1))
            material = "notes taken on consecutive parts of one meeting"
        system = (
            f"You write meeting minutes from {material}. Use only what is in the text. "
            "Do not invent names, decisions, dates or numbers. Keep it short and plain. "
            f"Write two sections in Markdown. First '## Acta ({_lang_es(source)})' "
            f"written in {_lang(source)}, then '## Minutes ({_lang(target)})' written in {_lang(target)}. "
            "Each section has three short lists: topics discussed, decisions made, and next steps with who "
            "agreed to do them. If nothing was decided, say so."
        ) + glossary
        return await self._chat(system, transcript, max_tokens=1500)

    async def workshop(self, task: str, text: str, target: str, words=()):
        """Stream the reply as it is generated."""
        system = workshop_prompt(task, text, target, words)
        if self.no_think:
            system += " /no_think"
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
            "temperature": 0.3,
            "max_tokens": 1500,
            "stream": True,
        }
        think = ThinkFilter()
        async with self.client.stream("POST", self.url, json=body) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                delta = json.loads(data)["choices"][0].get("delta", {}).get("content") or ""
                out = think.feed(delta)
                if out:
                    yield out

    async def answer(self, question: str, hits: list[dict]) -> str:
        system = (
            "You answer questions about a community group's saved meeting minutes. Use only the minutes "
            "given below. After each fact, put the meeting date in square brackets, like [2026-12-10]. "
            "If the minutes do not answer the question, say so plainly. Answer in the language of the "
            "question, in a few sentences."
        )
        context = "\n\n".join(f"=== Minutes of {h['date']} ===\n{h['text']}" for h in hits)
        return await self._chat(system, f"{context}\n\nQuestion: {question}", max_tokens=400)


# ---------------------------------------------------------------------------
# Stand-ins so the web pages can be tried without any models installed.
# ---------------------------------------------------------------------------

MOCK_LINES = [
    ("Buenas tardes a todos, gracias por venir a la reunión de padres.",
     "Good afternoon everyone, thank you for coming to the parents' meeting."),
    ("Primero, la escuela mandó un aviso nuevo sobre el transporte.",
     "First, the school sent a new notice about transportation."),
    ("Varias familias dicen que el aviso llegó solo en inglés.",
     "Several families say the notice only arrived in English."),
    ("Propongo que pidamos el aviso en español y que alguien lo explique en mixteco.",
     "I propose we ask for the notice in Spanish and that someone explain it in Mixtec."),
    ("Doña Rosa se ofrece a explicarlo en la próxima reunión.",
     "Doña Rosa offers to explain it at the next meeting."),
    ("¿Estamos de acuerdo en mandar la carta a la escuela esta semana?",
     "Do we agree to send the letter to the school this week?"),
    ("Sí, de acuerdo. Yo la escribo y la traigo el jueves.",
     "Yes, agreed. I will write it and bring it on Thursday."),
]

MOCK_MINUTES = """## Acta (español)

**Temas**
- Aviso nuevo de la escuela sobre el transporte.
- El aviso llegó solo en inglés a varias familias.

**Acuerdos**
- Pedir a la escuela el aviso en español.
- Mandar una carta a la escuela esta semana.

**Pendientes**
- Doña Rosa explica el aviso en mixteco en la próxima reunión.
- Una persona del grupo escribe la carta y la trae el jueves.

## Minutes (English)

**Topics**
- New school notice about transportation.
- The notice reached several families only in English.

**Decisions**
- Ask the school for the notice in Spanish.
- Send a letter to the school this week.

**Next steps**
- Doña Rosa explains the notice in Mixtec at the next meeting.
- A group member writes the letter and brings it on Thursday.
"""


# English renderings of Spanish terms in the mock lines, so glossary entries visibly apply.
MOCK_TERMS = {"mixteco": "Mixtec", "aviso": "notice", "escuela": "school", "transporte": "transportation",
              "reunion de padres": "parents' meeting", "carta": "letter"}


MOCK_WORKSHOP = {
    "translate": "(Modo de prueba.) Aquí aparece el texto traducido al {lang} por el modelo de esta computadora, "
                 "a medida que lo escribe. / (Test mode.) The translated text appears here as the model writes it.",
    "plain": "(Modo de prueba.) Aquí aparece el mismo texto en palabras sencillas, con todas sus fechas y "
             "obligaciones. / (Test mode.) The same text in plain words appears here.",
    "letter": "(Modo de prueba.)\n\n[Lugar y fecha]\n\nEstimada dirección de la escuela:\n\nLe escribimos para "
              "pedir el aviso sobre el transporte en español.\n\nAtentamente,\n[Nombre]\n\n"
              "(Test mode: a letter drafted from your notes appears here.)",
    "summary": "(Modo de prueba.)\n- Primer punto del texto.\n- Segundo punto del texto.\n\n"
               "(Test mode: a short summary appears here.)",
    "ask": "(Modo de prueba.) Aquí aparece la respuesta del modelo de esta computadora. / "
           "(Test mode.) The answer from the model on this computer appears here.",
}


class MockEngines:
    """Canned parents' meeting."""

    def __init__(self, delay: float = 0.3):
        self.delay = delay
        self._lines = itertools.cycle(MOCK_LINES)
        self._lookup = {es: en for es, en in MOCK_LINES}
        self._spanish = {en: es for es, en in MOCK_LINES}

    async def transcribe(self, _wav_bytes: bytes, words=(), language=None) -> str:
        await asyncio.sleep(self.delay)
        es, en = next(self._lines)
        return en if language == "en" else es

    async def translate(self, text: str, _source: str, target: str, words=()) -> str:
        await asyncio.sleep(self.delay)
        if target == "es" and text in self._spanish:
            return self._spanish[text]
        out = self._lookup.get(text, f"[en] {text}")
        # Apply the glossary the way the real prompt asks the model to.
        for w in words_in(words, text):
            english = MOCK_TERMS.get(fold(w.term))
            if english:
                out = re.sub(re.escape(english), w.translation or w.term, out, flags=re.IGNORECASE)
        return out

    async def minutes(self, _transcript: str, _source: str, _target: str, words=()) -> str:
        await asyncio.sleep(self.delay * 3)
        return MOCK_MINUTES

    async def workshop(self, task: str, text: str, target: str, words=()):
        """Stream a canned reply."""
        reply = MOCK_WORKSHOP[task].format(lang=_lang_es(target))
        for piece in re.findall(r"\S+\s*", reply):
            await asyncio.sleep(self.delay / 6)
            yield piece

    async def answer(self, question: str, hits: list[dict]) -> str:
        """Quote the best-matching line from each hit."""
        await asyncio.sleep(self.delay)
        words = {w.lower().strip("¿?.,") for w in question.split() if len(w) > 3}
        lines = []
        for h in hits:
            best = max((ln for ln in h["text"].splitlines() if ln.strip().startswith("-")),
                       key=lambda ln: sum(w in ln.lower() for w in words), default="")
            if best:
                lines.append(f"{best.strip('- ').strip()} [{h['date']}]")
        return " ".join(lines) or "Las actas guardadas no responden esa pregunta. / The saved minutes do not answer that."
