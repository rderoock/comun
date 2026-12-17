"""Language names, the group's word list, and the workshop prompts.

Only the standard library, so tools that cannot install packages (Morral, on Tails) use the
same wording as Sala.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

LANGUAGE_NAMES = {
    "es": {"es": "español", "en": "Spanish"},
    "en": {"es": "inglés", "en": "English"},
    "pt": {"es": "portugués", "en": "Portuguese"},
    "fr": {"es": "francés", "en": "French"},
}

# Languages the local language model translates and summarizes reasonably well.
WELL_SUPPORTED = frozenset(LANGUAGE_NAMES)
# Oaxacan-region varieties the Omnilingual speech models cover (codes like "jmx_Latn").
LANGUAGE_NAMES.update(json.loads((Path(__file__).parent / "languages.json").read_text(encoding="utf-8")))


def language_name(code: str) -> dict:
    return LANGUAGE_NAMES.get(code, {"es": code, "en": code})


@dataclass(frozen=True)
class Word:
    """Glossary entry. Empty `translation` means keep the term untranslated."""
    term: str
    translation: str = ""

    def line(self) -> str:
        return f"{self.term} = {self.translation}" if self.translation else self.term

    def shown(self) -> str:
        return f"{self.term} ({self.translation})" if self.translation else self.term


def fold(text: str) -> str:
    """Lowercase without accents, so 'Doña' matches 'dona' and 'Asamblea' matches 'asamblea'."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()


def words_in(words, text: str) -> list[Word]:
    """The group's words that appear in this text."""
    folded = f" {fold(text)} "
    return [w for w in words if fold(w.term) in folded]


def _lang(code: str) -> str:
    return LANGUAGE_NAMES.get(code, {"en": code})["en"]


def _lang_es(code: str) -> str:
    return LANGUAGE_NAMES.get(code, {"es": code})["es"]


THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)


def clean(text: str) -> str:
    return THINK_BLOCK.sub("", text).strip()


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


# Workshop tasks.
WORKSHOP_TASKS = ("translate", "plain", "letter", "summary", "ask")
WORKSHOP_MAX_CHARS = 6000
HISTORY_MAX_TURNS = 12          # messages, so six questions and six answers
HISTORY_MAX_CHARS = 12000       # the model reads about 8k tokens; older turns drop first


# Small models soften: a roadblock became "a peaceful protest on the road" in plain words.
OWN_WORDS = "Keep the text's own words for what people did, decided or accused others of; don't soften them."
NO_MARKDOWN = " Write plain text, without Markdown (no asterisks or # signs)."


def examples_block(examples) -> str:
    """The group's own translations of sentences like the user's, to follow closely."""
    if not examples:
        return ""
    lines = "\n".join(f"{src}\n=> {tgt}" for src, tgt in examples)
    return ("\n\nThe group translated these sentences itself. Follow their words and spelling wherever the "
            "user's text uses the same words:\n" + lines)


def workshop_prompt(task: str, text: str, target: str, words=(), examples=()) -> str:
    found = words_in(words, text)
    if task == "translate":
        return (f"Translate the user's text into {_lang(target)}. Keep the meaning, the tone and the paragraphs. "
                "Reply with the translation only.") + glossary_instructions(found, target) + examples_block(examples)
    keep = glossary_instructions([w for w in found if not w.translation], target)
    if task == "plain":
        return ("Rewrite the user's text in plain, simple words, in the same language as the text, for someone "
                "reading it once. Keep every fact, date, amount, deadline and obligation. " + OWN_WORDS +
                " Reply with the rewritten text only." + NO_MARKDOWN) + keep
    if task == "letter":
        return ("Write a short, clear letter from the user's notes, in the same language as the notes. Use only "
                "what the notes say. Where something the letter needs is missing, such as a name, a date or an "
                "address, leave a blank in square brackets. Reply with the letter only." + NO_MARKDOWN) + keep
    if task == "summary":
        return ("Summarize the user's text in a few short points, in the same language as the text. Use only "
                "what the text says. " + OWN_WORDS + " Reply with the points only, one per line, each starting with "
                "a dash." + NO_MARKDOWN) + keep
    return ("Answer the user's question plainly and briefly, in the language of the question. You are a small "
            "model running offline on this computer: you do not know recent events, and you say so when you "
            "are not sure." + NO_MARKDOWN) + keep


def workshop_messages(task: str, text: str, target: str, words=(), examples=(), no_think: bool = False,
                      history=()) -> list[dict]:
    """The chat the workshop sends to the text model. Aprende trains add-ons on exactly this shape.
    `history` holds the earlier turns of a conversation (task "ask" only), oldest first."""
    system = workshop_prompt(task, text, target, words, examples)
    if no_think:
        system += " /no_think"
    return [{"role": "system", "content": system}, *history, {"role": "user", "content": text}]


def clean_history(raw) -> list[dict]:
    """Earlier turns sent by a page: only user and assistant text, the newest turns that fit."""
    turns = []
    for item in raw if isinstance(raw, list) else []:
        if (isinstance(item, dict) and item.get("role") in ("user", "assistant")
                and isinstance(item.get("content"), str) and item["content"].strip()):
            turns.append({"role": item["role"], "content": item["content"][:WORKSHOP_MAX_CHARS]})
    turns = turns[-HISTORY_MAX_TURNS:]
    while turns and sum(len(t["content"]) for t in turns) > HISTORY_MAX_CHARS:
        turns.pop(0)
    while turns and turns[0]["role"] != "user":      # a conversation starts with the person
        turns.pop(0)
    return turns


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
