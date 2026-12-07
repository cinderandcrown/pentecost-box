#!/usr/bin/env bash
# Lays out a Pentecost Box install drive from a built bundle.
#   bash make-usb.sh BUNDLE_DIR /media/usb [--seal] [--discreet]
#   --seal      store the bundle as one encrypted file (data.bin); asks for a passphrase
#   --discreet  plain file names and no product name on the drive (field use)
# The drive then holds: the installers (Windows double-click and Linux), the bundle, and a small
# tools/wheels folder (cryptography) so a sealed bundle can be opened with no internet.
set -euo pipefail
BUNDLE="${1:?bundle dir}"; DRIVE="${2:?drive mount point}"; shift 2
SEAL=0; DISCREET=0
for a in "$@"; do case "$a" in --seal) SEAL=1;; --discreet) DISCREET=1;; esac; done
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$DRIVE/install" "$DRIVE/tools/wheels"
cp -r "$HERE/." "$DRIVE/install/"
python3 -m pip download -q cryptography cffi pycparser -d "$DRIVE/tools/wheels" || echo "warning: tools/wheels not filled"
if [ "$SEAL" -eq 1 ]; then
  PYTHONPATH="$HERE/.." python3 -m pentecost_box bundle seal "$BUNDLE" --out "$DRIVE/data.bin"
else
  cp "$BUNDLE/bundle.lock.json" "$DRIVE/" && cp -r "$BUNDLE/payload" "$DRIVE/"
fi
if [ "$DISCREET" -eq 1 ]; then
  cp "$HERE/windows/Install-PentecostBox.cmd" "$DRIVE/Setup.cmd"
  cp "$HERE/lib/Install.desktop" "$DRIVE/Setup.desktop"
else
  cp "$HERE/windows/Install-PentecostBox.cmd" "$DRIVE/Install Pentecost Box (Windows).cmd"
  cp "$HERE/lib/Install.desktop" "$DRIVE/Install Pentecost Box (Linux).desktop"
fi
sync
echo "Drive ready: $DRIVE"
