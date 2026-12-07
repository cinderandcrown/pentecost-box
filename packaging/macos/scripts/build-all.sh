#!/usr/bin/env bash
# Runs every step in order. This is what the CI workflow calls; run it by hand on the Mac mini too.
#
#   scripts/build-all.sh                    everything, including notarization
#   scripts/build-all.sh --skip-notarize    sign and make the .dmg but do not send anything to Apple
#
# Environment: SIGN_IDENTITY (required). For notarization: ASC_KEY_PATH, ASC_KEY_ID, ASC_ISSUER_ID.
# Optional: KEYCHAIN_PATH.
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

NOTARIZE=1
case "${1:-}" in
  --skip-notarize) NOTARIZE=0 ;;
  "") ;;
  *) die "usage: build-all.sh [--skip-notarize]" ;;
esac

require_apple_silicon_mac
require_env SIGN_IDENTITY
if [[ "$NOTARIZE" -eq 1 ]]; then require_env ASC_KEY_PATH ASC_KEY_ID ASC_ISSUER_ID; fi

S="$SCRIPTS_DIR"
"$S/fetch-python.sh"
"$S/build-swift.sh"
"$S/assemble-app.sh"
"$S/sign-app.sh"
"$S/smoke-test.sh" "$APP_BUNDLE"

if [[ "$NOTARIZE" -eq 1 ]]; then
  # Notarize and staple the APP first so the copy inside the .dmg also opens with no internet.
  "$S/notarize.sh" "$APP_BUNDLE"
  "$S/staple-verify.sh" "$APP_BUNDLE"
fi

"$S/make-dmg.sh" "$APP_BUNDLE"

if [[ "$NOTARIZE" -eq 1 ]]; then
  "$S/notarize.sh" "$DMG_PATH"
  "$S/staple-verify.sh" "$DMG_PATH"
fi

log "Done: $DMG_PATH"
