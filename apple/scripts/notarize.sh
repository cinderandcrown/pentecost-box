#!/usr/bin/env bash
# Send a .app or .dmg to Apple's notary service and wait.
# Environment: ASC_KEY_PATH, ASC_KEY_ID, ASC_ISSUER_ID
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
SUBMIT="$TARGET"
if [[ -d "$TARGET" && "$TARGET" == *.app ]]; then
  SUBMIT="$WORK/${TARGET_BASE%.app}.zip"
  rm -f "$SUBMIT"
  ditto -c -k --keepParent "$TARGET" "$SUBMIT"
fi

auth=(--key "$ASC_KEY_PATH" --key-id "$ASC_KEY_ID" --issuer "$ASC_ISSUER_ID")
RESULT="$WORK/${TARGET_BASE}.submit.json"
log "Submitting $(basename "$SUBMIT") to Apple"
if ! xcrun notarytool submit "$SUBMIT" "${auth[@]}" --wait --timeout 60m --output-format json > "$RESULT"; then
  warn "notarytool submit returned an error"
fi
SUB_ID="$(plutil -extract id raw -o - "$RESULT" 2>/dev/null || true)"
STATUS="$(plutil -extract status raw -o - "$RESULT" 2>/dev/null || echo unknown)"
log "Submission id: ${SUB_ID:-unknown}   status: $STATUS"
if [[ "$STATUS" != "Accepted" ]]; then
  if [[ -n "$SUB_ID" ]]; then
    xcrun notarytool log "$SUB_ID" "${auth[@]}" || true
  fi
  die "notarization failed for $TARGET_BASE"
fi
log "Accepted: $TARGET_BASE"
