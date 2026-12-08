#!/usr/bin/env bash
# Codemagic wrapper for the native app. Imports the Developer ID certificate,
# writes the App Store Connect API key to a mode-600 temp file, then runs build-all.sh.
# Values are never printed.
# Usage: apple/scripts/codemagic-build.sh [--skip-notarize]
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

SKIP_NOTARIZE=0
case "${1:-}" in
  --skip-notarize) SKIP_NOTARIZE=1 ;;
  "") ;;
  *) die "usage: codemagic-build.sh [--skip-notarize]" ;;
esac

require_apple_silicon_mac
require_cmd keychain security awk grep base64
require_env DEVELOPER_ID_P12 DEVELOPER_ID_P12_PASSWORD APPLE_TEAM_ID
if [[ "$SKIP_NOTARIZE" -eq 0 ]]; then
  require_env ASC_KEY_P8 ASC_KEY_ID ASC_ISSUER_ID
fi

KEYS_DIR="$(mktemp -d "${TMPDIR:-/tmp}/pbox-native-signing.XXXXXX")"
chmod 700 "$KEYS_DIR"
cleanup() { rm -rf "$KEYS_DIR"; }
trap cleanup EXIT

log "Initializing the code-signing keychain"
keychain initialize
CERT_FILE="$KEYS_DIR/developer-id.p12"
printf '%s' "$DEVELOPER_ID_P12" | base64 --decode > "$CERT_FILE"
chmod 600 "$CERT_FILE"
keychain add-certificates --certificate "$CERT_FILE" --certificate-password @env:DEVELOPER_ID_P12_PASSWORD
rm -f "$CERT_FILE"

if default_kc="$(keychain get-default 2>/dev/null)" && [[ -n "$default_kc" && -f "$default_kc" ]]; then
  export KEYCHAIN_PATH="$default_kc"
fi
if [[ -n "${KEYCHAIN_PATH:-}" ]]; then
  IDENTITY="$(security find-identity -v -p codesigning "$KEYCHAIN_PATH" \
    | grep "Developer ID Application" | grep "($APPLE_TEAM_ID)" | head -n 1 | awk '{print $2}')"
else
  IDENTITY="$(security find-identity -v -p codesigning \
    | grep "Developer ID Application" | grep "($APPLE_TEAM_ID)" | head -n 1 | awk '{print $2}')"
fi
[[ -n "$IDENTITY" ]] || die "no Developer ID Application identity for team $APPLE_TEAM_ID"
export SIGN_IDENTITY="$IDENTITY"
log "Signing identity found for team $APPLE_TEAM_ID"

if [[ "$SKIP_NOTARIZE" -eq 0 ]]; then
  KEY_FILE="$KEYS_DIR/AuthKey.p8"
  printf '%s\n' "$ASC_KEY_P8" > "$KEY_FILE"
  chmod 600 "$KEY_FILE"
  export ASC_KEY_PATH="$KEY_FILE"
fi

if [[ "$SKIP_NOTARIZE" -eq 1 ]]; then
  "$SCRIPTS_DIR/build-all.sh" --skip-notarize
else
  "$SCRIPTS_DIR/build-all.sh"
fi
