import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(*args):
    return subprocess.run([sys.executable, "-m", "comun", *args], cwd=ROOT, capture_output=True, text=True, timeout=60)


def test_demo_refuses_a_charter_that_encrypts_or_keeps_nothing_on_disk(tmp_path):
    text = (ROOT / "charter.md").read_text(encoding="utf-8").replace("  encrypt: false", "  encrypt: true")
    charter = tmp_path / "charter.md"
    charter.write_text(text, encoding="utf-8")
    done = run("--demo", "--charter", str(charter), "--port", "0")
    assert done.returncode != 0 and "--demo" in done.stderr + done.stdout


def test_demo_data_lives_in_a_folder_that_is_removed(tmp_path):
    import argparse
    from comun import __main__ as m
    from comun.charter import Charter  # noqa: F401  (the example charter loads)
    args = argparse.Namespace(demo=True, data_dir=str(tmp_path / "never-used"))
    charter = m.load_charter(str(ROOT / "charter.md"))
    storage = m.open_storage(args, charter)
    assert storage.root != tmp_path / "never-used" and storage.root.exists() and storage.vault is None
    assert not (tmp_path / "never-used").exists()
