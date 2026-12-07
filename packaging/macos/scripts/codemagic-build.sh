#!/usr/bin/env bash
# Codemagic wrapper around the regular packaging scripts.
#
# Sets up the signing keychain the way Codemagic documents (keychain initialize +
# keychain add-certificates), writes the App Store Connect API key to a mode-600 temp file,
# runs build-all.sh, and always deletes the temp files.
#
# Used only on Codemagic's Macs. Not needed for a local Mac mini build (install the
# certificate in your login keychain and set SIGN_IDENTITY / ASC_KEY_PATH yourself).
#
# Environment (names only; values are never printed):
#   DEVELOPER_ID_P12, DEVELOPER_ID_P12_PASSWORD, APPLE_TEAM_ID
#   ASC_KEY_P8, ASC_KEY_ID, ASC_ISSUER_ID   (required unless --skip-notarize)
#
# Usage: packaging/macos/scripts/codemagic-build.sh [--skip-notarize]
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

KEYS_DIR="$(mktemp -d "${TMPDIR:-/tmp}/pbox-signing.XXXXXX")"
chmod 700 "$KEYS_DIR"

# shellcheck disable=SC2329  # called by the EXIT trap
cleanup() {
  rm -rf "$KEYS_DIR"
}
trap cleanup EXIT

# 1. Temporary keychain, then import the Developer ID Application certificate.
#    https://docs.codemagic.io/knowledge-codemagic/codemagic-cli-tools/
#    https://docs.codemagic.io/yaml-code-signing/signing-macos/  (manual signing)
log "Initializing the code-signing keychain"
keychain initialize

CERT_FILE="$KEYS_DIR/developer-id.p12"
# printf, not echo: never print the value. The file is deleted below, and again on EXIT.
printf '%s' "$DEVELOPER_ID_P12" | base64 --decode > "$CERT_FILE"
chmod 600 "$CERT_FILE"

# @env: tells the Codemagic CLI to read the password from the environment, so it is not
# passed as a command-line argument.
# https://github.com/codemagic-ci-cd/cli-tools/blob/master/docs/keychain/add-certificates.md
keychain add-certificates --certificate "$CERT_FILE" --certificate-password @env:DEVELOPER_ID_P12_PASSWORD
rm -f "$CERT_FILE"

# If we can see the default keychain path, point our signing script at it explicitly.
# codesign also finds the default keychain on its own, so this is optional.
if default_kc="$(keychain get-default 2>/dev/null)" && [[ -n "$default_kc" && -f "$default_kc" ]]; then
  export KEYCHAIN_PATH="$default_kc"
fi

# Pick the Developer ID Application identity for our team. The SHA-1 hash is not a secret.
if [[ -n "${KEYCHAIN_PATH:-}" ]]; then
  IDENTITY="$(security find-identity -v -p codesigning "$KEYCHAIN_PATH" \
    | grep "Developer ID Application" | grep "($APPLE_TEAM_ID)" | head -n 1 | awk '{print $2}')"
else
  IDENTITY="$(security find-identity -v -p codesigning \
    | grep "Developer ID Application" | grep "($APPLE_TEAM_ID)" | head -n 1 | awk '{print $2}')"
fi
if [[ -z "$IDENTITY" ]]; then
  die "no 'Developer ID Application' identity for team $APPLE_TEAM_ID in the imported certificate"
fi
export SIGN_IDENTITY="$IDENTITY"
log "Signing identity found for team $APPLE_TEAM_ID"

# 2. App Store Connect API key for notarytool, as a private temp file.
#    Codemagic's own notarization example uses an Apple ID and an app-specific password
#    (https://docs.codemagic.io/yaml-code-signing/signing-macos/). Apple's notarytool also
#    accepts --key / --key-id / --issuer, which is what scripts/notarize.sh already uses.
if [[ "$SKIP_NOTARIZE" -eq 0 ]]; then
  KEY_FILE="$KEYS_DIR/AuthKey.p8"
  printf '%s\n' "$ASC_KEY_P8" > "$KEY_FILE"
  chmod 600 "$KEY_FILE"
  export ASC_KEY_PATH="$KEY_FILE"
fi

# 3. The regular pipeline (fetch Python, build Swift, assemble, sign, smoke-test,
#    notarize + staple the app, make the .dmg, notarize + staple the .dmg, spctl).
if [[ "$SKIP_NOTARIZE" -eq 1 ]]; then
  "$SCRIPTS_DIR/build-all.sh" --skip-notarize
else
  "$SCRIPTS_DIR/build-all.sh"
fi
