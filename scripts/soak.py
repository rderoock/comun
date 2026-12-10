"""Load test: many clients, some reconnecting, one that stops reading.

    python scripts/soak.py --phones 40 --captions 1500

Reports caption gaps, server memory, and whether the stuck client stalls the others.
"""
import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import websockets

ROOT = Path(__file__).resolve().parents[1]
KEY = "soakkey"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def rss_mb(pid):
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024
    return 0.0


async def phone(port, code, stats, name, stop, churn=0.0):
    """A phone that reads captions; with churn, it drops its connection every so often and rejoins."""
    while not stop.is_set():
        try:
            async with websockets.connect(f"ws://127.0.0.1:{port}/ws?code={code}", proxy=None,
                                          max_size=None) as ws:
                started = time.monotonic()
                async for raw in ws:
                    m = json.loads(raw)
                    if m["type"] == "caption":
                        now = time.monotonic()
                        last = stats["last"].get(name)
                        if last is not None and not churn:
                            stats["gaps"].append(now - last)
                        stats["last"][name] = now
                        stats["count"][name] = stats["count"].get(name, 0) + 1
                    if stop.is_set() or (churn and time.monotonic() - started > churn):
                        break
        except (OSError, websockets.WebSocketException):
            await asyncio.sleep(0.2)


def stuck_phone(port, code):
    """Joins, then never reads again: its socket buffers fill up, like a phone asleep on weak Wi-Fi."""
    s = socket.create_connection(("127.0.0.1", port))
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    s.sendall((f"GET /ws?code={code} HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
    return s


async def main(args):
    port = free_port()
    data = Path(tempfile.mkdtemp(prefix="comun-soak-"))
    env = dict(os.environ, COMUN_MOCK_DELAY=str(args.delay))
    proc = subprocess.Popen([sys.executable, "-m", "comun", "--mock", "--key", KEY, "--port", str(port),
                             "--charter", str(ROOT / "charter.md"), "--data-dir", str(data),
                             "--chunk-seconds", str(args.chunk)], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                httpx.get(f"http://127.0.0.1:{port}/", timeout=0.5, trust_env=False)
                break
            except httpx.HTTPError:
                time.sleep(0.1)
        fac = await websockets.connect(f"ws://127.0.0.1:{port}/ws?key={KEY}", proxy=None, max_size=None)
        code = None
        while code is None:
            m = json.loads(await fac.recv())
            if m["type"] == "state":
                code = m["join_code"]

        stats = {"gaps": [], "last": {}, "count": {}}
        stop = asyncio.Event()
        tasks = [asyncio.create_task(phone(port, code, stats, f"p{i}", stop,
                                           churn=args.churn if i < args.churners else 0.0))
                 for i in range(args.phones)]
        stuck = stuck_phone(port, code) if args.stuck else None
        await asyncio.sleep(1)
        rss0 = rss_mb(proc.pid)
        t0 = time.monotonic()
        await fac.send(json.dumps({"action": "start"}))

        async def drain_facilitator():
            async for _ in fac:
                pass
        drainer = asyncio.create_task(drain_facilitator())
        steady = [f"p{i}" for i in range(args.churners, args.phones)]
        marks = {}
        while True:
            await asyncio.sleep(0.5)
            done = min((stats["count"].get(n, 0) for n in steady), default=0)
            for mark in (args.captions // 3, args.captions):
                if done >= mark and mark not in marks:
                    marks[mark] = rss_mb(proc.pid)
            if done >= args.captions or time.monotonic() - t0 > args.timeout:
                break
        elapsed = time.monotonic() - t0
        drainer.cancel()
        await fac.send(json.dumps({"action": "stop"}))
        await asyncio.sleep(1)
        stop.set()
        for t in tasks:
            t.cancel()
        await fac.close()
        if stuck:
            stuck.close()

        gaps = sorted(stats["gaps"])
        counts = [stats["count"].get(n, 0) for n in steady]
        report = {
            "captions_per_steady_phone": [min(counts), max(counts)],
            "seconds": round(elapsed, 1),
            "captions_per_second": round(min(counts) / elapsed, 1),
            "median_gap_s": round(gaps[len(gaps) // 2], 3) if gaps else None,
            "p99_gap_s": round(gaps[int(len(gaps) * 0.99)], 3) if gaps else None,
            "max_gap_s": round(gaps[-1], 3) if gaps else None,
            "rss_mb": {"start": round(rss0, 1), **{str(k): round(v, 1) for k, v in marks.items()}},
            "server_alive": proc.poll() is None,
        }
        print(json.dumps(report, indent=2))
        return report
    finally:
        proc.terminate()
        proc.wait(10)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--phones", type=int, default=40)
    ap.add_argument("--churners", type=int, default=5, help="phones that drop and rejoin")
    ap.add_argument("--churn", type=float, default=4.0, help="seconds a churning phone stays before dropping")
    ap.add_argument("--stuck", action="store_true", help="add one phone that stops reading")
    ap.add_argument("--captions", type=int, default=1500)
    ap.add_argument("--chunk", type=float, default=0.05)
    ap.add_argument("--delay", type=float, default=0.002)
    ap.add_argument("--timeout", type=float, default=600)
    asyncio.run(main(ap.parse_args()))
