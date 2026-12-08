#!/usr/bin/env bash
# CI entry point for the Mac App Store / TestFlight build. Values are never printed.
#   1. preflight: all secrets present
#   2. temporary keychain with the Apple Distribution and Mac Installer Distribution identities
#   3. the Mac App Store provisioning profile, checked against the bundle id and team
#   4. archive-appstore.sh appstore [--upload]
# Usage: apple/scripts/testflight-ci.sh [--upload]
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

UPLOAD_FLAG="${1:-}"
"$SCRIPTS_DIR/testflight-preflight.sh" $UPLOAD_FLAG

require_apple_silicon_mac
require_cmd security base64 plutil openssl

WORK="$(mktemp -d "${TMPDIR:-/tmp}/pbox-mas.XXXXXX")"
chmod 700 "$WORK"
KEYCHAIN="$WORK/pbox-signing.keychain-db"
KEYCHAIN_PASSWORD="$(openssl rand -hex 24)"
ORIGINAL_KEYCHAINS="$(security list-keychains -d user | tr -d '"' | xargs)"
PROFILE_DEST=""
cleanup() {
  # shellcheck disable=SC2086
  security list-keychains -d user -s $ORIGINAL_KEYCHAINS >/dev/null 2>&1 || true
  security delete-keychain "$KEYCHAIN" >/dev/null 2>&1 || true
  [[ -n "$PROFILE_DEST" ]] && rm -f "$PROFILE_DEST"
  rm -rf "$WORK"
}
trap cleanup EXIT

log "Creating a temporary keychain"
security create-keychain -p "$KEYCHAIN_PASSWORD" "$KEYCHAIN"
security set-keychain-settings -lut 3600 "$KEYCHAIN"
security unlock-keychain -p "$KEYCHAIN_PASSWORD" "$KEYCHAIN"
# shellcheck disable=SC2086
security list-keychains -d user -s "$KEYCHAIN" $ORIGINAL_KEYCHAINS

import_p12() { # base64-var password-var label
  local file="$WORK/$3.p12"
  printf '%s' "${!1}" | base64 --decode > "$file"
  security import "$file" -k "$KEYCHAIN" -P "${!2}" -T /usr/bin/codesign -T /usr/bin/productbuild -T /usr/bin/xcodebuild >/dev/null \
    || die "could not import the $3 certificate. Check the .p12 and its password."
  rm -f "$file"
}
import_p12 MAS_APP_CERT_P12 MAS_APP_CERT_PASSWORD apple-distribution
import_p12 MAS_INSTALLER_CERT_P12 MAS_INSTALLER_CERT_PASSWORD mac-installer
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$KEYCHAIN_PASSWORD" "$KEYCHAIN" >/dev/null

identity_sha() { # pattern policy
  security find-identity -v -p "$2" "$KEYCHAIN" | grep -E "$1" | grep "($APPLE_TEAM_ID)" | head -n 1 | awk '{print $2}'
}
APP_CERT_SHA1="$(identity_sha '"(Apple Distribution|3rd Party Mac Developer Application)' codesigning)"
INSTALLER_CERT_SHA1="$(identity_sha '"(3rd Party Mac Developer Installer|Mac Installer Distribution)' basic)"
[[ -n "$APP_CERT_SHA1" ]] || die "no Apple Distribution identity for the team in MAS_APP_CERT_P12"
[[ -n "$INSTALLER_CERT_SHA1" ]] || die "no Mac Installer Distribution identity for the team in MAS_INSTALLER_CERT_P12"
export APP_CERT_SHA1 INSTALLER_CERT_SHA1
export KEYCHAIN_PATH="$KEYCHAIN"
log "Signing identities found (not shown)"

log "Installing the provisioning profile"
PROFILE="$WORK/profile.provisionprofile"
printf '%s' "$MAS_PROVISIONING_PROFILE" | base64 --decode > "$PROFILE"
security cms -D -i "$PROFILE" > "$WORK/profile.plist" 2>/dev/null || die "MAS_PROVISIONING_PROFILE is not a provisioning profile"
pb() { /usr/libexec/PlistBuddy -c "Print :$1" "$WORK/profile.plist" 2>/dev/null || true; }
P_UUID="$(pb UUID)"
P_NAME="$(pb Name)"
P_TEAM="$(pb TeamIdentifier:0)"
P_APPID="$(pb Entitlements:com.apple.application-identifier)"
P_PLATFORM="$(pb Platform:0)"
[[ -n "$P_UUID" && -n "$P_NAME" ]] || die "the provisioning profile has no UUID or name"
[[ "$P_TEAM" == "$APPLE_TEAM_ID" ]] || die "the profile belongs to a different team than APPLE_TEAM_ID"
[[ "$P_APPID" == "$APPLE_TEAM_ID.$BUNDLE_ID" ]] || die "the profile is not for $BUNDLE_ID"
[[ "$P_PLATFORM" == "OSX" ]] || die "the profile is not a macOS profile"
if [[ -n "$(pb ProvisionedDevices)" ]]; then
  die "the profile lists devices, so it is a development profile. Use a Mac App Store distribution profile."
fi
for dir in "$HOME/Library/MobileDevice/Provisioning Profiles" "$HOME/Library/Developer/Xcode/UserData/Provisioning Profiles"; do
  mkdir -p "$dir"
  cp "$PROFILE" "$dir/$P_UUID.provisionprofile"
done
PROFILE_DEST="$HOME/Library/MobileDevice/Provisioning Profiles/$P_UUID.provisionprofile"
export MAS_PROFILE_NAME="$P_NAME"
log "Profile installed for $BUNDLE_ID"

if [[ "$UPLOAD_FLAG" == "--upload" ]]; then
  ASC_KEY_PATH="$WORK/AuthKey_$ASC_KEY_ID.p8"
  printf '%s\n' "$ASC_KEY_P8" > "$ASC_KEY_PATH"
  chmod 600 "$ASC_KEY_PATH"
  export ASC_KEY_PATH
  "$SCRIPTS_DIR/archive-appstore.sh" appstore --upload
else
  "$SCRIPTS_DIR/archive-appstore.sh" appstore
fi
