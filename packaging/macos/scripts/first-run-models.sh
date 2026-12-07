#!/usr/bin/env bash
# UNTESTED on a Mac (written on Linux). First-run model downloader for the "mac-apple-silicon" profile.
# Downloads the speech and translation models and the Bibles into Application Support, checks every file (SHA-256),
# installs the helper programs, and writes site.toml so the server uses the real profile.
# Needs internet once. After this, the box never needs the internet.
#
# Usage:   first-run-models.sh [--langs LIST]     (LIST: comma-separated language codes; without it the server picks its default set)
# The app can run this with its bundled Python:   PBOX_PYTHON=/path/to/python3.12 first-run-models.sh
set -euo pipefail

DATA="${PBOX_DATA_DIR:-$HOME/Library/Application Support/PentecostBox}"
PY="${PBOX_PYTHON:-python3}"
LANGS=""
[ "${1:-}" = "--langs" ] && LANGS="${2:?missing list}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$DATA/download-bundle"
export PBOX_DATA_DIR="$DATA"
mkdir -p "$DATA"

echo "==> 1/5 Helper programs (llama.cpp, whisper.cpp)"
"$HERE/fetch-runtimes.sh" "$DATA/runtimes"

echo "==> 2/5 Downloading models and Bibles (several GB)"
BUILD_ARGS=(--out "$WORK" --binaries "$DATA/runtimes")
[ -n "$LANGS" ] && BUILD_ARGS+=(--langs "$LANGS")
"$PY" -m pentecost_box --profile mac-apple-silicon bundle build "${BUILD_ARGS[@]}"
# bundle build copies this server's own code into the bundle too; it is not used on the Mac.

echo "==> 3/5 Checking every file"
"$PY" -m pentecost_box --profile mac-apple-silicon bundle verify "$WORK"

echo "==> 4/5 Installing"
"$PY" -m pentecost_box --profile mac-apple-silicon bundle install "$WORK"

echo "==> 5/5 Switching the box to the real profile"
if [ ! -e "$DATA/site.toml" ]; then
  printf '[box]\nprofile = "mac-apple-silicon"\n' > "$DATA/site.toml"
else
  echo "site.toml already exists; set  [box] profile = \"mac-apple-silicon\"  in it yourself."
fi
rm -rf "$WORK" "$DATA/runtimes"
echo "Done. Restart the server from the menu-bar app."
