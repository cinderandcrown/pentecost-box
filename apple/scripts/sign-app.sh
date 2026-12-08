#!/usr/bin/env bash
# Sign the native app. There is no embedded Python, so this is one signature.
# Usage: scripts/sign-app.sh
# Environment: SIGN_IDENTITY (required), KEYCHAIN_PATH (optional)
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

require_cmd codesign
require_env SIGN_IDENTITY
[[ -d "$APP_BUNDLE" ]] || die "stage the app first"

sign_args=(--force --options runtime --timestamp --sign "$SIGN_IDENTITY")
if [[ -n "${KEYCHAIN_PATH:-}" ]]; then
  sign_args+=(--keychain "$KEYCHAIN_PATH")
fi

# Sign any nested code first, deepest first, then the app.
while IFS= read -r path; do
  [[ -n "$path" ]] || continue
  log "Signing $(basename "$path")"
  codesign "${sign_args[@]}" "$path"
done < <(find "$APP_BUNDLE" \( -name '*.dylib' -o -name '*.bundle' -o -name '*.framework' \) ! -path "$APP_BUNDLE/Contents/MacOS/*" | awk '{ print length, $0 }' | sort -nr | cut -d' ' -f2-)

log "Signing the app"
codesign "${sign_args[@]}" --entitlements "$ENTITLEMENTS" "$APP_BUNDLE"
codesign --verify --strict --verbose=2 "$APP_BUNDLE"
log "Signed: $APP_BUNDLE"
