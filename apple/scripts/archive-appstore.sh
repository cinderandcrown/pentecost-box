#!/usr/bin/env bash
# Archive the native app with xcodebuild, then export or upload it.
#
#   apple/scripts/archive-appstore.sh unsigned
#       Ad-hoc signed archive with the real entitlements (sandbox on). No Apple account needed.
#       Output: apple/build/PentecostBoxNative.xcarchive and apple/build/export/PentecostBoxNative-unsigned.zip
#       This is the build for the Mac mini test (apple/MAC_MINI_TEST.md) and the CI archive check.
#
#   apple/scripts/archive-appstore.sh appstore [--upload]
#       Apple Distribution signed archive, exported as a Mac App Store .pkg, and with --upload sent to
#       App Store Connect (TestFlight). Needs, already in the keychain and on disk:
#         an "Apple Distribution" identity and a "Mac Installer Distribution" (3rd Party Mac Developer Installer) identity,
#         the Mac App Store provisioning profile installed,
#       and these environment variables (values are never printed):
#         APPLE_TEAM_ID, MAS_PROFILE_NAME, APP_CERT_SHA1, INSTALLER_CERT_SHA1
#         KEYCHAIN_PATH (optional), BUILD_NUMBER (optional, default 1)
#         for --upload: ASC_KEY_ID, ASC_ISSUER_ID, ASC_KEY_PATH (path to the .p8)
#       apple/scripts/testflight-ci.sh sets all of this up from CI secrets.
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

MODE="${1:-}"
UPLOAD=0
[[ "${2:-}" == "--upload" ]] && UPLOAD=1
case "$MODE" in
  unsigned|appstore) ;;
  *) die "usage: archive-appstore.sh unsigned | appstore [--upload]" ;;
esac

require_apple_silicon_mac
require_cmd xcodegen xcodebuild ditto plutil

PROJECT_DIR="$APPLE_DIR/PentecostBoxNative"
ARCHIVE="$BUILD_DIR/$APP_NAME.xcarchive"
EXPORT_DIR="$BUILD_DIR/export"
SIGNING_XCCONFIG="$PROJECT_DIR/Signing.generated.xcconfig"
BUILD_NUMBER="${BUILD_NUMBER:-1}"
[[ "$BUILD_NUMBER" =~ ^[0-9]+(\.[0-9]+){0,2}$ ]] || die "BUILD_NUMBER must be digits, like 12 or 1.0.12"

cleanup() { rm -f "$SIGNING_XCCONFIG" "${EXPORT_OPTIONS:-}"; }
trap cleanup EXIT

if [[ "$MODE" == "unsigned" ]]; then
  cat > "$SIGNING_XCCONFIG" <<'EOF'
CODE_SIGN_IDENTITY = -
CODE_SIGN_STYLE = Manual
DEVELOPMENT_TEAM =
PROVISIONING_PROFILE_SPECIFIER =
EOF
else
  require_env APPLE_TEAM_ID MAS_PROFILE_NAME APP_CERT_SHA1 INSTALLER_CERT_SHA1
  [[ "$APPLE_TEAM_ID" != "YOUR_TEAM_ID" ]] || die "APPLE_TEAM_ID is still the placeholder"
  {
    echo "CODE_SIGN_IDENTITY = $APP_CERT_SHA1"
    echo "CODE_SIGN_STYLE = Manual"
    echo "DEVELOPMENT_TEAM = $APPLE_TEAM_ID"
    echo "PROVISIONING_PROFILE_SPECIFIER = $MAS_PROFILE_NAME"
    if [[ -n "${KEYCHAIN_PATH:-}" ]]; then echo "OTHER_CODE_SIGN_FLAGS = --keychain $KEYCHAIN_PATH"; fi
  } > "$SIGNING_XCCONFIG"
fi

log "Generating the Xcode project"
(cd "$PROJECT_DIR" && xcodegen generate --quiet)

log "Archiving $APP_NAME $APP_VERSION ($BUILD_NUMBER), mode: $MODE"
rm -rf "$ARCHIVE" "$EXPORT_DIR"
mkdir -p "$EXPORT_DIR"
xcodebuild archive \
  -project "$PROJECT_DIR/$APP_NAME.xcodeproj" \
  -scheme "$APP_NAME" \
  -configuration Release \
  -destination 'generic/platform=macOS' \
  -archivePath "$ARCHIVE" \
  -derivedDataPath "$BUILD_DIR/xcode-archive" \
  MARKETING_VERSION="$APP_VERSION" \
  CURRENT_PROJECT_VERSION="$BUILD_NUMBER"

ARCHIVED_APP="$ARCHIVE/Products/Applications/$APP_NAME.app"
[[ -d "$ARCHIVED_APP" ]] || die "archive finished but $ARCHIVED_APP is missing"
"$SCRIPTS_DIR/check-app.sh" "$ARCHIVED_APP"

if [[ "$MODE" == "unsigned" ]]; then
  ditto -c -k --keepParent "$ARCHIVED_APP" "$EXPORT_DIR/$APP_NAME-unsigned.zip"
  log "Unsigned (ad-hoc) app: $EXPORT_DIR/$APP_NAME-unsigned.zip"
  exit 0
fi

export_with() { # destination
  EXPORT_OPTIONS="$(mktemp "${TMPDIR:-/tmp}/pbox-export.XXXXXX").plist"
  sed -e "s/YOUR_TEAM_ID/$APPLE_TEAM_ID/" \
      -e "s/YOUR_PROFILE_NAME/$MAS_PROFILE_NAME/" \
      -e "s/YOUR_APP_CERT_SHA1/$APP_CERT_SHA1/" \
      -e "s/YOUR_INSTALLER_CERT_SHA1/$INSTALLER_CERT_SHA1/" \
      -e "s/EXPORT_DESTINATION/$1/" \
      "$PROJECT_DIR/ExportOptions-AppStore.plist" > "$EXPORT_OPTIONS"
  plutil -lint "$EXPORT_OPTIONS" >/dev/null
  local auth=()
  if [[ "$1" == "upload" ]]; then
    require_env ASC_KEY_ID ASC_ISSUER_ID ASC_KEY_PATH
    auth=(-authenticationKeyPath "$ASC_KEY_PATH" -authenticationKeyID "$ASC_KEY_ID" -authenticationKeyIssuerID "$ASC_ISSUER_ID")
  fi
  xcodebuild -exportArchive -archivePath "$ARCHIVE" -exportPath "$EXPORT_DIR" \
    -exportOptionsPlist "$EXPORT_OPTIONS" ${auth[@]+"${auth[@]}"}
  rm -f "$EXPORT_OPTIONS"
}

log "Exporting the Mac App Store package"
export_with export
PKG="$(find "$EXPORT_DIR" -maxdepth 1 -name '*.pkg' | head -n 1)"
[[ -n "$PKG" ]] || die "export finished but no .pkg was written"
pkgutil --check-signature "$PKG" | head -n 3 >&2 || die "the .pkg is not signed"
log "Package: $PKG"

if [[ "$UPLOAD" -eq 1 ]]; then
  log "Uploading to App Store Connect (TestFlight)"
  export_with upload
  log "Upload sent. Apple processes the build before it shows in TestFlight (often 10-30 minutes)."
fi
