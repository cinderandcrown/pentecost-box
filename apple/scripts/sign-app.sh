#!/usr/bin/env bash
# Developer ID signing for the disk image path (not the App Store path, which Xcode signs).
# Signs inside-out: libraries in Contents/Frameworks, helper programs in Contents/Helpers
# (with Helpers.entitlements: sandbox + inherit), then the app with its entitlements. No --deep.
# Usage: scripts/sign-app.sh
# Environment: SIGN_IDENTITY (required), KEYCHAIN_PATH (optional)
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

require_cmd codesign
require_env SIGN_IDENTITY
[[ -d "$APP_BUNDLE" ]] || die "stage the app first"
HELPER_ENTITLEMENTS="$APPLE_DIR/PentecostBoxNative/Helpers.entitlements"

sign_args=(--force --options runtime --timestamp --sign "$SIGN_IDENTITY")
if [[ -n "${KEYCHAIN_PATH:-}" ]]; then
  sign_args+=(--keychain "$KEYCHAIN_PATH")
fi

# Libraries and bundles first, deepest first.
while IFS= read -r path; do
  [[ -n "$path" ]] || continue
  log "Signing $(basename "$path")"
  codesign "${sign_args[@]}" "$path"
done < <(find "$APP_BUNDLE" \( -name '*.dylib' -o -name '*.bundle' -o -name '*.framework' \) ! -path "$APP_BUNDLE/Contents/MacOS/*" | awk '{ print length, $0 }' | sort -nr | cut -d' ' -f2-)

# Helper programs: they inherit the app's sandbox.
if [[ -d "$APP_BUNDLE/Contents/Helpers" ]]; then
  for exe in "$APP_BUNDLE/Contents/Helpers/"*; do
    log "Signing helper $(basename "$exe")"
    codesign "${sign_args[@]}" --entitlements "$HELPER_ENTITLEMENTS" "$exe"
  done
fi

log "Signing the app"
codesign "${sign_args[@]}" --entitlements "$ENTITLEMENTS" "$APP_BUNDLE"
codesign --verify --strict --verbose=2 "$APP_BUNDLE"
log "Signed: $APP_BUNDLE"
