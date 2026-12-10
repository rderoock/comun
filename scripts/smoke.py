"""Run a recording through the real models: captions, then draft minutes.

    python scripts/smoke.py reunion.wav [--charter charter.md]

Exits non-zero if no captions or no minutes come out.
"""
import argparse
import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import websockets

ROOT = Path(__file__).resolve().parents[1]
KEY = "smoke-test-key"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def until(ws, check, timeout):
    end = time.monotonic() + timeout
    while True:
        m = json.loads(await asyncio.wait_for(ws.recv(), max(0.1, end - time.monotonic())))
        if check(m):
            return m


async def meeting(port, seconds, minutes_timeout):
    async with websockets.connect(f"ws://127.0.0.1:{port}/ws?key={KEY}", proxy=None, max_size=None) as ws:
        await until(ws, lambda m: m["type"] == "state", 30)
        t0 = time.monotonic()
        await ws.send(json.dumps({"action": "start"}))
        captions = []
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                m = await until(ws, lambda m: m["type"] in ("caption", "notice"), end - time.monotonic())
            except asyncio.TimeoutError:
                break
            if m["type"] == "caption":
                captions.append((round(time.monotonic() - t0, 1), m["src"], m["tgt"]))
                print(f"  [{captions[-1][0]:6.1f}s] {m['src']}\n            {m['tgt']}", flush=True)
            else:
                print(f"  notice: {m['es']}", flush=True)
        t1 = time.monotonic()
        await ws.send(json.dumps({"action": "stop"}))
        st = await until(ws, lambda m: m["type"] == "state" and m["status"] == "reviewing", minutes_timeout)
        await ws.send(json.dumps({"action": "discard"}))
        return captions, st.get("minutes", ""), round(time.monotonic() - t1, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("recording")
    ap.add_argument("--charter", default=str(ROOT / "charter.md"))
    ap.add_argument("--seconds", type=float, default=None, help="how long to listen (default: the recording plus 60 s)")
    ap.add_argument("--minutes-timeout", type=float, default=900)
    args = ap.parse_args()

    length = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                   args.recording], capture_output=True, text=True).stdout.strip() or 60)
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "comun", "up", "--charter", args.charter, "--port", str(port),
                             "--key", KEY, "--from-file", args.recording,
                             "--data-dir", tempfile.mkdtemp(prefix="comun-smoke-")], cwd=ROOT)
    try:
        t0 = time.monotonic()
        while time.monotonic() - t0 < 900:
            if proc.poll() is not None:
                sys.exit("Común stopped while starting.")
            try:
                httpx.get(f"http://127.0.0.1:{port}/", timeout=1, trust_env=False)
                break
            except httpx.HTTPError:
                time.sleep(1)
        print(f"\nModels loaded in {time.monotonic() - t0:.0f} s. Playing {length:.0f} s of recording.\n", flush=True)
        captions, minutes, drafting = asyncio.run(meeting(port, args.seconds or length + 60, args.minutes_timeout))
        print(f"\nMinutes drafted in {drafting} s:\n\n{minutes}\n")
        print(json.dumps({"captions": len(captions), "recording_s": round(length),
                          "last_caption_at_s": captions[-1][0] if captions else None,
                          "minutes_chars": len(minutes or ""), "minutes_seconds": drafting}))
        if not captions or not minutes:
            sys.exit("No captions or no minutes came out.")
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(30)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    main()
