#!/usr/bin/env bash
# Pentecost Box installer for Linux rigs: Jetson Orin Nano Super (JetPack 6), ASUS GX10 / DGX Spark
# (DGX OS), or an Ubuntu PC with an RTX card. Runs fully offline from the USB drive.
#
#   sudo bash install.sh                 # finds the bundle on the drive, picks the profile, installs
#   sudo bash install.sh --profile high-gx10-128gb --from /media/usb
#   options: --hotspot "Name" "password"  --apply-power  --port 80  --no-service  --online
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DRIVE="$(cd "$HERE/.." && pwd)"
APP_DIR=/opt/pentecost-box
DATA_DIR=/var/lib/pentecost-box
PROFILE="" FROM="" PORT=80 HOTSPOT_SSID="" HOTSPOT_PASS="" APPLY_POWER=0 SERVICE=1 ONLINE=0

say()  { printf '\n\033[1;33m==>\033[0m %s\n' "$*"; }
ok()   { printf '    \033[1;32mok\033[0m %s\n' "$*"; }
die()  { printf '\n\033[1;31mSTOPPED:\033[0m %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --profile) PROFILE="$2"; shift 2;;
    --from) FROM="$2"; shift 2;;
    --port) PORT="$2"; shift 2;;
    --hotspot) HOTSPOT_SSID="$2"; HOTSPOT_PASS="$3"; shift 3;;
    --apply-power) APPLY_POWER=1; shift;;
    --no-service) SERVICE=0; shift;;
    --online) ONLINE=1; shift;;
    *) die "unknown option $1";;
  esac
done
[ "$(id -u)" -eq 0 ] || die "run with sudo: sudo bash $0"

# ---------------------------------------------------------------- 1. which rig is this?
say "Checking this computer"
ARCH="$(uname -m)"
MODEL="$(tr -d '\0' </proc/device-tree/model 2>/dev/null || true)"
GPU="$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1 || true)"
if [ -z "$PROFILE" ]; then
  if echo "$MODEL" | grep -qi "orin"; then PROFILE=field-jetson-orin-nano
  elif echo "$GPU" | grep -qi "GB10" || { [ "$ARCH" = aarch64 ] && [ -n "$GPU" ]; }; then PROFILE=high-gx10-128gb
  elif [ -n "$GPU" ]; then PROFILE=value-rtx5060ti-16gb
  else die "no NVIDIA GPU found. Pentecost Box needs a Jetson, a GX10/DGX Spark or an NVIDIA RTX card."; fi
fi
ok "${MODEL:-$GPU} ($ARCH) -> profile $PROFILE"
case "$PROFILE" in
  field-*) REQ=jetson.txt; CUDA_ARCH=87;;
  high-*)  REQ=gx10.txt;   CUDA_ARCH=121;;
  *)       REQ=base.txt;   CUDA_ARCH=120;;
esac
FREE_GB=$(df -BG --output=avail /opt 2>/dev/null | tail -1 | tr -dc 0-9)
[ "${FREE_GB:-0}" -ge 30 ] || die "only ${FREE_GB} GB free on this disk; the install needs about 30-70 GB."

