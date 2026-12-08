#!/usr/bin/env bash
# Put the signed app in a disk image and sign the image.
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
require_cmd hdiutil ditto codesign
require_env SIGN_IDENTITY
[[ -d "$APP_BUNDLE" ]] || die "app not found: $APP_BUNDLE"

DMG_STAGE="$BUILD_DIR/dmg-root"
rm -rf "$DMG_STAGE" "$DMG_PATH"
mkdir -p "$DMG_STAGE" "$DIST_DIR"
ditto "$APP_BUNDLE" "$DMG_STAGE/${APP_NAME}.app"
ln -s /Applications "$DMG_STAGE/Applications"
log "Creating $(basename "$DMG_PATH")"
hdiutil create -volname "$DMG_VOLUME_NAME" -srcfolder "$DMG_STAGE" -fs HFS+ -format UDZO -ov "$DMG_PATH" >/dev/null
sign_args=(--force --timestamp --sign "$SIGN_IDENTITY")
if [[ -n "${KEYCHAIN_PATH:-}" ]]; then sign_args+=(--keychain "$KEYCHAIN_PATH"); fi
codesign "${sign_args[@]}" "$DMG_PATH"
codesign --verify --verbose=2 "$DMG_PATH"
rm -rf "$DMG_STAGE"
log "Disk image: $DMG_PATH"
