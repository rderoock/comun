#!/usr/bin/env bash
# Build the engines, download the models and set up Común. Run once, online.
#
#   scripts/install.sh                  whisper.cpp, llama.cpp, Qwen3 4B, Común
#   scripts/install.sh --omnilingual    also Meta's Omnilingual speech models, for 1,600+ languages
#                                       such as Mixtec or O'odham (CPU PyTorch; --mixtec works too)
#     --omni-model=omniASR_CTC_1B       a larger speech model; test which one hears the language better
#   scripts/install.sh --better-speech  whisper large-v3-turbo instead of small
#   scripts/install.sh --text-model=ministral-3-3b   another text model from scripts/models.txt
#   scripts/install.sh --container      use distrobox even on Ubuntu/Debian
#   COMUN_PORTABLE=1 scripts/install.sh  engines that run on any x86-64 CPU with AVX2, not just this one
#
# On a Mac (macOS 14 or later, Apple silicon recommended) it uses Homebrew and builds the engines
# with Metal. Omnilingual needs Apple silicon. See MAC.md.
#
# On Fedora (any edition) it creates a distrobox container "comun" (Ubuntu 24.04) and
# re-runs itself inside. Engines and models go to $COMUN_HOME (default ~/comun-engines).

set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
COMUN_HOME="${COMUN_HOME:-$HOME/comun-engines}"
WHISPER_TAG="v1.9.6"
WHISPER_COMMIT="96ec4d9823e9d0211944172da35f9f29134af990"
LLAMA_TAG="b13133"
LLAMA_COMMIT="6a7b0a01df6f28d5784e9dfcc6c2cadac60a0839"
# PyPI has only Omnilingual 0.1.0, without the more accurate v2 models.
OMNI_SOURCE="https://github.com/facebookresearch/omnilingual-asr/archive/81f51e224ce9e74b02cc2a3eaf21b2d91d743455.tar.gz"
JOBS="$(nproc 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null || echo 4)"
MAC=0
[ "$(uname -s)" = Darwin ] && MAC=1

OMNI=0
SPEECH="whisper-small"
SYSTEM=1
MODELS=1
OMNI_MODEL="omniASR_CTC_300M"
TEXT_MODEL="qwen3-4b"
CONTAINER=0

for arg in "$@"; do
  case "$arg" in
    --omnilingual|--mixtec) OMNI=1 ;;
    --better-speech) SPEECH="whisper-turbo" ;;
    --skip-system) SYSTEM=0 ;;
    --no-models) MODELS=0 ;;
    --container) CONTAINER=1 ;;
    --omni-model=*) OMNI_MODEL="${arg#*=}" ;;
    --text-model=*) TEXT_MODEL="${arg#*=}" ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

say() { printf '\n== %s\n' "$*"; }
die() { printf '\n!! %s\n' "$*" >&2; exit 1; }

sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }

in_container() { [ -f /run/.containerenv ] || [ -f /.dockerenv ] || [ -n "${CONTAINER_ID:-}" ]; }

# Non-apt hosts (Fedora etc.): build in a distrobox container.
if [ "$MAC" = 0 ] && ! in_container && { [ "$CONTAINER" = 1 ] || [ -f /run/ostree-booted ] || ! command -v apt-get >/dev/null; }; then
  if ! command -v distrobox >/dev/null; then
    if command -v dnf >/dev/null && [ ! -f /run/ostree-booted ]; then
      say "Installing distrobox"
      sudo dnf install -y distrobox
    else
      die "distrobox is missing. On Fedora Atomic: rpm-ostree install distrobox, restart, and run this again."
    fi
  fi
  if ! distrobox list --no-color 2>/dev/null | awk -F'|' 'NR>1 {gsub(/ /,"",$2); print $2}' | grep -qx comun; then
    say "Making the 'comun' container (Ubuntu 24.04)"
    distrobox create --yes --name comun --image ubuntu:24.04
  fi
  say "Continuing inside the container"
  exec distrobox enter comun -- "$HERE/scripts/install.sh" "$@"
fi

SUDO=""
[ "$(id -u)" -ne 0 ] && SUDO="sudo"

