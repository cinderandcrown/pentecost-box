#!/usr/bin/env bash
# Build, sign, and optionally notarize the native app.
# Usage: scripts/build-all.sh [--skip-notarize]
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

SKIP=0
case "${1:-}" in
  --skip-notarize) SKIP=1 ;;
  "") ;;
  *) die "usage: build-all.sh [--skip-notarize]" ;;
esac

if [[ ! -d "$BUILD_DIR/helpers/Helpers" ]]; then
  "$SCRIPTS_DIR/build-helpers.sh"
fi
"$SCRIPTS_DIR/build-swift.sh"
"$SCRIPTS_DIR/assemble-app.sh"
"$SCRIPTS_DIR/sign-app.sh"
"$SCRIPTS_DIR/smoke-test.sh" "$APP_BUNDLE"
if [[ "$SKIP" -eq 1 ]]; then
  log "Skipping notarization"
  "$SCRIPTS_DIR/make-dmg.sh"
  exit 0
fi
"$SCRIPTS_DIR/notarize.sh" "$APP_BUNDLE"
"$SCRIPTS_DIR/staple-verify.sh" "$APP_BUNDLE"
"$SCRIPTS_DIR/make-dmg.sh"
"$SCRIPTS_DIR/notarize.sh" "$DMG_PATH"
"$SCRIPTS_DIR/staple-verify.sh" "$DMG_PATH"
log "Done: $DMG_PATH"
