#!/usr/bin/env bash
# Step 6. Put the (signed, stapled) app in a disk image and sign the disk image.
# Usage: scripts/make-dmg.sh [path/to/PentecostBox.app]
#
# Environment: SIGN_IDENTITY (required), KEYCHAIN_PATH (optional).
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

APP="${1:-$APP_BUNDLE}"
[[ -d "$APP" ]] || die "app not found: $APP"
require_cmd hdiutil ditto codesign
require_env SIGN_IDENTITY

DMG_STAGE="$BUILD_DIR/dmg-root"
rm -rf "$DMG_STAGE" "$DMG_PATH"
mkdir -p "$DMG_STAGE" "$DIST_DIR"
ditto "$APP" "$DMG_STAGE/${APP_NAME}.app"
ln -s /Applications "$DMG_STAGE/Applications"

log "Creating $(basename "$DMG_PATH")"
hdiutil create -volname "$DMG_VOLUME_NAME" -srcfolder "$DMG_STAGE" -fs HFS+ -format UDZO -ov "$DMG_PATH" >/dev/null

log "Signing the disk image"
sign_args=(--force --timestamp --sign "$SIGN_IDENTITY")
if [[ -n "${KEYCHAIN_PATH:-}" ]]; then sign_args+=(--keychain "$KEYCHAIN_PATH"); fi
codesign "${sign_args[@]}" "$DMG_PATH"
codesign --verify --verbose=2 "$DMG_PATH"
rm -rf "$DMG_STAGE"
log "Disk image: $DMG_PATH"