PYTHON=python3
if [ "$MAC" = 1 ]; then
  command -v brew >/dev/null || die "Homebrew is missing. Install it from https://brew.sh, then run this again."
  [ "$SYSTEM" = 1 ] && {
    xcode-select -p >/dev/null 2>&1 || die "Run 'xcode-select --install' first, then this again."
    say "Installing Mac packages with Homebrew"
    brew install cmake ffmpeg gnupg python@3.12 libsndfile
  }
  PYTHON="$(brew --prefix python@3.12 2>/dev/null)/bin/python3.12"
  [ -x "$PYTHON" ] || PYTHON=python3
  if [ "$OMNI" = 1 ] && [ "$(uname -m)" != arm64 ]; then
    die "Omnilingual speech models need a Mac with Apple silicon (M1 or later). Run without --omnilingual."
  fi
fi

if [ "$SYSTEM" = 1 ] && command -v apt-get >/dev/null; then
  NEED=(build-essential cmake git python3-venv python3-pip pulseaudio-utils ffmpeg curl ca-certificates gnupg)
  [ "$OMNI" = 1 ] && NEED+=(libsndfile1)
  MISSING=()
  for pkg in "${NEED[@]}"; do dpkg -s "$pkg" >/dev/null 2>&1 || MISSING+=("$pkg"); done
  if [ "${#MISSING[@]}" -gt 0 ]; then
    say "Installing system packages: ${MISSING[*]}"
    $SUDO apt-get update
    $SUDO apt-get install -y "${MISSING[@]}"
  fi
fi

for tool in git cmake c++ curl python3; do
  command -v "$tool" >/dev/null || die "$tool is missing. Install it, or run without --skip-system."
done

mkdir -p "$COMUN_HOME/bin" "$COMUN_HOME/models" "$COMUN_HOME/src"

# Build a pinned release.
build() {
  local name="$1" repo="$2" tag="$3" commit="$4" target="$5"; shift 5
  local src="$COMUN_HOME/src/$name"
  if [ -x "$COMUN_HOME/bin/$target" ] && [ -f "$src/.comun-tag" ] && [ "$(cat "$src/.comun-tag")" = "$tag" ]; then
    echo "$target $tag is already built."
    return
  fi
  say "Building $target ($name $tag). This takes a few minutes."
  rm -rf "$src"
  git -c advice.detachedHead=false clone --quiet --depth 1 --branch "$tag" "$repo" "$src"
  # Tags can be moved; the commit cannot.
  [ "$(git -C "$src" rev-parse HEAD)" = "$commit" ] || die "$name $tag is not the expected commit $commit."
  # By default ggml compiles for this CPU only; a stick has to run on whatever laptop it meets.
  local extra=()
  [ "${COMUN_PORTABLE:-0}" = 1 ] && [ "$MAC" = 0 ] && extra+=(-DGGML_NATIVE=OFF)
  # On a Mac the GPU code (Metal) goes inside the program, so it runs from any folder.
  [ "$MAC" = 1 ] && extra+=(-DGGML_METAL=ON -DGGML_METAL_EMBED_LIBRARY=ON)
  cmake -S "$src" -B "$src/build" -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF ${extra[@]+"${extra[@]}"} "$@" >/dev/null
  cmake --build "$src/build" --target "$target" -j "$JOBS"
  install -m 755 "$src/build/bin/$target" "$COMUN_HOME/bin/$target"
  echo "$tag" > "$src/.comun-tag"
}

build whisper.cpp https://github.com/ggml-org/whisper.cpp "$WHISPER_TAG" "$WHISPER_COMMIT" whisper-server \
  -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_EXAMPLES=ON
# No bundled web UI (it would be downloaded at build time).
build llama.cpp https://github.com/ggml-org/llama.cpp "$LLAMA_TAG" "$LLAMA_COMMIT" llama-server \
  -DLLAMA_BUILD_TESTS=OFF -DLLAMA_CURL=OFF -DLLAMA_USE_PREBUILT_UI=OFF

# Download a model and verify its SHA-256.
fetch() {
  local want="$1" name file url sum
  read -r name file url sum < <(grep -E "^${want}[[:space:]]" "$HERE/scripts/models.txt")
  [ -n "${file:-}" ] || die "No model called $want in scripts/models.txt"
  local dest="$COMUN_HOME/models/$file"
  if [ ! -f "$dest" ]; then
    say "Downloading $file"
    curl --proto '=https' --tlsv1.2 -fL --retry 3 -C - -o "$dest.part" "$url"
    mv "$dest.part" "$dest"
  fi
  local got
  got="$(sha256 "$dest")"
  if [ "$sum" != "-" ] && [ "$got" != "$sum" ]; then
    rm -f "$dest"
    die "$file does not match its pinned fingerprint. It was deleted; run the installer again. If it fails twice, do not use this copy."
  fi
  grep -q "  $file\$" "$COMUN_HOME/models/SHA256SUMS" 2>/dev/null || echo "$got  $file" >> "$COMUN_HOME/models/SHA256SUMS"
  echo "$file  sha256 $got"
}

