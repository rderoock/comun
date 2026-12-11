#!/usr/bin/env bash
# Build Sala's bootable stick: Debian 13 with GNOME, Sala, its engines and, with --models, the
# models. The stick boots a site's own laptop (Windows or not) and writes nothing to its disk.
#
# Run as root on Debian 13, or in a privileged container from any Linux with Docker:
#   docker run --rm --privileged -v "$PWD":/src -w /src debian:trixie live/build.sh --models
#
#   --models              include the speech and text models (about 6 GB); without them Sala
#                         only runs with --mock, which is what the boot test uses
#   --text-model=NAME     a text model from scripts/models.txt (default qwen3-4b)
#   --lang=es|en          language and keyboard of the laptop's desktop (default es); Sala itself
#                         is always in both
#   --timezone=ZONE       e.g. America/Phoenix (default America/Mexico_City for es,
#                         America/Los_Angeles for en)
#   --test                add a self-test that runs at boot (for CI only)
#
# Result: live/out/sala-comun.iso and SHA256SUMS. Write the .iso to a stick of 8 GB or more
# with balenaEtcher, Rufus (in DD mode) or dd.

set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
WORK="${WORK:-/tmp/comun-live}"
OUT="$HERE/out"
MODELS=0
TEXT_MODEL="qwen3-4b"
LANG_CODE="es"
TIMEZONE=""
TEST=0

for arg in "$@"; do
  case "$arg" in
    --models) MODELS=1 ;;
    --text-model=*) TEXT_MODEL="${arg#*=}" ;;
    --lang=*) LANG_CODE="${arg#*=}" ;;
    --timezone=*) TIMEZONE="${arg#*=}" ;;
    --test) TEST=1 ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

case "$LANG_CODE" in
  es) LOCALE=es_MX.UTF-8; KEYBOARDS="latam us"; TIMEZONE="${TIMEZONE:-America/Mexico_City}" ;;
  en) LOCALE=en_US.UTF-8; KEYBOARDS="us latam"; TIMEZONE="${TIMEZONE:-America/Los_Angeles}" ;;
  *) echo "--lang must be es or en." >&2; exit 2 ;;
esac
[ -e "/usr/share/zoneinfo/$TIMEZONE" ] || [ ! -d /usr/share/zoneinfo ] || { echo "Unknown time zone: $TIMEZONE" >&2; exit 2; }
set -- $KEYBOARDS
KEYBOARD="$1"

[ "$(id -u)" = 0 ] || { echo "live-build needs root (or a privileged container)." >&2; exit 1; }
grep -q '^VERSION_CODENAME=trixie' /etc/os-release || echo "Warning: this is meant to run on Debian 13." >&2

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq live-build >/dev/null

rm -rf "$WORK"
mkdir -p "$WORK" "$OUT"
cd "$WORK"

# utc=no reads the laptop's clock as local time, which is how Windows keeps it.
lb config \
  --distribution trixie \
  --archive-areas "main contrib non-free-firmware" \
  --architectures amd64 \
  --binary-images iso-hybrid \
  --bootloaders "grub-efi,syslinux" \
  --uefi-secure-boot enable \
  --debian-installer none \
  --firmware-chroot true \
  --apt-recommends false \
  --chroot-squashfs-compression-type zstd \
  --memtest none \
  --iso-application "Sala Comun" \
  --iso-volume "SALA COMUN" \
  --iso-publisher "Comun; https://github.com/rderoock/comun" \
  --bootappend-live "boot=live components quiet splash live-config.username=comun live-config.hostname=sala live-config.locales=$LOCALE live-config.keyboard-layouts=$KEYBOARD live-config.timezone=$TIMEZONE live-config.utc=no" \
  >/dev/null

cp -a "$HERE/config/." config/
set -- $KEYBOARDS
sed -i "s/^sources=.*/sources=[('xkb', '$1'), ('xkb', '$2')]/" config/includes.chroot/etc/dconf/db/local.d/00-comun

# Start the first menu entry after 5 seconds, so nobody has to press Enter.
tpl=/usr/share/live/build/bootloaders
for name in grub-pc grub-efi; do
  [ -d "$tpl/$name" ] || continue
  cp -a "$tpl/$name" config/bootloaders/ 2>/dev/null || { mkdir -p config/bootloaders; cp -a "$tpl/$name" config/bootloaders/; }
  sed -i 's/^\([[:space:]]*set timeout=\).*/\15/' config/bootloaders/"$name"/*.cfg
  main=config/bootloaders/"$name"/grub.cfg
  [ -f "$main" ] || main=config/bootloaders/"$name"/config.cfg
  printf '\nset timeout=5\n' >> "$main"
  echo "Boot menu: $name ($(cd config/bootloaders/"$name" && ls *.cfg | tr '\n' ' '))"
done
if [ "$TEST" = 1 ]; then
  cp -a "$HERE/test/." config/
fi

# Sala itself, without its git history, virtualenv or any data.
mkdir -p config/includes.chroot/opt/comun
tar -C "$REPO" --exclude=.git --exclude=.venv --exclude=data --exclude=live/out --exclude=live/cache --exclude=__pycache__ -cf - . |
  tar -C config/includes.chroot/opt/comun -xf -
printf 'MODELS=%s\nTEXT_MODEL=%s\n' "$MODELS" "$TEXT_MODEL" > config/includes.chroot/etc/comun-build

# The speech and text models go on the stick as plain files, outside the compressed system, so
# they are read from the stick instead of filling the laptop's memory. Pinned by SHA-256.
if [ "$MODELS" = 1 ]; then
  apt-get install -y -qq curl ca-certificates >/dev/null
  mkdir -p config/includes.binary/comun-models "$HERE/cache"
  for want in whisper-small "$TEXT_MODEL"; do
    read -r _ file url sum < <(grep -E "^${want}[[:space:]]" "$REPO/scripts/models.txt")
    [ -n "${file:-}" ] || { echo "No model called $want in scripts/models.txt" >&2; exit 1; }
    [ -f "$HERE/cache/$file" ] || curl --proto '=https' -fL --retry 3 -o "$HERE/cache/$file" "$url"
    echo "$sum  $HERE/cache/$file" | sha256sum -c - >/dev/null ||
      { rm -f "$HERE/cache/$file"; echo "$file does not match its pinned fingerprint." >&2; exit 1; }
    cp "$HERE/cache/$file" config/includes.binary/comun-models/
  done
fi

lb build 2>&1 | tee "$OUT/build.log" | grep -E '^(P:|E:|== )' || true
iso="$(ls -1 "$WORK"/*.iso 2>/dev/null | head -1)"
[ -n "$iso" ] || { echo "No image was built; see live/out/build.log." >&2; exit 1; }
mv "$iso" "$OUT/sala-comun.iso"
(cd "$OUT" && sha256sum sala-comun.iso > SHA256SUMS)
echo "Done: $OUT/sala-comun.iso ($(du -h "$OUT/sala-comun.iso" | cut -f1))"
cat "$OUT/SHA256SUMS"
