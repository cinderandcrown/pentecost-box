#!/usr/bin/env bash
# Generate the Xcode project and build the native menu-bar app, unsigned.
# Needs Xcode and XcodeGen on a Mac. The deployment target is macOS 26 with no maximum.
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

require_apple_silicon_mac
require_cmd xcodegen xcodebuild

log "Generating the Xcode project"
(cd "$APPLE_DIR/PentecostBoxNative" && xcodegen generate --quiet)

log "Building ${APP_NAME}.app (Release, arm64, unsigned)"
rm -rf "$XCODE_DERIVED"
xcodebuild \
  -project "$APPLE_DIR/PentecostBoxNative/PentecostBoxNative.xcodeproj" \
  -scheme PentecostBoxNative \
  -configuration Release \
  -destination 'generic/platform=macOS' \
  -derivedDataPath "$XCODE_DERIVED" \
  ARCHS=arm64 ONLY_ACTIVE_ARCH=NO \
  MACOSX_DEPLOYMENT_TARGET=26.0 \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY="" \
  build

[[ -d "$BUILT_APP" ]] || die "build finished but $BUILT_APP is missing"
log "Built: $BUILT_APP"
