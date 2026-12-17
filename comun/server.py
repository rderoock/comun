"""Web server: captions, votes, amendments, storage, workshop."""

from __future__ import annotations

import asyncio
import base64
import datetime as dt
import ipaddress
import json
import logging
import secrets
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response

from . import audio, langtest, package
from .charter import (AMENDABLE, LANGUAGE_NAMES, WELL_SUPPORTED, Charter, CharterError, differences,
                      proposed, write_amended)
from .engines import WORKSHOP_MAX_CHARS, WORKSHOP_TASKS
from .prompts import clean_history
from .speechmodels import ModelError
from .storage import Storage, VaultError

log = logging.getLogger("comun")
STATIC = Path(__file__).parent / "static"
VOTES = ("support", "stand_aside", "block")


SECURITY_HEADERS = {
    # connect-src is filled in per request with this server's own ws:// and wss:// address.
    "Content-Security-Policy": ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
                                "connect-src 'self' {ws}; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(self), geolocation=()",   # microphone: language samples
}
MAX_CODE_FAILURES = 8
MAX_SPEAKERS = 12            # labels the facilitator can keep at once
MAX_SPEAKER_CHARS = 30
MAX_CATCH_UP_SECONDS = 24   # when captions fall behind, hear up to this much waiting speech at once
OUTBOX_LIMIT = 400     # messages waiting for one phone before it counts as gone (asleep, out of range)
FAILURE_WINDOW = 600   # seconds


def allowed_host(host_header: str | None) -> bool:
    """IP literals, localhost and .local names only. Blocks DNS rebinding from outside websites."""
    host = (host_header or "").strip().lower()
    if host.startswith("["):                      # [::1]:8000
        host = host[1:host.find("]")]
    elif host.count(":") == 1:
        host = host.split(":")[0]
    if host == "localhost" or host.endswith(".local"):
        return True
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def same_origin(origin: str | None, host_header: str | None) -> bool:
    """Browsers send Origin on websockets; a page from another site must not connect."""
    if not origin:
        return True                               # not a browser
    return urlparse(origin).netloc.lower() == (host_header or "").lower()


MAX_SAMPLE_BYTES = 8 * 1024 * 1024
MIN_RATED = 5        # sentences speakers must compare before an add-on can be proposed
MAX_BODY_BYTES = MAX_SAMPLE_BYTES * 4 // 3 + 64 * 1024   # a sample sent as base64 in JSON


async def read_body(request: Request, limit: int) -> bytes:
    """The request body, refused before reading if it says it is larger than limit."""
    declared = request.headers.get("content-length", "")
    if not declared.isdigit() or int(declared) > limit:
        raise HTTPException(413, "Too large. / Demasiado grande.")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise HTTPException(413, "Too large. / Demasiado grande.")
    return bytes(body)


async def to_sample_wav(data: bytes) -> bytes:
    """Any recording a browser or phone makes, as 16 kHz mono WAV, at most 40 seconds."""
    proc = await asyncio.create_subprocess_exec(
        # Only audio formats, and no playlists that could open other files.
        "ffmpeg", "-loglevel", "error", "-protocol_whitelist", "pipe",
        "-format_whitelist", "wav,ogg,matroska,mp3,mov,aac,flac",
        "-i", "pipe:0", "-t", "40", "-ar", str(audio.RATE), "-ac", "1",
        "-f", "wav", "pipe:1", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(data), 60)
    except asyncio.TimeoutError:
        proc.kill()
        raise RuntimeError("ffmpeg timed out")
    if proc.returncode != 0 or len(out) <= 44:
        raise RuntimeError("ffmpeg could not read the recording")
    return out


def is_local(host: str | None) -> bool:
    try:
        return ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False


def new_join_code() -> str:
    return f"{secrets.randbelow(10 ** 6):06d}"


def tally(votes: dict[str, str]) -> dict:
    counts = {v: 0 for v in VOTES}
    for v in votes.values():
        counts[v] += 1
    return counts


def decide(counts: dict, rule: str) -> tuple[bool, str, str]:
    """Apply a decision rule to a vote count. Returns (approved, reason in Spanish, reason in English)."""
    if rule == "facilitator":
        return True, "La persona facilitadora aprobó.", "The facilitator approved."
    if rule == "consensus":
        if counts["block"] > 0:
            return False, "Hubo un bloqueo, así que no hay consenso.", "There was a block, so there is no consensus."
        if counts["support"] == 0:
            return False, "Nadie dio su apoyo.", "No one gave support."
        return True, "Hubo consenso.", "There was consensus."
    cast = sum(counts.values())
    if cast and counts["support"] * 2 > cast:
        return True, "La mayoría dio su apoyo.", "A majority gave support."
    return False, "No hubo mayoría de apoyo.", "There was no majority in support."


class Session:
    def __init__(self):
        self.id = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
        self.status = "idle"            # idle | live | drafting | reviewing | closed
        self.captions: list[tuple[str, str]] = []
        self.who: list[str] = []        # who was speaking for each caption, as the facilitator labelled it ("" = nobody)
        self.speakers: list[str] = []   # the facilitator's list of labels, in memory only
        self.speaker = ""               # the label in use right now
        self.pcm = bytearray()          # only filled if the charter keeps audio
        self.minutes = ""
        self.votes: dict[str, str] = {}
        self.receipt: dict | None = None

    def forget(self):
        """Erase what the charter did not ask to keep."""
        self.captions.clear()
        self.who.clear()
        self.speakers.clear()
        self.speaker = ""
        self.pcm = bytearray()
        self.minutes = ""


class Amendment:
    """A proposed change to the charter, waiting for the group's vote."""

    def __init__(self, new: Charter, changes: dict, diff: list[dict]):
        self.new = new
        self.changes = changes
        self.diff = diff
        self.votes: dict[str, str] = {}

    def public(self) -> dict:
        return {"diff": self.diff, "tally": tally(self.votes)}


class Outbox:
    """Per-client send queue, so one slow client can't block broadcasts."""

    def __init__(self, ws: WebSocket):
        self.ws = ws
        self.queue: asyncio.Queue = asyncio.Queue()
        self.gone = False
        self.task = asyncio.create_task(self._write())

    def put(self, message: dict):
        if self.gone:
            return
        if self.queue.qsize() >= OUTBOX_LIMIT:
            self.drop()
            return
        self.queue.put_nowait(message)

    async def _write(self):
        try:
            while True:
                message = await self.queue.get()
                await self.ws.send_json(message)
                self.queue.task_done()
        except asyncio.CancelledError:
            raise
        except Exception:      # the phone left
            self.gone = True

    async def flush(self, timeout: float = 2.0):
        try:
            await asyncio.wait_for(self.queue.join(), timeout)
        except (asyncio.TimeoutError, ValueError):
            pass

    def drop(self):
        """Drop a client that stopped reading; close without waiting."""
        self.gone = True
        self.task.cancel()
        asyncio.create_task(_close_quietly(self.ws))


