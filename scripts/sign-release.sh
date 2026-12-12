#!/bin/sh
# Sign a release folder with an SSH key: writes SHA256SUMS for every file in it and SHA256SUMS.sig.
#   scripts/sign-release.sh ~/.ssh/id_ed25519 dist/
# The first time, add the line it prints to allowed_signers at the top of the repository and commit it.
# Anyone can then check a download with scripts/verify-release.sh (see SECURITY.md).
set -eu
key="${1:?an SSH private key}"
dir="${2:?a folder with the release files}"
cd "$dir"
rm -f SHA256SUMS SHA256SUMS.sig
find . -type f ! -name SHA256SUMS ! -name SHA256SUMS.sig | sed 's|^\./||' | LC_ALL=C sort | while read -r f; do
  if command -v sha256sum >/dev/null; then sha256sum "$f"; else shasum -a 256 "$f"; fi
done > SHA256SUMS
ssh-keygen -Y sign -n comun-release -f "$key" SHA256SUMS
echo "Signed $(wc -l < SHA256SUMS | tr -d ' ') files."
echo "allowed_signers line:  comun namespaces=\"comun-release\" $(cut -d' ' -f1,2 "$key.pub")"
