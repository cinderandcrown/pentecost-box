#!/usr/bin/env bash
# Run the bundled Python the way the app will, and check the server answers /healthz.
# Run it on the assembled app AND again after signing: a signed, hardened-runtime build can fail to load a
# library that worked unsigned, and this is where that shows up.
#
# Needs an Apple Silicon Mac (it runs the arm64 interpreter). Uses a throw-away data folder and port 18080.
# Does not use the microphone (the test profile uses a silent stand-in).
#
# Usage: scripts/smoke-test.sh [path/to/PentecostBox.app]
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

APP="${1:-$APP_BUNDLE}"
require_apple_silicon_mac
require_cmd curl mktemp
PY="$APP/Contents/Resources/python/bin/python${PY_MAJOR_MINOR}"
[[ -x "$PY" ]] || die "no interpreter at $PY"

DATA="$(mktemp -d)"
PORT=18080
SERVER_PID=""
# shellcheck disable=SC2329  # called by the EXIT trap
cleanup() {
  if [[ -n "$SERVER_PID" ]]; then kill "$SERVER_PID" 2>/dev/null || true; fi
  rm -rf "$DATA"
}
trap cleanup EXIT

export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export PBOX_DATA_DIR="$DATA" PBOX_PORT="$PORT" PBOX_PROFILE=cpu-smoke

log "1/3 importing the libraries"
"$PY" -c "import fastapi, uvicorn, httpx, numpy, segno, cryptography, sounddevice, onnxruntime, pentecost_box; print('imports OK')"

log "2/3 the server's own self test (stand-in models)"
"$PY" -m pentecost_box selftest

log "3/3 starting the server on port $PORT"
"$PY" -m pentecost_box serve --https-port 0 > "$DATA/server.log" 2>&1 &
SERVER_PID=$!
for _ in $(seq 1 60); do
  if curl --silent --fail "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1; then
    log "server answered /healthz: OK"
    exit 0
  fi
  if ! kill -0 "$SERVER_PID" 2>/dev/null; then break; fi
  sleep 1
done
warn "the server did not become healthy. Its output:"
cat "$DATA/server.log" >&2 || true
exit 1