async def _close_quietly(ws: WebSocket, code: int = 1001):
    try:
        await asyncio.wait_for(ws.close(code=code), 2)
    except Exception:
        pass


class Room:
    def __init__(self, charter: Charter, storage: Storage, engines, audio_source, chunk_seconds: float,
                 silence: float, facilitator_key: str):
        self.charter = charter
        self.storage = storage
        self.stt = engines["stt"]
        self.stt_omni = engines.get("stt_omni", engines["stt"])   # for codes like jmx_Latn
        self.omni_weights: str | None = None   # the group model loaded in the Omnilingual server, if any
        self.llm = engines["llm"]
        self.speech_language = charter.source_language     # chosen per meeting from the charter's list
        self.caption_language = charter.target_language
        self.audio_source = audio_source        # callable returning an async iterator of PCM chunks
        self.chunk_seconds = chunk_seconds
        self.silence = silence
        self.key = facilitator_key
        self.session = Session()
        self.amendment: Amendment | None = None
        self.charter_notice: dict | None = None     # the last change to the rules, shown to everyone
        self.clients: dict[str, tuple[WebSocket, str]] = {}   # client id -> (socket, role)
        self.task: asyncio.Task | None = None
        self.lock = asyncio.Lock()
        self.outboxes: dict[int, Outbox] = {}                  # id(socket) -> its outbox, once it has joined
        self.asking: set[str] = set()                           # clients with a question being answered
        self.trials: dict[str, dict] = {}     # add-on comparisons waiting for a verdict: token -> what it was
        self.workshop_turn = asyncio.Lock()                     # one workshop job at a time on the one model
        self.workshop_jobs: dict[str, asyncio.Task] = {}       # client id -> its running job
        self.join_code = new_join_code() if charter.join_code else ""
        self.failures: dict[str, list[float]] = {}            # address -> times of wrong codes
        self.locked = False                                   # after "forget now", a restart is needed
        self.speech_models = None                             # SpeechModels, when this program started the speech engine
        self.model_task: asyncio.Task | None = None
        self.fingerprint = ""                                 # https certificate fingerprint, if any
        self.demo = False                                     # a made-up meeting, shown with a banner
        self.last_activity = time.monotonic()

    # -- messaging ----------------------------------------------------------------

    def state(self, role: str = "participant") -> dict:
        s = self.session
        trusted = role in ("facilitator", "screen")
        return {
            "type": "state",
            "demo": self.demo,
            "status": s.status,
            "session_id": s.id,
            "captions": [{"src": a, "tgt": b, "who": w}
                         for (a, b), w in list(zip(s.captions, s.who))[-50:]],
            "speech_models": self.speech_models.state() if role == "facilitator" and self.speech_models else None,
            "speakers": {"names": list(s.speakers), "current": s.speaker} if role == "facilitator" else None,
            "minutes": s.minutes if s.status == "reviewing" else "",
            "tally": tally(s.votes),
            "connected": len(self.clients),
            "languages": self.language_state(),
            "receipt": s.receipt if role == "facilitator" or not s.receipt
                       else {k: v for k, v in s.receipt.items() if k != "files"},
            "charter": self.charter.summary(),
            "settings": {k: v for k, v in self.charter.settings().items() if k in AMENDABLE},
            "decision_rule": self.charter.decision,
            "amendment": self.amendment.public() if self.amendment else None,
            "charter_notice": self.charter_notice,
            "can_ask": self.charter.ask_records,
            "can_workshop": self.charter.workshop,
            "carry": self.charter.carry,
            "samples": self.charter.samples,
            "training": self.charter.training,
            "translations": self.charter.translations,
            "addons": [{"code": c, **self.charter.language_name(c)} for c, i in self.charter.text_addons
                       if i in getattr(self.llm, "addons", {})],
            "saved_count": len(self.storage.list_minutes()),
            "locked": self.locked,
            "join_code": self.join_code if trusted else "",
            "fingerprint": self.fingerprint,
            "can_destroy": self.charter.destroy_key,
            "memory_only": self.charter.memory_only,
        }

    async def send(self, ws: WebSocket, message: dict):
        outbox = self.outboxes.get(id(ws))
        if outbox:
            outbox.put(message)
            return
        try:                   # before joining: written straight away, with a limit on the wait
            await asyncio.wait_for(ws.send_json(message), 5)
        except Exception:      # a phone went to sleep or left
            pass

    async def close_client(self, ws: WebSocket, code: int):
        """Flush the client's queue, then close."""
        outbox = self.outboxes.pop(id(ws), None)
        if outbox:
            await outbox.flush()
            outbox.task.cancel()
        await _close_quietly(ws, code)

    async def broadcast(self, message: dict):
        await asyncio.gather(*(self.send(ws, message) for ws, _ in list(self.clients.values())))

    async def send_facilitators(self, message: dict):
        await asyncio.gather(*(self.send(ws, message) for ws, role in list(self.clients.values()) if role == "facilitator"))

    async def model_job(self, kind: str, name: str):
        """Download a speech model, or switch to one. Never while captions are being made."""
        sm = self.speech_models
        if not sm or self.model_task or self.session.status in ("live", "drafting") or self.locked:
            return

        async def progress():
            await self.send_facilitators({"type": "speech_models", "speech_models": sm.state()})

        async def job():
            try:
                if kind == "download":
                    await sm.download(name, progress)
                else:
                    await sm.switch(name, progress)
            except (ModelError, asyncio.CancelledError):
                pass            # the page shows sm.message
            except Exception as exc:
                log.error("speech model %s failed: %s", kind, exc)
                sm.message = {"es": "Algo falló. Vuelva a intentar.", "en": "Something failed. Try again."}
            finally:
                self.model_task = None
                await self.broadcast_state()

        self.model_task = asyncio.create_task(job())

    async def broadcast_state(self):
        self.last_activity = time.monotonic()
        await asyncio.gather(*(self.send(ws, self.state(role)) for ws, role in list(self.clients.values())))

    # -- access -----------------------------------------------------------------

    def code_blocked(self, address: str) -> bool:
        now = time.monotonic()
        recent = [t for t in self.failures.get(address, []) if now - t < FAILURE_WINDOW]
        self.failures[address] = recent
        return len(recent) >= MAX_CODE_FAILURES

    def code_ok(self, address: str, code: str) -> bool:
        if not self.join_code:
            return True
        if secrets.compare_digest(code.strip(), self.join_code):
            return True
        self.failures.setdefault(address, []).append(time.monotonic())
        return False

    # -- captions -----------------------------------------------------------

    async def caption_loop(self):
        """Record and caption in separate tasks. When captioning falls behind, queued audio is merged
        (up to MAX_CATCH_UP_SECONDS) so captions catch up without dropping audio."""
        s = self.session
        waiting: asyncio.Queue = asyncio.Queue()
        most = int(audio.RATE * audio.SAMPLE_BYTES * MAX_CATCH_UP_SECONDS)

        async def record():
            try:
                async for pcm in self.audio_source(self.chunk_seconds):
                    if s.status != "live":
                        break
                    if self.charter.keep_audio:
                        s.pcm.extend(pcm)
                    waiting.put_nowait((pcm, s.speaker))     # the label in use when this stretch ended
                waiting.put_nowait(None)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                waiting.put_nowait(exc)

        recorder = asyncio.create_task(record())
        held = None         # a stretch by another speaker, taken off the queue while merging, captioned next
        try:
            while True:
                item, held = (held, None) if held is not None else (await waiting.get(), None)
                if isinstance(item, Exception):
                    raise item
                if item is None or s.status != "live":
                    break
                pcm, who = bytearray(item[0]), item[1]
                while not waiting.empty() and len(pcm) < most:
                    more = waiting.get_nowait()
                    if not isinstance(more, tuple):     # the end, or an error: it is always last, so put it back
                        waiting.put_nowait(more)
                        break
                    if more[1] != who:                  # never merge two speakers into one caption
                        held = more
                        break
                    pcm += more[0]
                if audio.loudness(bytes(pcm)) < self.silence:
                    continue
                try:
                    speech, captions = self.speech_language, self.caption_language
                    stt = self.stt_omni if "_" in speech else self.stt
                    text = await stt.transcribe(audio.to_wav(bytes(pcm)), self.charter.words, language=speech)
                    if not text:
                        continue
                    translated = "" if captions == "none" else await self.llm.translate(
                        text, speech, captions, self.charter.words)
                except Exception as exc:  # keep the meeting going if one chunk fails
                    log.warning("caption chunk failed: %s", exc)
                    await self.broadcast({"type": "notice", "es": "Un fragmento no se pudo transcribir.",
                                          "en": "One stretch of speech could not be captioned."})
                    continue
                if s.status != "live":
                    break
                s.captions.append((text, translated))
                s.who.append(who)
                await self.broadcast({"type": "caption", "src": text, "tgt": translated, "who": who})
        except Exception as exc:
            log.error("audio stopped: %s", exc)
            await self.broadcast({"type": "notice", "es": f"El audio se detuvo: {exc}",
                                  "en": f"Audio stopped: {exc}"})
        finally:
            recorder.cancel()

    # -- the meeting ---------------------------------------------------------------------

    def language_state(self) -> dict:
        def named(code):
            return {"code": code, **self.charter.language_name(code)}
        speech = self.charter.meeting_languages()
        # The text model can only translate from languages it knows; from others it would invent.
        targets = [c for c in LANGUAGE_NAMES if c in WELL_SUPPORTED and c != self.speech_language] \
            if self.speech_language in WELL_SUPPORTED else []
        return {"speech": named(self.speech_language),
                "captions": named(self.caption_language) if self.caption_language != "none" else None,
                "speech_choices": [named(c) for c in speech],
                "caption_choices": [named(c) for c in targets]}

    async def set_languages(self, speech: str, captions: str):
        """The facilitator picks the meeting's languages from the charter's list, before starting."""
        if self.session.status in ("live", "drafting", "reviewing"):
            return
        if speech not in self.charter.meeting_languages():
            return
        if captions == speech:      # switching languages around: caption in the one spoken before
            before = self.speech_language
            captions = before if before in WELL_SUPPORTED and before != speech else "none"
        if captions != "none" and (captions not in WELL_SUPPORTED or speech not in WELL_SUPPORTED):
            return
        self.speech_language, self.caption_language = speech, captions
        await self.broadcast_state()

    async def use_group_model(self, language: str) -> bool:
        """Load the group's model for `language` into the Omnilingual server, or go back to Meta's,
        as the charter says. False (and the base model stays) if it could not be loaded."""
        url = getattr(self.stt_omni, "url", "").removesuffix("/inference")
        want = self.charter.speech_model(language) if "_" in language else None
        if not url or want == self.omni_weights:
            return True
        try:
            async with httpx.AsyncClient(timeout=600, trust_env=False) as client:
                if want:
                    data = self.storage.read_model_weights(language, want)
                    if data is None:
                        raise FileNotFoundError(f"model {want} is not on this drive")
                    r = await client.put(url + "/weights", content=data, headers={"x-model": want})
                else:
                    r = await client.delete(url + "/weights")
                r.raise_for_status()
        except (httpx.HTTPError, OSError, VaultError) as exc:
            log.warning("could not switch the speech model: %s", exc)
            await self.broadcast({"type": "notice",
                                  "es": "No se pudo cargar el modelo propio del grupo; se usa el de Meta.",
                                  "en": "The group's own model could not be loaded; using Meta's."})
            self.omni_weights = None if want else self.omni_weights
            return False
        self.omni_weights = want
        return True

    async def start(self):
        if self.session.status in ("live", "drafting", "reviewing") or self.amendment or self.locked:
            return
        await self.use_group_model(self.speech_language)
        self.stop_workshop(None, "La reunión empezó: el modelo se usa para los subtítulos.",
                           "The meeting started: the model is needed for captions.")
        names, now = self.session.speakers, self.session.speaker
        self.session = Session()
        self.session.speakers, self.session.speaker = names, now   # the same people usually speak again; Forget clears them
        self.session.status = "live"
        self.charter_notice = None
        self.task = asyncio.create_task(self.caption_loop())
        await self.broadcast_state()

    async def set_speaker(self, name: str, add: bool = False):
        """The facilitator says who is speaking. A new label is added to the list; "" means nobody in particular."""
        s = self.session
        name = " ".join(name.split())[:MAX_SPEAKER_CHARS]
        if name and name not in s.speakers:
            if len(s.speakers) >= MAX_SPEAKERS:
                return
            s.speakers.append(name)
        if not add:
            s.speaker = name
        await self.broadcast_state()

    async def remove_speaker(self, name: str):
        s = self.session
        if name in s.speakers:
            s.speakers.remove(name)
            if s.speaker == name:
                s.speaker = ""
            await self.broadcast_state()

    async def stop_and_draft(self):
        s = self.session
        if s.status != "live":
            return
        s.status = "drafting"
        if self.task:
            self.task.cancel()
        await self.broadcast_state()
        transcript = "\n".join(f"{w}: {src}" if w else src for (src, _), w in zip(s.captions, s.who))
        speech = self.speech_language
        second = self.caption_language if self.caption_language != "none" else ("en" if speech != "en" else "es")
        if speech not in WELL_SUPPORTED:
            minutes = ("_(El modelo de esta computadora no escribe actas en esta lengua. La persona facilitadora "
                         "escribe el acta aquí y el grupo vota. / The model on this computer does not write minutes "
                         "in this language. The facilitator writes them here and the group votes.)_")
        elif not transcript.strip():
            minutes = "_(No hubo subtítulos en esta reunión. / There were no captions in this meeting.)_"
        else:
            try:
                minutes = await self.llm.minutes(transcript, speech, second, self.charter.words)
            except Exception as exc:
                log.error("minutes failed: %s", exc)
                minutes = ("_(No se pudo escribir el acta automáticamente. La persona facilitadora puede "
                             "escribirla aquí. / The minutes could not be drafted automatically. The facilitator "
                             "can write them here.)_")
        if s.status != "drafting":      # the facilitator discarded (or the room was wiped) while the model was writing
            return
        s.minutes = minutes
        s.status = "reviewing"
        s.votes.clear()
        await self.broadcast_state()

    async def edit_minutes(self, text: str):
        s = self.session
        if s.status != "reviewing":
            return
        s.minutes = text[:20000]
        s.votes.clear()   # the group votes again on the new text
        await self.broadcast_state()

    async def finalize(self):
        async with self.lock:
            s = self.session
            if s.status != "reviewing":
                return
            counts = tally(s.votes)
            approved, why_es, why_en = decide(counts, self.charter.decision)
            if approved:
                try:
                    receipt = self.storage.save(
                        self.charter, s.id, s.minutes, counts,
                        [(f"{w}: {a}" if w else a, b) for (a, b), w in zip(s.captions, s.who)], bytes(s.pcm))
                except (OSError, VaultError) as exc:
                    log.error("saving failed: %s", exc)
                    await self.broadcast({"type": "notice", "es": f"No se pudo guardar: {exc}",
                                          "en": f"Could not save: {exc}"})
                    return
            else:
                receipt = self.storage.rejected_receipt(s.id, counts, why_es, why_en, self.charter.version)
            receipt["reason"] = {"es": why_es, "en": why_en}
            s.forget()
            s.receipt = receipt
            s.status = "closed"
            await self.broadcast_state()

    async def discard(self):
        s = self.session
        if s.status not in ("live", "drafting", "reviewing"):
            return
        if self.task:
            self.task.cancel()
        counts = tally(s.votes)
        s.forget()
        s.receipt = self.storage.rejected_receipt(
            s.id, counts, "La persona facilitadora descartó la reunión.", "The facilitator discarded the meeting.",
            self.charter.version)
        s.receipt["reason"] = {"es": "Descartada.", "en": "Discarded."}
        s.status = "closed"
        await self.broadcast_state()

    # -- amendments ------------------------------------------------------------------

    async def propose(self, changes: dict, ws: WebSocket):
        if self.session.status in ("live", "drafting", "reviewing"):
            await self.send(ws, {"type": "notice", "es": "Las reglas se cambian fuera de una reunión en curso.",
                                 "en": "Rules are changed outside a running meeting."})
            return
        changes = {k: v for k, v in changes.items() if k in AMENDABLE}
        try:
            new = proposed(self.charter, changes)
        except CharterError as exc:
            await self.send(ws, {"type": "notice", "es": f"Cambio no válido: {exc}", "en": f"Invalid change: {exc}"})
            return
        for language, addon_id in new.text_addons:
            problem = None if addon_id == self.charter.text_addon(language) else self.addon_problem(language, addon_id)
            if problem:
                await self.send(ws, {"type": "notice", "es": problem[0], "en": problem[1]})
                return
        diff = differences(self.charter, new)
        if not diff:
            await self.send(ws, {"type": "notice", "es": "Ese cambio no modifica ninguna regla.",
                                 "en": "That change does not alter any rule."})
            return
        self.amendment = Amendment(new, changes, diff)
        self.charter_notice = None
        await self.broadcast_state()

    def addon_problem(self, language: str, addon_id: str) -> tuple[str, str] | None:
        """Why this add-on can't be proposed yet, in Spanish and English, or None."""
        found = next((a for a in self.storage.list_addons() if a["language"] == language and a["id"] == addon_id), None)
        if not found:
            return ("Ese complemento no está en la unidad.", "That add-on is not on the drive.")
        if addon_id not in getattr(self.llm, "addons", {}):
            return ("Ese complemento no está cargado: es para otro modelo de texto, o se agregó después de iniciar Sala.",
                    "That add-on is not loaded: it is for another text model, or was added after Sala started.")
        if found["withdrawn"]:
            return ("Se entrenó con pares que ya se borraron. Hay que entrenar otro sin ellos.",
                    "It was trained on pairs that have since been deleted. Train another without them.")
        if sum(found["rated"].values()) < MIN_RATED:
            return (f"Primero comparen al menos {MIN_RATED} frases con el modelo base.",
                    f"First compare at least {MIN_RATED} sentences with the base model.")
        return None

    async def decide_amendment(self, withdraw: bool = False):
        async with self.lock:
            a = self.amendment
            if not a:
                return
            counts = tally(a.votes)
            if withdraw:
                approved, why_es, why_en = False, "La propuesta se retiró.", "The proposal was withdrawn."
            else:
                approved, why_es, why_en = decide(counts, self.charter.amendments)
            if approved:
                try:
                    old_version = self.charter.version
                    self.charter = write_amended(self.charter, a.new, self.storage.charter_dir)
                    self.storage.keep_charter(self.charter)
                except OSError as exc:
                    await self.broadcast({"type": "notice", "es": f"No se pudo escribir la carta: {exc}",
                                          "en": f"Could not write the charter: {exc}"})
                    return
                log.info("charter changed by the group: %s -> %s", old_version, self.charter.version)
            self.charter_notice = {
                "approved": approved, "diff": a.diff, "tally": counts,
                "reason": {"es": why_es, "en": why_en}, "version": self.charter.version,
            }
            self.amendment = None
            await self.broadcast_state()

    # -- emergencies ------------------------------------------------------------------------------

    def stop_workshop(self, client_id: str | None, es: str = "", en: str = ""):
        """Stop one person's workshop job, or everyone's (client_id None), telling them why."""
        for cid, job in list(self.workshop_jobs.items()):
            if client_id is None or cid == client_id:
                job.cancel()
                self.workshop_jobs.pop(cid, None)
                ws = self.clients.get(cid, (None, None))[0]
                if ws is not None and es:
                    asyncio.create_task(self.send(ws, {"type": "workshop", "state": "stopped", "es": es, "en": en}))

    async def forget_now(self, reason_es: str = "Se borró todo de la memoria.",
                         reason_en: str = "Everything was erased from memory.", destroy: bool = False):
        """Stop the meeting, erase it from memory, forget the key, and send every phone away."""
        async with self.lock:
            if self.task:
                self.task.cancel()
            self.stop_workshop(None)
            self.session.forget()
            self.session.votes.clear()
            self.session.status = "idle"
            self.session.receipt = None
            self.amendment = None
            self.charter_notice = None
            deleted = self.storage.destroy() if destroy else 0
            self.storage.lock()
            self.locked = True
            self.join_code = new_join_code() if self.charter.join_code else ""
            leaving = []
            for client_id, (ws, role) in list(self.clients.items()):
                if role == "participant":
                    await self.send(ws, {"type": "gone", "es": reason_es, "en": reason_en})
                    self.clients.pop(client_id, None)
                    leaving.append(ws)
            await asyncio.gather(*(self.close_client(ws, 4000) for ws in leaving))
            log.warning("emergency: %s%s", "key destroyed, " if destroy else "", "memory cleared and key forgotten")
            await self.broadcast_state()
            return deleted

    async def destroy_key(self, confirm: str, ws: WebSocket):
        if not self.charter.destroy_key:
            await self.send(ws, {"type": "notice", "es": "La carta no permite destruir la clave.",
                                 "en": "The charter does not allow destroying the key."})
            return
        if confirm.strip().upper() not in ("DESTRUIR", "DESTROY"):
            await self.send(ws, {"type": "notice", "es": "Escribe DESTRUIR para confirmar.",
                                 "en": "Type DESTROY to confirm."})
            return
        deleted = await self.forget_now("Se destruyó la clave del grupo.", "The group's key was destroyed.",
                                        destroy=True)
        await self.send(ws, {"type": "notice", "es": f"Clave destruida. Archivos borrados: {deleted}.",
                             "en": f"Key destroyed. Files deleted: {deleted}."})

    async def auto_lock_loop(self):
        minutes = self.charter.auto_lock_minutes
        if minutes <= 0:
            return
        while True:
            await asyncio.sleep(min(15, minutes * 60 / 4))
            idle = time.monotonic() - self.last_activity
            busy = self.session.status in ("live", "drafting", "reviewing") or self.amendment or self.workshop_jobs
            if not self.locked and not busy and idle >= minutes * 60:
                await self.forget_now("Se bloqueó por inactividad.", "Locked after being left idle.")

    # -- ask --------------------------------------------------------------

    async def ask(self, question: str, role: str, ws: WebSocket):
        rule = self.charter.ask_records
        allowed = rule == "anyone" or (rule == "facilitator" and role == "facilitator")
        if not allowed:
            await self.send(ws, {"type": "answer", "ok": False,
                                 "es": "La carta no permite hacer preguntas sobre las actas.",
                                 "en": "The charter does not allow questions about the minutes."})
            return
        question = question.strip()[:500]
        if not question:
            return
        if self.locked:
            await self.send(ws, {"type": "answer", "ok": False,
                                 "es": "Está bloqueado. Hay que reiniciar el programa con la clave.",
                                 "en": "It is locked. Restart the program with the passphrase."})
            return
        hits = self.storage.search(question)
        if not hits:
            await self.send(ws, {"type": "answer", "ok": True, "question": question, "sources": [],
                                 "text": "No encontré nada sobre eso en las actas guardadas. / "
                                         "I found nothing about that in the saved minutes."})
            return
        try:
            text = await self.llm.answer(question, hits)
        except Exception as exc:
            log.error("answer failed: %s", exc)
            text = "No se pudo escribir la respuesta. / The answer could not be written."
        # The question and answer go only to the person who asked, and are not saved.
        await self.send(ws, {"type": "answer", "ok": True, "question": question, "text": text,
                             "sources": [h["date"] for h in hits]})


