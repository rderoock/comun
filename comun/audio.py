"""Audio sources: microphone, file, or mock."""

from __future__ import annotations

import array
import asyncio
import io
import math
import os
import shutil
import sys
import wave

RATE = 16000
SAMPLE_BYTES = 2


def to_wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(SAMPLE_BYTES)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return buf.getvalue()


def loudness(pcm: bytes) -> float:
    """Root-mean-square level of a chunk, from 0 to 1."""
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768


def default_mic_command() -> list[str]:
    """Pick a recorder that exists on this machine (PipeWire or PulseAudio; ffmpeg on a Mac)."""
    if sys.platform == "darwin":
        if not shutil.which("ffmpeg"):
            raise RuntimeError("ffmpeg is needed to record on a Mac. Run scripts/install.sh, or: brew install ffmpeg")
        # COMUN_MIC picks another input; list them with: ffmpeg -f avfoundation -list_devices true -i ""
        device = os.environ.get("COMUN_MIC", ":default")
        return ["ffmpeg", "-loglevel", "error", "-f", "avfoundation", "-i", device,
                "-ac", "1", "-ar", "16000", "-f", "s16le", "-"]
    if shutil.which("parec"):
        return ["parec", "--format=s16le", "--rate=16000", "--channels=1", "--raw"]
    if shutil.which("pw-record"):
        return ["pw-record", "--format=s16", "--rate=16000", "--channels=1", "-"]
    if shutil.which("arecord"):
        return ["arecord", "-q", "-f", "S16_LE", "-r", "16000", "-c", "1", "-t", "raw"]
    raise RuntimeError(
        "No audio recorder found. Install pulseaudio-utils (for 'parec') inside the container, "
        "or use --from-file with a recording."
    )


def file_command(path: str) -> list[str]:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is needed to read a recording. Install it inside the container.")
    return ["ffmpeg", "-loglevel", "error", "-re", "-i", path, "-f", "s16le", "-ac", "1", "-ar", "16000", "-"]


async def chunks(command: list[str], seconds: float):
    """Yield raw audio chunks of about `seconds` length from a recorder process."""
    size = int(RATE * SAMPLE_BYTES * seconds)
    proc = await asyncio.create_subprocess_exec(
        *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )
    try:
        while True:
            try:
                data = await proc.stdout.readexactly(size)
            except asyncio.IncompleteReadError as end:
                if end.partial:
                    yield end.partial
                break
            yield data
    finally:
        if proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=3)
            except asyncio.TimeoutError:
                proc.kill()


async def mock_chunks(seconds: float):
    """Fake audio for mock mode: one loud-enough chunk every few seconds."""
    tone = array.array("h", [8000 if (i // 40) % 2 else -8000 for i in range(int(RATE * seconds))])
    while True:
        await asyncio.sleep(seconds)
        yield tone.tobytes()
