"""Character error rate of a speech server on local recordings.

A folder of clip.wav + clip.txt pairs (reference text):

    python -m comun.langtest FOLDER --url http://127.0.0.1:8082

Prints CER per clip and overall, with and without diacritics, and writes results.csv.
Rough guide: under 10% is usable for captions, over 30% is not.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import unicodedata
from pathlib import Path

import httpx


def normalize(text: str, marks: bool = True) -> str:
    text = unicodedata.normalize("NFC", text.lower())
    if not marks:
        text = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    text = re.sub(r"[^\w\s']", " ", text)
    return " ".join(text.split())


def edits(a: str, b: str) -> int:
    """Levenshtein distance between two strings."""
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer(reference: str, hypothesis: str, marks: bool = True) -> tuple[int, int]:
    ref, hyp = normalize(reference, marks), normalize(hypothesis, marks)
    return edits(ref, hyp), max(len(ref), 1)


def run(folder: Path, url: str, language: str = "") -> list[dict]:
    rows = []
    clips = sorted(p for p in folder.glob("*.wav") if p.with_suffix(".txt").exists())
    if not clips:
        sys.exit(f"No pairs of .wav and .txt files in {folder}.")
    with httpx.Client(timeout=300, trust_env=False) as client:
        for wav in clips:
            reference = wav.with_suffix(".txt").read_text(encoding="utf-8").strip()
            r = client.post(url.rstrip("/") + "/inference", files={"file": (wav.name, wav.read_bytes(), "audio/wav")},
                            data={"language": language, "response_format": "json"})
            r.raise_for_status()
            heard = r.json().get("text", "").strip()
            e1, n1 = cer(reference, heard, marks=True)
            e2, n2 = cer(reference, heard, marks=False)
            rows.append({"clip": wav.name, "reference": reference, "heard": heard,
                         "errors": e1, "letters": n1, "errors_no_marks": e2, "letters_no_marks": n2})
    return rows


def report(rows: list[dict]) -> tuple[float, float]:
    total = sum(r["errors"] for r in rows) / max(sum(r["letters"] for r in rows), 1)
    loose = sum(r["errors_no_marks"] for r in rows) / max(sum(r["letters_no_marks"] for r in rows), 1)
    return total, loose


def main(argv=None):
    p = argparse.ArgumentParser(prog="comun.langtest", description=__doc__.split("\n\n")[0])
    p.add_argument("folder", type=Path)
    p.add_argument("--url", default="http://127.0.0.1:8082", help="speech server (whisper-server or comun.omni_server)")
    p.add_argument("--language", default="", help="language code to send, e.g. jmx_Latn or es")
    args = p.parse_args(argv)
    rows = run(args.folder, args.url, args.language)
    for r in rows:
        print(f"\n  {r['clip']}  {100 * r['errors'] / r['letters']:.0f}% errores / errors")
        print(f"    dicho / said:   {r['reference']}")
        print(f"    oído / heard:   {r['heard']}")
    total, loose = report(rows)
    print(f"\n  Total: {100 * total:.1f}% de letras con error / of letters wrong"
          f"  ({100 * loose:.1f}% sin acentos ni tonos / ignoring accents and tones)")
    print("  Menos de 10%: sirve para subtítulos. Más de 30%: no sirve. / Under 10%: usable. Over 30%: not usable.\n")
    out = args.folder / "results.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"  Resultados / Results: {out}\n")


if __name__ == "__main__":
    main()