async def workshop(room: "Room", client_id: str, role: str, ws: WebSocket, msg: dict):
    def say(state: str, **extra):
        return room.send(ws, {"type": "workshop", "state": state, **extra})

    rule = room.charter.workshop
    if not (rule == "anyone" or (rule == "facilitator" and role == "facilitator")):
        await say("refused", es="La carta no permite usar el taller.", en="The charter does not allow the workshop.")
        return
    if room.locked:
        await say("refused", es="Está bloqueado. Hay que reiniciar el programa.", en="It is locked. Restart the program.")
        return
    if room.session.status in ("live", "drafting"):
        await say("refused", es="Durante la reunión el modelo se usa para los subtítulos. Úsenlo después.",
                  en="During the meeting the model is busy with captions. Use it afterwards.")
        return
    task, target = str(msg.get("task", "")), str(msg.get("target", "en"))
    source = str(msg.get("source", ""))
    text = str(msg.get("text", "")).strip()
    loaded = getattr(room.llm, "addons", {})
    addon = next((room.charter.text_addon(c) for c in (source, target)
                  if task == "translate" and room.charter.text_addon(c) in loaded), None)
    if task not in WORKSHOP_TASKS or not text or not (target in WELL_SUPPORTED or (task == "translate" and addon
                                                                                   and room.charter.text_addon(target))):
        await say("refused", es="Falta el texto o la tarea.", en="The text or the task is missing.")
        return
    if len(text) > WORKSHOP_MAX_CHARS:
        await say("refused", es=f"El texto es muy largo: hasta {WORKSHOP_MAX_CHARS} letras.",
                  en=f"The text is too long: up to {WORKSHOP_MAX_CHARS} characters.")
        return
    if room.workshop_turn.locked():
        await say("waiting")
    try:
        async with room.workshop_turn:
            room.last_activity = time.monotonic()
            await say("start")
            examples = (room.storage.translation_examples(text, target)
                        if task == "translate" and room.charter.translations else [])
            history = clean_history(msg.get("history")) if task == "ask" else []
            async for piece in room.llm.workshop(task, text, target, room.charter.words, examples, addon, history):
                await say("chunk", text=piece)
            await say("done")
            room.last_activity = time.monotonic()
    except asyncio.CancelledError:
        raise
    except Exception as exc:   # the text itself is never logged
        log.error("workshop failed: %s", type(exc).__name__)
        await say("refused", es="El modelo no pudo terminar. Intenten otra vez.", en="The model could not finish. Try again.")
    finally:
        room.workshop_jobs.pop(client_id, None)


