"""whisper-server-compatible HTTP wrapper for Meta's Omnilingual ASR (Apache 2.0).

    python -m comun.omni_server --lang jmx_Latn       # port 8082

The model downloads on first run (dl.fbaipublicfiles.com) and is cached. CTC models are
fastest; LLM models use the --lang hint and are usually more accurate. 3B/7B are too slow
for live captions on a CPU.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import sys
import wave
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from starlette.formparsers import MultiPartParser

# Uploads over 1 MB would otherwise go to a temporary file. Audio stays in memory.
MultiPartParser.spool_max_size = 16 * 1024 * 1024

log = logging.getLogger("comun.omni")
NAMES = json.loads((Path(__file__).parent / "languages.json").read_text(encoding="utf-8"))
MAX_SECONDS = 39.5   # the models accept up to 40 seconds per piece


def trim_wav(data: bytes) -> bytes:
    """Cut a WAV file to the models' 40-second limit."""
    with wave.open(io.BytesIO(data)) as r:
        params = r.getparams()
        frames = r.readframes(min(r.getnframes(), int(r.getframerate() * MAX_SECONDS)))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams(params)
        w.writeframes(frames)
    return buf.getvalue()


class Weights:
    """A group's trained weights (from Aprende) over the base model, swapped in and out without a restart."""

    def __init__(self, net):
        self.net = net
        self.current: str | None = None
        self._original: dict = {}

    def load(self, data: bytes, model_id: str) -> None:
        import torch
        # weights_only: a file from a drive is data, never code to run.
        state = torch.load(io.BytesIO(data), weights_only=True, map_location="cpu")
        params = dict(self.net.named_parameters())
        unknown = set(state) - set(params)
        if unknown:
            raise ValueError(f"these weights are for another model ({sorted(unknown)[0]})")
        self.reset()
        with torch.no_grad():
            for name, value in state.items():
                self._original[name] = params[name].detach().clone()
                params[name].copy_(value)
        self.current = model_id

    def reset(self) -> None:
        import torch
        params = dict(self.net.named_parameters())
        with torch.no_grad():
            for name, value in self._original.items():
                params[name].copy_(value)
        self._original.clear()
        self.current = None


def create_app(transcribe, lang: str, weights: Weights | None = None, model: str = "") -> FastAPI:
    """`transcribe(wav_bytes, lang) -> str` does the work; kept separate so it can be tested without the models."""
    app = FastAPI(title="Común speech (Omnilingual)", docs_url=None, redoc_url=None, openapi_url=None)
    lock = asyncio.Lock()

    @app.get("/")
    async def health():
        return {"ok": True, "lang": lang, "name": NAMES.get(lang, {}).get("en", lang), "model": model,
                "weights": weights.current if weights else None}

    def local_only(request: Request) -> None:
        if weights is None:
            raise HTTPException(404, "This server cannot change weights.")
        if not request.client or request.client.host not in ("127.0.0.1", "::1"):
            raise HTTPException(403, "Only from this computer.")

    @app.put("/weights")
    async def put_weights(request: Request):
        local_only(request)
        model_id = request.headers.get("x-model", "")
        data = await request.body()
        async with lock:
            try:
                await asyncio.get_running_loop().run_in_executor(None, weights.load, data, model_id)
            except Exception as exc:
                raise HTTPException(400, f"Could not load those weights: {exc}")
        log.info("using the group's model %s", model_id)
        return {"weights": weights.current}

    @app.delete("/weights")
    async def delete_weights(request: Request):
        local_only(request)
        async with lock:
            weights.reset()
        return {"weights": None}

    @app.post("/inference")
    async def inference(file: UploadFile = File(...), language: str = Form(default=""),
                        response_format: str = Form(default="json"), temperature: str = Form(default="0")):
        data = await file.read()
        if data[:4] != b"RIFF":
            raise HTTPException(400, "Send a WAV file.")
        # Común sends its own two-letter code (like "es"); a full Omnilingual code (like "jmx_Latn") wins.
        use = language if "_" in language else lang
        async with lock:   # one piece at a time; the model is the bottleneck anyway
            text = await asyncio.get_running_loop().run_in_executor(None, transcribe, trim_wav(data), use)
        return {"text": text.strip()}

    return app


def load_model(model: str, device: str):
    try:
        import torch
        from omnilingual_asr.models.inference.pipeline import ASRInferencePipeline
    except ImportError as exc:
        sys.exit(f"Omnilingual ASR could not load ({exc}). With internet: scripts/install.sh --mixtec")
    dtype = torch.float32 if device == "cpu" else torch.bfloat16
    log.info("loading %s on %s (the first time, this downloads the model)", model, device)
    pipeline = ASRInferencePipeline(model_card=model, device=device, dtype=dtype)
    is_llm = "_LLM_" in model

    def transcribe(wav: bytes, lang: str) -> str:
        return pipeline.transcribe([wav], lang=[lang] if is_llm else None, batch_size=1)[0]

    return transcribe, Weights(pipeline.model)


def main(argv=None):
    p = argparse.ArgumentParser(prog="comun.omni_server", description=__doc__.split("\n\n")[0])
    p.add_argument("--lang", default="jmx_Latn", help="language code, e.g. jmx_Latn; see --list")
    p.add_argument("--model", default="omniASR_CTC_300M",
                   help="the one install.sh downloads; larger: omniASR_CTC_1B, omniASR_LLM_1B (and _v2 versions)")
    p.add_argument("--device", default="cpu")
    p.add_argument("--host", default="127.0.0.1", help="keep 127.0.0.1 so the model is not reachable from the Wi-Fi")
    p.add_argument("--port", type=int, default=8082)
    p.add_argument("--list", metavar="WORD", nargs="?", const="", help="list supported Oaxacan-region varieties matching WORD")
    p.add_argument("--preload", action="store_true", help="download the model while online, then exit")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.preload:
        load_model(args.model, args.device)
        print(f"  {args.model} is downloaded and works offline from now on.")
        return

    if args.list is not None:
        word = args.list.lower()
        for code, n in sorted(NAMES.items(), key=lambda kv: kv[1]["en"]):
            if word in n["en"].lower() or word in n["es"].lower() or word in code:
                print(f"  {code:10s} {n['en']}  /  {n['es']}")
        return
    if args.lang not in NAMES:
        log.warning("%s is not in Común's list of Oaxacan-region varieties; the model may still know it", args.lang)
    transcribe, weights = load_model(args.model, args.device)
    app = create_app(transcribe, args.lang, weights, args.model)
    print(f"\n  Omnilingual speech: {NAMES.get(args.lang, {}).get('en', args.lang)} ({args.lang}), "
          f"model {args.model}, at http://{args.host}:{args.port}\n")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
