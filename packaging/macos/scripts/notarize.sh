#!/usr/bin/env bash
# Step 5 and 7. Send a .app or .dmg to Apple's notary service and wait for the verdict.
#
# Usage: scripts/notarize.sh <path/to/PentecostBox.app | path/to/file.dmg>
#
# Environment (names only; values are never printed):
#   ASC_KEY_PATH    path to the App Store Connect API key file (AuthKey_XXXX.p8), mode 600
#   ASC_KEY_ID      the key's ID
#   ASC_ISSUER_ID   the issuer ID (a UUID, shown on the App Store Connect "Keys" page)
# The key needs Developer or Admin access.
#
# If Apple says anything but "Accepted", this prints notarytool's log (the list of files and the reason) and exits 1.
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

TARGET="${1:-}"
[[ -n "$TARGET" && -e "$TARGET" ]] || die "usage: notarize.sh <app-or-dmg>"
require_cmd xcrun plutil ditto
require_env ASC_KEY_PATH ASC_KEY_ID ASC_ISSUER_ID
[[ -f "$ASC_KEY_PATH" ]] || die "ASC_KEY_PATH does not point to a file"

WORK="$BUILD_DIR/notary"
mkdir -p "$WORK"
TARGET_BASE="$(basename "$TARGET")"

# notarytool takes .zip, .pkg or .dmg. An .app has to be zipped first (ditto keeps the signatures intact).
SUBMIT="$TARGET"
if [[ -d "$TARGET" && "$TARGET" == *.app ]]; then
  SUBMIT="$WORK/${TARGET_BASE%.app}.zip"
  rm -f "$SUBMIT"
  ditto -c -k --keepParent "$TARGET" "$SUBMIT"
fi

auth=(--key "$ASC_KEY_PATH" --key-id "$ASC_KEY_ID" --issuer "$ASC_ISSUER_ID")
RESULT="$WORK/${TARGET_BASE}.submit.json"

log "Submitting $(basename "$SUBMIT") to Apple (this usually takes 2 to 15 minutes)"
# notarytool can exit 0 even when the verdict is Invalid, so the JSON status is checked, not just the exit code.
if ! xcrun notarytool submit "$SUBMIT" "${auth[@]}" --wait --timeout 60m --output-format json > "$RESULT"; then
  warn "notarytool submit returned an error"
fi

SUB_ID="$(plutil -extract id raw -o - "$RESULT" 2>/dev/null || true)"
STATUS="$(plutil -extract status raw -o - "$RESULT" 2>/dev/null || echo unknown)"
log "Submission id: ${SUB_ID:-unknown}   status: $STATUS"

if [[ "$STATUS" != "Accepted" ]]; then
  warn "Not accepted. Fetching Apple's log for the reason:"
  if [[ -n "$SUB_ID" ]]; then
    xcrun notarytool log "$SUB_ID" "${auth[@]}" || true
  else
    warn "no submission id was returned; see $RESULT"
  fi
  die "notarization failed for $TARGET_BASE"
fi
log "Accepted: $TARGET_BASE"
