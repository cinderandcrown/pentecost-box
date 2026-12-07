#!/usr/bin/env bash
# DRAFT, not tested on real hardware. One-line installer for Linux field boxes.
# Read it before running it. It needs root and, once, the internet.
set -euo pipefail
REPO="${PBOX_REPO:-cinderandcrown/pentecost-box}"
REF="${PBOX_REF:-main}"                # TODO: use a release tag with a pinned SHA-256 for real installs
APP=/opt/pentecost-box; DATA=/var/lib/pentecost-box
say() { printf '\n==> %s\n' "$*"; }
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo."; exit 1; }
[ "$(uname -s)" = "Linux" ] || { echo "This installer is for Linux."; exit 1; }

say "Installing prerequisites"
apt-get update -y && apt-get install -y python3 python3-venv python3-pip git curl

say "Getting the app"
id pentecost >/dev/null 2>&1 || useradd --system --create-home --home-dir "$DATA" --groups audio,video pentecost
rm -rf "$APP/src" && mkdir -p "$APP" "$DATA"
git clone --depth 1 --branch "$REF" "https://github.com/$REPO.git" "$APP/src"   # TODO: verify a signed tag

say "Python environment"
python3 -m venv "$APP/venv"
"$APP/venv/bin/pip" install --upgrade pip
"$APP/venv/bin/pip" install "$APP/src"   # TODO: per-profile requirements (requirements/jetson.txt, gx10.txt); piper-tts licensing, see docs/INSTALLER_PLAN.md

say "Service"
install -m 0644 "$APP/src/install/systemd/pentecost-box.service" /etc/systemd/system/pentecost-box.service
chown -R pentecost:pentecost "$DATA"

say "Models and Bibles (downloads once, then verifies SHA-256)"
sudo -u pentecost "$APP/venv/bin/pbox" bundle build --out "$DATA/bundle"      # TODO: pick the profile with 'pbox doctor'
sudo -u pentecost "$APP/venv/bin/pbox" bundle verify "$DATA/bundle"
sudo -u pentecost "$APP/venv/bin/pbox" bundle install "$DATA/bundle"

say "Self test"
sudo -u pentecost "$APP/venv/bin/pbox" selftest

systemctl daemon-reload
systemctl enable --now pentecost-box
say "Done. Open http://<this-box>/console from a computer on the same network."
