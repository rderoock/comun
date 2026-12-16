#!/bin/bash
# Abre la demostración de Sala Común en un Mac. Doble clic. / Opens the Sala Común demo on a Mac. Double-click.
#
# The demo plays a made-up meeting with stand-in models. It saves nothing and needs no installed models.
# The first time it needs internet for a minute, to set up its small Python environment.

cd "$(dirname "$0")" || exit 1
PY="$PWD/.venv/bin/python"
TITLE="Sala Común, demo"

if defaults read -g AppleLanguages 2>/dev/null | grep -q '"en'; then EN_FIRST=1; else EN_FIRST=0; fi
both() { if [ "$EN_FIRST" = 1 ]; then printf '%s\n\n%s' "$2" "$1"; else printf '%s\n\n%s' "$1" "$2"; fi; }
say() { osascript -e 'on run argv' -e 'display dialog (item 1 of argv) with title (item 2 of argv) buttons {"OK"} default button 1' -e 'end run' "$1" "$TITLE" >/dev/null 2>&1; }

if [ ! -x "$PY" ]; then
  echo "Preparando la demo (solo la primera vez, necesita internet)… / Setting up the demo (first time only, needs internet)…"
  if ! command -v python3 >/dev/null 2>&1; then
    say "$(both "Falta Python 3. Instala las herramientas de línea de comandos de Apple y vuelve a abrir este archivo." "Python 3 is missing. Install Apple's command line tools, then open this file again.")"
    exit 1
  fi
  if ! { python3 -m venv .venv && .venv/bin/pip install --quiet -r requirements.txt; }; then
    rm -rf .venv
    say "$(both "No se pudo preparar la demo. ¿Hay internet?" "The demo could not be set up. Is there internet?")"
    exit 1
  fi
fi

LOG="$(mktemp "${TMPDIR:-/tmp}/sala-demo.XXXXXX")"
"$PY" -m comun --demo >"$LOG" 2>&1 &
SALA=$!
trap 'kill "$SALA" 2>/dev/null; wait "$SALA" 2>/dev/null' EXIT INT TERM HUP

URL=""
for _ in $(seq 1 60); do
  URL=$(grep -o 'http[s]*://127.0.0.1:[0-9]*/facilitator?key=[A-Za-z0-9]*' "$LOG" | head -1)
  [ -n "$URL" ] && break
  kill -0 "$SALA" 2>/dev/null || break
  sleep 1
done
if [ -z "$URL" ]; then
  say "$(both "La demo no arrancó." "The demo didn't start.")

$(tail -n 8 "$LOG")"
  exit 1
fi

open "$URL"
echo
echo "La demo está corriendo. Cierra esta ventana para terminar. / The demo is running. Close this window to stop it."
wait "$SALA"
