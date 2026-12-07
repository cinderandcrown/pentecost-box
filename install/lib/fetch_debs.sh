#!/usr/bin/env bash
# On a freshly flashed reference rig WITH internet: download the Ubuntu packages the box needs
# (and their dependencies that are not already installed) so the target installs them offline.
#   sudo bash fetch_debs.sh OUT_DIR      -> OUT_DIR/debs/*.deb   (pass OUT_DIR to --binaries)
set -euo pipefail
OUT="${1:?out dir}/debs"; mkdir -p "$OUT"
apt-get update -qq
apt-get install -y --download-only -o Dir::Cache::archives="$OUT" python3-venv python3-pip ffmpeg libportaudio2 libsndfile1
rm -f "$OUT/lock"; rm -rf "$OUT/partial"
echo "$(ls "$OUT"/*.deb | wc -l) packages in $OUT"
