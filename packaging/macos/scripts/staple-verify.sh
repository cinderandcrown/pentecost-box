#!/usr/bin/env bash
# Step 5b and 8. Attach Apple's notarization ticket to the file (so it passes Gatekeeper with NO internet),
# then check what Gatekeeper says.
# Usage: scripts/staple-verify.sh <path/to/PentecostBox.app | path/to/file.dmg>
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

TARGET="${1:-}"
[[ -n "$TARGET" && -e "$TARGET" ]] || die "usage: staple-verify.sh <app-or-dmg>"
require_cmd xcrun spctl

log "Stapling the ticket to $(basename "$TARGET")"
xcrun stapler staple "$TARGET"
xcrun stapler validate "$TARGET"

log "Gatekeeper assessment (spctl)"
if [[ -d "$TARGET" ]]; then
  # Expect: "accepted" and "source=Notarized Developer ID"
  spctl -a -vv --type execute "$TARGET"
else
  spctl -a -vv --type open --context context:primary-signature "$TARGET"
fi
log "OK: $(basename "$TARGET")"