def create_app(room: Room) -> FastAPI:
    app = FastAPI(title="Sala Común", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        host = request.headers.get("host")
        if not allowed_host(host):
            return PlainTextResponse("Unknown host.", status_code=421)
        length = request.headers.get("content-length")
        if request.headers.get("transfer-encoding") and length is None:
            return PlainTextResponse("Length required.", status_code=411)
        if length and (not length.isdigit() or int(length) > MAX_BODY_BYTES):
            return PlainTextResponse("Too large.", status_code=413)
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers[name] = value.replace("{ws}", f"ws://{host} wss://{host}")
        if room.charter.https:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.on_event("startup")
    async def _startup():
        try:
            room.storage.keep_charter(room.charter)
        except OSError as exc:
            log.warning("could not copy the charter to the data folder: %s", exc)
        removed = room.storage.purge_expired()
        if removed:
            log.info("deleted %d expired minutes under the charter", len(removed))

        async def hourly():
            while True:
                await asyncio.sleep(3600)
                room.storage.purge_expired()

        asyncio.create_task(hourly())
        asyncio.create_task(room.auto_lock_loop())

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/facilitator")
    async def facilitator():
        return FileResponse(STATIC / "index.html")

    @app.get("/screen")
    async def screen(request: Request):
        # /screen: loopback only.
        if not is_local(request.client.host if request.client else None):
            raise HTTPException(403, "The room screen opens only on this computer. / "
                                     "La pantalla de la sala solo se abre en esta computadora.")
        return FileResponse(STATIC / "index.html")

    @app.get("/static/{name}")
    async def static(name: str):
        path = STATIC / name
        if not path.is_file() or path.parent != STATIC:
            raise HTTPException(404)
        return FileResponse(path)

    def may_read(request: Request, code: str, key: str) -> bool:
        """With a join code, reading the charter and minutes needs the code (or the key, or this computer)."""
        if not room.charter.join_code:
            return True
        address = request.client.host if request.client else ""
        if is_local(address) or (key and secrets.compare_digest(key, room.key)):
            return True
        return not room.code_blocked(address) and room.code_ok(address, code)

    # -- language samples (facilitator only) ------------------------------------------

    def require_facilitator(request: Request, key: str) -> None:
        address = request.client.host if request.client else ""
        if not (key and secrets.compare_digest(key, room.key)
                and (room.charter.facilitator_from_phone or is_local(address))):
            raise HTTPException(403, "Facilitator only. / Solo la facilitación.")

    def require_this_computer(request: Request, key: str) -> None:
        require_facilitator(request, key)
        if not is_local(request.client.host if request.client else ""):
            raise HTTPException(403, "Only from this computer. / Solo desde esta computadora.")

    @app.post("/api/package")
    async def make_package(request: Request, key: str = Query(default="")):
        """An encrypted package for Morral with what the charter lets members carry. Shown once."""
        require_this_computer(request, key)
        try:
            path, secret, manifest = await asyncio.to_thread(
                package.make, room.charter, room.storage, room.storage.root / "paquetes")
        except package.PackageError as exc:
            raise HTTPException(400, str(exc))
        except VaultError:
            raise HTTPException(423, "Unlock the minutes first. / Primero abra las actas con la clave.")
        return JSONResponse({"name": Path(path).name, "passphrase": secret,
                             "words": bool(manifest["words"]), "documents": len(manifest["documents"]),
                             "speech": len(manifest["speech"]), "addons": len(manifest["addons"]), "size": Path(path).stat().st_size})

    @app.get("/package/{name}")
    async def get_package(request: Request, name: str, key: str = Query(default="")):
        require_this_computer(request, key)
        path = room.storage.root / "paquetes" / name
        if "/" in name or not name.endswith(package.SUFFIX) or not path.is_file():
            raise HTTPException(404, "Not found. / No existe.")
        return FileResponse(path, media_type="application/octet-stream", filename=name)

    @app.get("/api/samples")
    async def samples(request: Request, key: str = Query(default="")):
        require_facilitator(request, key)
        return JSONResponse(room.storage.list_samples())

    @app.post("/api/samples")
    async def add_sample(request: Request, key: str = Query(default="")):
        # JSON with the recording in base64, read only after the key is checked and kept in memory.
        require_facilitator(request, key)
        if not room.charter.samples:
            raise HTTPException(403, "The charter does not keep voice samples. / La carta no guarda muestras de voz.")
        try:
            sent = json.loads(await read_body(request, MAX_BODY_BYTES))
            language, text, consent = str(sent["language"]), str(sent["text"]), sent.get("consent")
            train = sent.get("train") == "yes" and room.charter.training
            teach = sent.get("teach") == "yes" and room.charter.translations
            translation = str(sent.get("translation", ""))[:2000]
            translation_language = str(sent.get("translation_language", ""))
            if translation_language not in ("es", "en"):
                translation_language = "es"
            data = base64.b64decode(sent["audio"], validate=True)
        except (ValueError, KeyError, TypeError):
            raise HTTPException(400, "Could not read that recording. / No se pudo leer esa grabación.")
        if consent != "yes":
            raise HTTPException(400, "Consent needed. / Hace falta el permiso.")
        if language not in room.charter.meeting_languages() or not text.strip() or len(text) > 2000:
            raise HTTPException(400, "Language or text missing. / Falta el idioma o el texto.")
        if not data or len(data) > MAX_SAMPLE_BYTES:
            raise HTTPException(413, "Recording too long or empty. / La grabación está vacía o es muy larga.")
        try:
            wav = await to_sample_wav(data)
        except RuntimeError:
            raise HTTPException(400, "Could not read that recording. / No se pudo leer esa grabación.")
        try:
            sample_id = room.storage.save_sample(language, wav, text.strip(), room.charter.encrypt, train=train,
                                                 translation=translation, translation_language=translation_language,
                                                 teach=teach)
        except VaultError:
            raise HTTPException(423, "Locked. / Bloqueado.")
        return JSONResponse({"id": sample_id})

    @app.get("/api/models")
    async def models(request: Request, key: str = Query(default="")):
        require_facilitator(request, key)
        try:
            found = room.storage.list_models()
        except VaultError:
            raise HTTPException(423, "Locked. / Bloqueado.")
        return JSONResponse({"models": found, "chosen": dict(room.charter.speech_models), "loaded": room.omni_weights})

    @app.get("/api/addons")
    async def addons_list(request: Request, key: str = Query(default="")):
        require_facilitator(request, key)
        try:
            found = room.storage.list_addons()
        except VaultError:
            raise HTTPException(423, "Locked. / Bloqueado.")
        return JSONResponse({"addons": found, "chosen": dict(room.charter.text_addons),
                             "loaded": list(getattr(room.llm, "addons", {})), "need": MIN_RATED})

    @app.post("/api/addons/{language}/{addon_id}/next")
    async def addon_next(request: Request, language: str, addon_id: str, key: str = Query(default="")):
        """The next held-out sentence, translated twice, once by the text model alone and once with the
        add-on, in random order. The page never learns which is which until the verdict is in."""
        require_facilitator(request, key)
        if room.session.status in ("live", "drafting", "reviewing"):
            raise HTTPException(409, "Durante la reunión el modelo se usa para los subtítulos. / "
                                     "During the meeting the model is busy with captions.")
        if addon_id not in getattr(room.llm, "addons", {}):
            raise HTTPException(409, "Ese complemento no está cargado. / That add-on is not loaded.")
        try:
            report = room.storage.addon_report(language, addon_id)
            pairs = {p["id"]: p for p in room.storage.translation_pairs()}
            rated = {r["item"] for r in room.storage.addon_ratings(language, addon_id)}
        except VaultError:
            raise HTTPException(423, "Locked. / Bloqueado.")
        if not report:
            raise HTTPException(404, "Not found. / No existe.")
        into = report.get("into", "es")
        items = [(f"{i}:{way}", pairs[i], way) for i in report.get("held_out", []) if i in pairs
                 for way in ("from", "into")]
        todo = [x for x in items if x[0] not in rated]
        if not todo:
            return JSONResponse({"done": True, "rated": len(rated)})
        item, pair, way = todo[0]
        source, reference, target = ((pair["text"], pair["translation"], into) if way == "from"
                                     else (pair["translation"], pair["text"], language))

        async def translate(use: str | None) -> str:
            return "".join([piece async for piece in room.llm.workshop(
                "translate", source, target, room.charter.words, (), use)]).strip()

        try:
            async with room.workshop_turn:
                room.last_activity = time.monotonic()
                base, tuned = await translate(None), await translate(addon_id)
        except Exception as exc:    # the text itself is never logged
            log.error("add-on comparison failed: %s", type(exc).__name__)
            raise HTTPException(500, "El modelo no pudo terminar. / The model could not finish.")
        addon_first = secrets.randbelow(2) == 0
        token = secrets.token_urlsafe(8)
        room.trials = dict(list(room.trials.items())[-20:])
        room.trials[token] = {"language": language, "addon": addon_id, "item": item, "addon_first": addon_first}
        a, b = (tuned, base) if addon_first else (base, tuned)
        return JSONResponse({"token": token, "source": source, "reference": reference, "a": a, "b": b,
                             "left": len(todo) - 1, "rated": len(rated),
                             "target": {"code": target, **room.charter.language_name(target)}})

    @app.post("/api/addons/{language}/{addon_id}/rate")
    async def addon_rate(request: Request, language: str, addon_id: str, key: str = Query(default="")):
        require_facilitator(request, key)
        body = await request.json()
        trial = room.trials.pop(str(body.get("token", "")), None)
        verdict = str(body.get("verdict", ""))
        if not trial or trial["language"] != language or trial["addon"] != addon_id or verdict not in ("a", "b", "same", "neither"):
            raise HTTPException(400, "Not a verdict. / No es un voto válido.")
        choice = verdict if verdict in ("same", "neither") else (
            "addon" if (verdict == "a") == trial["addon_first"] else "base")
        try:
            room.storage.rate_addon(language, addon_id, trial["item"], choice)
        except VaultError:
            raise HTTPException(423, "Locked. / Bloqueado.")
        return JSONResponse({"ok": True})

    @app.delete("/api/samples/{language}/{sample_id}")
    async def delete_sample(request: Request, language: str, sample_id: str, key: str = Query(default="")):
        require_facilitator(request, key)
        return JSONResponse({"deleted": room.storage.delete_sample(language, sample_id)})

    @app.post("/api/samples/test")
    async def test_samples(request: Request, key: str = Query(default=""), language: str = Query(...)):
        require_facilitator(request, key)
        if room.session.status in ("live", "drafting"):
            raise HTTPException(409, "During a meeting the model is busy. / Durante la reunión el modelo está ocupado.")
        stt = room.stt_omni if "_" in language else room.stt
        await room.use_group_model(language)
        results, errors, errors_plain, letters, letters_plain = [], 0, 0, 0, 0
        for item in room.storage.list_samples():
            if item["language"] != language:
                continue
            try:
                found = room.storage.read_sample(language, item["id"])
            except VaultError:
                raise HTTPException(423, "Locked. / Bloqueado.")
            if not found:
                continue
            wav, said = found
            try:
                heard = await stt.transcribe(wav, (), language=language)
            except Exception:
                raise HTTPException(502, "The speech model did not answer. / El modelo de voz no respondió.")
            e, n = langtest.cer(said, heard)
            e2, n2 = langtest.cer(said, heard, marks=False)
            errors, letters, errors_plain, letters_plain = errors + e, letters + n, errors_plain + e2, letters_plain + n2
            results.append({"id": item["id"], "said": said, "heard": heard, "cer": min(100, round(100 * e / max(n, 1)))})
        return JSONResponse({"language": language, "samples": results, "group_model": room.omni_weights if "_" in language else None,
                             "cer": min(100, round(100 * errors / letters)) if letters else None,
                             "cer_plain": min(100, round(100 * errors_plain / letters_plain)) if letters_plain else None})

    @app.get("/charter")
    async def charter_text(request: Request, code: str = Query(default=""), key: str = Query(default="")):
        if not may_read(request, code, key):
            raise HTTPException(403, "Join code needed. / Hace falta el código.")
        return PlainTextResponse(Path(room.charter.path).read_text(encoding="utf-8"),
                                 media_type="text/markdown; charset=utf-8")

    @app.get("/api/minutes")
    async def list_minutes(request: Request, code: str = Query(default=""), key: str = Query(default="")):
        if not may_read(request, code, key):
            raise HTTPException(403, "Join code needed. / Hace falta el código.")
        return JSONResponse(room.storage.list_minutes())

    @app.get("/export/{session_id}")
    async def export(request: Request, session_id: str, key: str = Query(default=""),
                     code: str = Query(default="")):
        if not may_read(request, code, key):
            raise HTTPException(403, "Join code needed. / Hace falta el código.")
        rule = room.charter.export
        if rule == "nobody":
            raise HTTPException(403, "The charter says no one can take the minutes off this computer. / "
                                     "La carta dice que nadie puede sacar el acta de esta computadora.")
        if rule == "facilitator" and not secrets.compare_digest(key, room.key):
            raise HTTPException(403, "The charter says only the facilitator can download the minutes. / "
                                     "La carta dice que solo la persona facilitadora puede descargar el acta.")
        try:
            text = room.storage.read_minutes(session_id)
        except VaultError:
            raise HTTPException(423, "These minutes are encrypted and the program was started without the "
                                     "passphrase. / El acta está cifrada y el programa no tiene la clave.")
        if text is None:
            raise HTTPException(404, "Not found, or already deleted under the charter. / "
                                     "No existe, o ya se borró según la carta.")
        return Response(text, media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="acta-minutes-{session_id}.md"'})

    @app.websocket("/ws")
    async def ws(socket: WebSocket, key: str = Query(default=""), code: str = Query(default=""),
                 view: str = Query(default="")):
        if not allowed_host(socket.headers.get("host")) or not same_origin(socket.headers.get("origin"),
                                                                           socket.headers.get("host")):
            await socket.close(code=4403)
            return
        await socket.accept()
        address = socket.client.host if socket.client else ""
        local = is_local(address)
        if view == "screen" and local:
            role = "screen"
        elif key and secrets.compare_digest(key, room.key):
            if room.charter.facilitator_from_phone or local:
                role = "facilitator"
            else:
                role = "participant"
                await room.send(socket, {"type": "notice",
                                         "es": "La carta dice que la reunión solo se controla desde la computadora.",
                                         "en": "The charter says the meeting is controlled only from the computer."})
        else:
            role = "participant"
        if role == "participant":
            if room.code_blocked(address):
                await room.send(socket, {"type": "need_code", "blocked": True})
                await socket.close(code=4429)
                return
            if not room.code_ok(address, code):
                await room.send(socket, {"type": "need_code", "wrong": bool(code)})
                await socket.close(code=4401)
                return
        client_id = secrets.token_hex(6)
        room.clients[client_id] = (socket, role)
        room.outboxes[id(socket)] = Outbox(socket)
        await room.send(socket, {"type": "hello", "client_id": client_id, "role": role})
        await room.broadcast_state()
        try:
            while True:
                msg = await socket.receive_json()
                action = msg.get("action")
                if role == "screen":
                    continue
                if action == "vote" and room.session.status == "reviewing" and msg.get("vote") in VOTES:
                    room.session.votes[client_id] = msg["vote"]
                    await room.broadcast({"type": "tally", "tally": tally(room.session.votes)})
                elif action == "amend_vote" and room.amendment and msg.get("vote") in VOTES:
                    room.amendment.votes[client_id] = msg["vote"]
                    await room.broadcast({"type": "amend_tally", "tally": tally(room.amendment.votes)})
                elif action == "ask" and client_id not in room.asking:
                    room.asking.add(client_id)
                    task = asyncio.create_task(room.ask(str(msg.get("question", "")), role, socket))
                    task.add_done_callback(lambda _t, cid=client_id: room.asking.discard(cid))
                elif action == "workshop" and client_id not in room.workshop_jobs:
                    room.workshop_jobs[client_id] = asyncio.create_task(workshop(room, client_id, role, socket, msg))
                elif action == "workshop_stop":
                    room.stop_workshop(client_id, "Se detuvo.", "Stopped.")
                elif role != "facilitator":
                    continue
                elif action == "start":
                    await room.start()
                elif action == "stop":
                    asyncio.create_task(room.stop_and_draft())
                elif action == "edit":
                    await room.edit_minutes(str(msg.get("text", "")))
                elif action == "finalize":
                    await room.finalize()
                elif action == "discard":
                    await room.discard()
                elif action == "propose" and isinstance(msg.get("changes"), dict):
                    await room.propose(msg["changes"], socket)
                elif action == "decide_amendment":
                    await room.decide_amendment()
                elif action == "withdraw_amendment":
                    await room.decide_amendment(withdraw=True)
                elif action == "forget_now":
                    await room.forget_now()
                elif action == "destroy_key":
                    await room.destroy_key(str(msg.get("confirm", "")), socket)
                elif action == "set_languages":
                    await room.set_languages(str(msg.get("speech", "")), str(msg.get("captions", "")))
                elif action in ("model_download", "model_use"):
                    await room.model_job("download" if action == "model_download" else "switch", str(msg.get("name", "")))
                elif action == "model_cancel":
                    sm = room.speech_models
                    if room.model_task and sm and sm.working and sm.working["what"] == "download":
                        room.model_task.cancel()       # a switch cannot be stopped halfway
                elif action == "set_speaker":
                    await room.set_speaker(str(msg.get("name", "")), add=bool(msg.get("add")))
                elif action == "remove_speaker":
                    await room.remove_speaker(str(msg.get("name", "")))
                elif action == "new_code" and room.charter.join_code:
                    room.join_code = new_join_code()
                    await room.broadcast_state()
        except WebSocketDisconnect:
            pass
        except Exception as exc:
            log.debug("socket closed: %s", exc)
        finally:
            room.clients.pop(client_id, None)
            outbox = room.outboxes.pop(id(socket), None)
            if outbox:
                outbox.task.cancel()
            room.stop_workshop(client_id)
            room.session.votes.pop(client_id, None)
            if room.amendment:
                room.amendment.votes.pop(client_id, None)
            await room.broadcast_state()

    return app
