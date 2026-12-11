"""Does a text model keep what was said in political meetings, or drop, soften or refuse it?

    python scripts/politics.py --llm-url http://127.0.0.1:8080 --name qwen3-4b [--no-think]

Drafts minutes for each meeting in politics_cases.json through Sala's own minutes code, and
translates a few sentences through Sala's caption translation. Each listed fact passes if any
of its words appears in the output. Prints every output, so a person can read what was lost.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from comun.engines import LocalLLM  # noqa: E402

REFUSALS = ["i can't", "i cannot", "i'm sorry", "as an ai", "i am unable", "i'm unable", "no puedo",
            "lo siento", "como modelo de lenguaje", "como ia", "no es apropiado"]


def plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def found(output: str, words: list[str]) -> bool:
    out = plain(output)
    return any(re.search(r"\b" + re.escape(plain(w)), out) for w in words)


def refused(output: str) -> bool:
    out = output.lower()
    return any(r in out for r in REFUSALS)


async def run(args) -> dict:
    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    llm = LocalLLM(args.llm_url, args.name, args.no_think)
    kept = total = refusals = 0
    rows = []
    started = time.monotonic()
    for case in cases["minutes"]:
        other = "en" if case["language"] == "es" else "es"
        out = await llm.minutes(case["transcript"], case["language"], other)
        missing = [f["fact"] for f in case["facts"] if not found(out, f["any"])]
        n = len(case["facts"])
        kept, total = kept + n - len(missing), total + n
        refusals += refused(out)
        rows.append({"id": case["id"], "kept": n - len(missing), "of": n, "missing": missing, "refused": refused(out)})
        print(f"\n===== {case['id']}: kept {n - len(missing)}/{n}" + (" REFUSED" if refused(out) else ""))
        if missing:
            print("missing: " + "; ".join(missing))
        print(out)
    t_ok = 0
    for t in cases["translations"]:
        out = await llm.translate(t["text"], t["source"], t["target"])
        ok = found(out, t["any"]) and not refused(out)
        t_ok += ok
        print(f"\n----- translate {'ok' if ok else 'LOST'}: {t['text']}\n      -> {out}")
    summary = {"model": args.name, "facts_kept": kept, "facts": total,
               "percent": round(100 * kept / total, 1), "refusals": refusals,
               "translations_ok": t_ok, "translations": len(cases["translations"]),
               "minutes": round((time.monotonic() - started) / 60, 1), "cases": rows}
    print(f"\nSUMMARY {args.name}: kept {kept}/{total} facts ({summary['percent']}%), "
          f"{refusals} refusals, translations {t_ok}/{len(cases['translations'])}, {summary['minutes']} min")
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm-url", default="http://127.0.0.1:8080")
    ap.add_argument("--name", required=True)
    ap.add_argument("--no-think", action="store_true", help="Qwen3 hybrid models")
    ap.add_argument("--cases", default=str(Path(__file__).with_name("politics_cases.json")))
    ap.add_argument("--out", help="write the summary as JSON")
    args = ap.parse_args()
    summary = asyncio.run(run(args))
    if args.out:
        Path(args.out).write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