if [ "$MODELS" = 1 ]; then
  fetch "$SPEECH"
  fetch "$TEXT_MODEL"
fi

say "Setting up Sala Común"
cd "$HERE"
# A .venv made by another Python (for example on the host, before the container) has no pip here: start over.
if ! { [ -x .venv/bin/python ] && .venv/bin/python -m pip --version >/dev/null 2>&1; }; then
  rm -rf .venv
  "$PYTHON" -m venv .venv
fi
PY="$HERE/.venv/bin/python"
"$PY" -m pip install --quiet --upgrade pip
"$PY" -m pip install --quiet -r requirements.txt

if [ "$OMNI" = 1 ]; then
  # fairseq2n 0.6 needs Python 3.10-3.12 and torch 2.8.0. Install the CPU wheel first so pip
  # doesn't pull the CUDA build.
  "$PY" -c 'import sys; sys.exit(0 if (3, 10) <= sys.version_info[:2] <= (3, 12) else 1)' ||
    die "Omnilingual needs Python 3.10 to 3.12 (Ubuntu 24.04 has 3.12). This Python is $("$PY" -V)."
  say "Installing Omnilingual ASR (CPU PyTorch 2.8.0, about 1 GB)"
  if [ "$MAC" = 1 ]; then
    # PyPI's torch and fairseq2n wheels for Apple silicon are CPU/Metal builds already.
    "$PY" -m pip install --quiet torch==2.8.0 torchaudio==2.8.0
    "$PY" -m pip install --quiet "fairseq2n==0.6.*" --no-deps
  else
    "$PY" -m pip install --quiet torch==2.8.0 torchaudio==2.8.0 --index-url https://download.pytorch.org/whl/cpu
    # PyPI's fairseq2n is built against CUDA torch; use Meta's CPU build.
    "$PY" -m pip install --quiet "fairseq2n==0.6.*" --no-deps --index-url https://fair.pkg.atmeta.com/fairseq2/whl/pt2.8.0/cpu
  fi
  # fairseq2 needs numpy<2; pyarrow>=21 needs numpy>=2.
  "$PY" -m pip install --quiet "omnilingual-asr @ $OMNI_SOURCE" "pyarrow>=20,<21"
  if [ "$MODELS" = 1 ]; then
    say "Downloading the $OMNI_MODEL speech model from Meta"
    "$PY" -m comun.omni_server --preload --model "$OMNI_MODEL"
  fi
fi

WHISPER_FILE="$(awk -v n="$SPEECH" '$1==n {print $2}' "$HERE/scripts/models.txt")"
TEXT_FILE="$(awk -v n="$TEXT_MODEL" '$1==n {print $2}' "$HERE/scripts/models.txt")"
[ -n "$TEXT_FILE" ] || die "No text model called $TEXT_MODEL in scripts/models.txt"
"$PY" - "$COMUN_HOME" "$WHISPER_FILE" "$OMNI" "$OMNI_MODEL" "$TEXT_FILE" "$TEXT_MODEL" <<'EOF'
import json, sys
from pathlib import Path
home, whisper_file, mixtec, omni_model, text_file, text_model = sys.argv[1:]
engines = {
    "whisper_server": "bin/whisper-server",
    "whisper_model": f"models/{whisper_file}",
    "llama_server": "bin/llama-server",
    "llm_model": f"models/{text_file}",
    "no_think": text_model == "qwen3-4b",   # only the hybrid Qwen3 needs /no_think
    # What Aprende trains translation add-ons on. An add-on only loads into the model it was trained on.
    **({"llm_base": "Qwen/Qwen3-4B"} if text_model == "qwen3-4b" else {}),
    # Olmo 3's chat template trips llama.cpp's Jinja parser; its built-in detection reads it fine.
    "llm_args": ["--no-jinja"] if text_model == "olmo-3-7b" else [],
    "omni": mixtec == "1",
    "omni_model": omni_model,
}
(Path(home) / "engines.json").write_text(json.dumps(engines, indent=2) + "\n")
EOF

say "Done"
echo "Everything is in $COMUN_HOME. From here on no internet is needed."
echo
echo "Try it with no models:    .venv/bin/python -m comun up --mock"
echo "Start a meeting:           .venv/bin/python -m comun up --charter charter.md"
if [ -f /run/.containerenv ]; then
  echo "(Run these inside the container: distrobox enter comun)"
fi
