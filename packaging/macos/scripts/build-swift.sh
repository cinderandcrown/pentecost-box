#!/usr/bin/env bash
# Step 2. Generate the Xcode project from project.yml and build the menu-bar app (unsigned).
# Needs: Xcode (xcodebuild) and XcodeGen (brew install xcodegen), on a Mac.
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

require_apple_silicon_mac
require_cmd xcodegen xcodebuild

log "Generating the Xcode project"
(cd "$MAC_DIR/PentecostBox" && xcodegen generate --quiet)

log "Building ${APP_NAME}.app (Release, arm64, unsigned)"
rm -rf "$XCODE_DERIVED"
xcodebuild \
  -project "$MAC_DIR/PentecostBox/PentecostBox.xcodeproj" \
  -scheme PentecostBox \
  -configuration Release \
  -destination 'generic/platform=macOS' \
  -derivedDataPath "$XCODE_DERIVED" \
  ARCHS=arm64 ONLY_ACTIVE_ARCH=NO \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY="" \
  build

[[ -d "$BUILT_APP" ]] || die "build finished but $BUILT_APP is missing"
log "Built: $BUILT_APP"
