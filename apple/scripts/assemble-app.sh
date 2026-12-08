#!/usr/bin/env bash
# Copy the unsigned app into the stage folder and add the license files.
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

require_cmd ditto
[[ -d "$BUILT_APP" ]] || die "build the app first (scripts/build-swift.sh)"

rm -rf "$STAGE_DIR"
mkdir -p "$STAGE_DIR"
ditto "$BUILT_APP" "$APP_BUNDLE"

log "Adding license files"
for f in LICENSE NOTICE THIRD_PARTY_LICENSES.md TRADEMARKS.md; do
  ditto "$REPO_ROOT/$f" "$APP_BUNDLE/Contents/Resources/$f"
done
log "Staged: $APP_BUNDLE"
