#!/bin/sh
# Check a release folder against SHA256SUMS.sig and the key in allowed_signers.
#   scripts/verify-release.sh dist/ [allowed_signers]
set -eu
dir="${1:?a folder with the release files}"
signers="${2:-$(dirname "$0")/../allowed_signers}"
signers="$(cd "$(dirname "$signers")" && pwd)/$(basename "$signers")"
[ -f "$signers" ] || { echo "No allowed_signers file at $signers" >&2; exit 1; }
cd "$dir"
ssh-keygen -Y verify -f "$signers" -I comun -n comun-release -s SHA256SUMS.sig < SHA256SUMS
if command -v sha256sum >/dev/null; then sha256sum -c --quiet SHA256SUMS; else shasum -a 256 -c --quiet SHA256SUMS; fi
echo "Signature and files are good."