# ---------------------------------------------------------------- 2. find the bundle
say "Looking for the offline bundle"
if [ -z "$FROM" ]; then
  for c in "$DRIVE" "$HERE" /media/*/* /mnt/*; do
    if [ -f "$c/bundle.lock.json" ] || [ -f "$c/data.bin" ]; then FROM="$c"; break; fi
  done
fi
[ -n "$FROM" ] || die "no bundle found. Plug in the Pentecost Box drive, or pass --from /path/to/drive."
ok "bundle at $FROM"

# ---------------------------------------------------------------- 3. system packages (offline debs first)
say "Installing system packages"
DEBS="$FROM/payload/bin/debs"; [ -d "$DEBS" ] || DEBS="$FROM/payload/debs"
if ls "$DEBS"/*.deb >/dev/null 2>&1; then
  dpkg -i "$DEBS"/*.deb >/dev/null || die "a system package failed to install; see dpkg output above"
  ok "from the drive"
elif [ "$ONLINE" -eq 1 ]; then
  apt-get update -qq && apt-get install -y -qq python3-venv python3-pip ffmpeg libportaudio2 libsndfile1 >/dev/null
  ok "from the internet"
else
  for p in python3-venv ffmpeg libportaudio2; do
    dpkg -s "$p" >/dev/null 2>&1 || echo "    warning: $p is not installed and the drive has no .deb for it"
  done
fi

# ---------------------------------------------------------------- 4. Python environment
say "Setting up the program"
mkdir -p "$APP_DIR" "$DATA_DIR"
python3 -m venv "$APP_DIR/venv" || die "python3-venv is missing"
PIP="$APP_DIR/venv/bin/pip"
WHEELS="$FROM/payload/wheels"; [ -d "$WHEELS" ] || WHEELS="$FROM/tools/wheels"
if [ -d "$WHEELS" ]; then
  "$PIP" install -q --no-index --find-links "$WHEELS" cryptography httpx || true
fi
# sealed bundle? unseal it now (asks for the passphrase)
if [ ! -f "$FROM/bundle.lock.json" ] && [ -f "$FROM/data.bin" ]; then
  say "The bundle is sealed. Enter its passphrase."
  STAGE="$APP_DIR/.staging"; rm -rf "$STAGE"; mkdir -p "$STAGE"
  "$APP_DIR/venv/bin/python" "$HERE/lib/unseal.py" "$FROM/data.bin" "$STAGE" \
    || die "could not unseal the bundle (wrong passphrase?)"
  FROM="$STAGE"
fi
SRC="$FROM/payload/app"; [ -d "$SRC" ] || SRC="$HERE/.."
cp -r "$SRC/." "$APP_DIR/app/" 2>/dev/null || { mkdir -p "$APP_DIR/app"; cp -r "$SRC/." "$APP_DIR/app/"; }
if [ -d "$FROM/payload/wheels" ]; then
  "$PIP" install -q --no-index --find-links "$FROM/payload/wheels" -r "$APP_DIR/app/requirements/$REQ" \
    || die "Python packages failed to install from the drive"
elif [ "$ONLINE" -eq 1 ]; then
  "$PIP" install -q -r "$APP_DIR/app/requirements/$REQ"
else
  die "the drive has no Python packages (payload/wheels). Rebuild the bundle, or run with --online."
fi
"$PIP" install -q --no-deps --no-build-isolation "$APP_DIR/app" 2>/dev/null || "$PIP" install -q --no-deps "$APP_DIR/app"
ok "program installed in $APP_DIR"
PBOX="$APP_DIR/venv/bin/pbox"

# ---------------------------------------------------------------- 5. site settings
cat > "$DATA_DIR/site.toml" <<TOML
[box]
profile = "$PROFILE"
install_dir = "$APP_DIR"
http_port = $PORT
TOML
ok "settings in $DATA_DIR/site.toml"

# ---------------------------------------------------------------- 6. models, Bibles, binaries
say "Checking and copying models and Bibles (this takes a while)"
if [ -f "$FROM/bundle.lock.json" ]; then
  PBOX_DATA_DIR="$DATA_DIR" "$PBOX" bundle install "$FROM" || die "the bundle failed its checks; copy the drive again"
fi
if [ ! -x "$APP_DIR/bin/llama-server" ]; then
  if [ "$ONLINE" -eq 1 ]; then
    say "Building llama.cpp and whisper.cpp for CUDA (sm_$CUDA_ARCH)"
    bash "$HERE/lib/build_binaries.sh" "$APP_DIR/bin" "$CUDA_ARCH"
  else
    die "the drive has no prebuilt programs for this rig (payload/bin). Rebuild the bundle on a reference rig."
  fi
fi
ok "models and programs in place"

# ---------------------------------------------------------------- 7. rig tuning
if echo "$PROFILE" | grep -q field && [ "$APPLY_POWER" -eq 1 ] && command -v nvpmodel >/dev/null; then
  ID=$(grep -oP 'POWER_MODEL ID=\K\d+(?= NAME=MAXN_SUPER)' /etc/nvpmodel.conf 2>/dev/null | head -1 || true)
  if [ -n "$ID" ]; then nvpmodel -m "$ID" && ok "Jetson power mode MAXN_SUPER (id $ID)"; else echo "    MAXN_SUPER not listed; left the power mode as it is"; fi
fi
if [ -n "$HOTSPOT_SSID" ]; then
  PBOX_DATA_DIR="$DATA_DIR" "$APP_DIR/venv/bin/python" -c "import sys; from pentecost_box.net.hotspot import start_hotspot; print('\n'.join(start_hotspot(sys.argv[1], sys.argv[2])))" "$HOTSPOT_SSID" "$HOTSPOT_PASS"
fi

# ---------------------------------------------------------------- 8. service and launcher
id pentecost >/dev/null 2>&1 || useradd --system --home "$DATA_DIR" --shell /usr/sbin/nologin pentecost
usermod -aG audio,video pentecost 2>/dev/null || true
chown -R pentecost:pentecost "$DATA_DIR"
if [ "$SERVICE" -eq 1 ]; then
  install -m 644 "$HERE/systemd/pentecost-box.service" /etc/systemd/system/pentecost-box.service
  systemctl daemon-reload && systemctl enable --now pentecost-box.service
  ok "service started (it starts by itself at every boot)"
fi
install -m 644 "$HERE/lib/pentecost-box.desktop" /usr/share/applications/pentecost-box.desktop 2>/dev/null || true

# ---------------------------------------------------------------- 9. self test
say "Self test"
PBOX_DATA_DIR="$DATA_DIR" "$PBOX" selftest || die "the self test failed; nothing is wrong with your drive, see the messages above"
URL="http://127.0.0.1$( [ "$PORT" = 80 ] || echo ":$PORT" )/console"
say "Pentecost Box is ready."
echo "    Open the console: $URL   (the Pentecost Box icon in your apps opens it too)"
echo "    Forge will walk you through the rest."
command -v xdg-open >/dev/null && [ -n "${SUDO_USER:-}" ] && sudo -u "$SUDO_USER" xdg-open "$URL" >/dev/null 2>&1 || true
