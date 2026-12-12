#!/bin/bash
# Abre Sala Común en un Mac. Doble clic. / Opens Sala Común on a Mac. Double-click.
#
# The group's charter and minutes live on the group's own drive, in a folder called comun.
# Without one, they live in a folder called Sala in the home folder.

cd "$(dirname "$0")" || exit 1
HERE="$PWD"
PY="$HERE/.venv/bin/python"
ENGINES="${COMUN_HOME:-$HOME/comun-engines}/engines.json"
TITLE="Sala Común"

if defaults read -g AppleLanguages 2>/dev/null | grep -q '"en'; then EN_FIRST=1; else EN_FIRST=0; fi
both() { if [ "$EN_FIRST" = 1 ]; then printf '%s\n\n%s' "$2" "$1"; else printf '%s\n\n%s' "$1" "$2"; fi; }
say() { osascript -e 'on run argv' -e 'display dialog (item 1 of argv) with title (item 2 of argv) buttons {"OK"} default button 1' -e 'end run' "$1" "$TITLE" >/dev/null 2>&1; }

if [ ! -x "$PY" ] || [ ! -f "$ENGINES" ]; then
  say "$(both "Sala no está instalada. Abre Terminal y corre scripts/install.sh." "Sala is not installed. Open Terminal and run scripts/install.sh.")"
  exit 1
fi

pick_charter() {
  local rows=("reunion-comunitaria|Reunión comunitaria / Community meeting"
              "mixteco|Reunión en mixteco / Meeting in Mixtec"
              "archivo-de-lengua|Archivo de la lengua / Language archive"
              "alto-riesgo|Alto riesgo: no se guarda nada / High risk: nothing is kept"
              "community-meeting|Community meeting in English / Reunión en inglés")
  [ "$EN_FIRST" = 1 ] && rows=("${rows[4]}" "${rows[@]:0:4}")
  local labels="" row
  for row in "${rows[@]}"; do labels="$labels\"${row#*|}\", "; done
  local choice
  choice=$(osascript -e "choose from list {${labels%, }} with title \"$TITLE\" with prompt \"Reglas del grupo / The group's rules\"" 2>/dev/null)
  [ -n "$choice" ] && [ "$choice" != false ] || exit 0
  for row in "${rows[@]}"; do [ "${row#*|}" = "$choice" ] && { echo "$HERE/charters/${row%%|*}.md"; return; }; done
}

GROUP=""
for d in /Volumes/*/comun; do [ -f "$d/charter.md" ] && { GROUP="$d"; break; }; done
if [ -z "$GROUP" ]; then
  GROUP="$HOME/Sala"
  if [ ! -f "$GROUP/charter.md" ]; then
    template=$(pick_charter) || exit 0
    [ -n "$template" ] || exit 0
    mkdir -p "$GROUP" && cp "$template" "$GROUP/charter.md"
  fi
fi

LOG="$(mktemp -t sala)"
KEY="$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 16)"
"$PY" -m comun up --charter "$GROUP/charter.md" --data-dir "$GROUP/data" --engines "$ENGINES" --key "$KEY" >"$LOG" 2>&1 &
SALA=$!
trap 'kill "$SALA" 2>/dev/null; wait "$SALA" 2>/dev/null' EXIT INT TERM HUP

echo "Cargando los modelos… / Loading the models…"
URL=""
for _ in $(seq 1 240); do
  URL=$(grep -o 'http[s]*://127.0.0.1:[0-9]*/facilitator?key=[A-Za-z0-9]*' "$LOG" | head -1)
  [ -n "$URL" ] && break
  kill -0 "$SALA" 2>/dev/null || break
  sleep 1
done
if [ -z "$URL" ]; then
  say "$(both "Sala no arrancó." "Sala didn't start.")

$(tail -n 8 "$LOG")"
  exit 1
fi

PHONES=$(grep -o 'Participants / Participantes: *http[s]*://[0-9.]*:[0-9]*/' "$LOG" | head -1 | awk '{print $NF}')
CODE=$(grep -o 'Join code / Código para entrar: .*' "$LOG" | head -1 | sed 's/.*: //')
open "$URL"
say "$(both "Los teléfonos abren: ${PHONES:-(sin red)}   Código: ${CODE:--}" "Phones open: ${PHONES:-(no network)}   Code: ${CODE:--}")

$(both "Los teléfonos y esta computadora deben estar en el mismo Wi-Fi o router." "Phones and this computer must be on the same Wi-Fi or router.")"

echo
echo "Sala está corriendo. Cierra esta ventana para terminar. / Sala is running. Close this window to stop it."
wait "$SALA"
