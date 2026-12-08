#!/usr/bin/env bash
# Run the built app's own self-test: it starts the native server and checks /healthz.
# No Python. The microphone is not opened.
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
APP="${1:-$APP_BUNDLE}"
BIN="$APP/Contents/MacOS/$APP_NAME"
[[ -x "$BIN" ]] || die "missing executable: $BIN"
log "Self-test (no microphone)"
PBOX_SELF_TEST=1 "$BIN"
log "Self-test passed"
