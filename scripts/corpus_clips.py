"""Save test clips from Meta's Omnilingual ASR corpus as WAV + TXT pairs for comun.langtest.

    python scripts/corpus_clips.py jmx_Latn clips/jmx --count 20

The corpus is on Hugging Face (facebook/omnilingual-asr-corpus, CC-BY-4.0). The clips come from
its test split, which the models were not trained on.
"""
import argparse
import subprocess
from pathlib import Path

from datasets import Audio, load_dataset


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("language")
    ap.add_argument("folder", type=Path)
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--max-seconds", type=float, default=30)
    args = ap.parse_args()

    ds = load_dataset("facebook/omnilingual-asr-corpus", args.language, split="test")
    ds = ds.cast_column("audio", Audio(decode=False))
    # The server trims audio to 40 s; skip longer clips so the reference matches what it hears.
    length = next((c for c in ds.column_names if "duration" in c.lower()), None)
    if length is None:
        raise SystemExit(f"No duration column in {ds.column_names}")
    ds = ds.filter(lambda row: row[length] <= args.max_seconds)
    args.folder.mkdir(parents=True, exist_ok=True)
    for i, row in enumerate(ds.select(range(min(args.count, len(ds))))):
        stem = args.folder / f"{i:03d}"
        raw = stem.with_suffix(".flac")
        raw.write_bytes(row["audio"]["bytes"])
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(raw), "-ar", "16000", "-ac", "1",
                        str(stem.with_suffix(".wav"))], check=True)
        raw.unlink()
        stem.with_suffix(".txt").write_text(row["raw_text"].strip() + "\n", encoding="utf-8")
    print(f"{args.language}: {min(args.count, len(ds))} clips in {args.folder}")


if __name__ == "__main__":
    main()
