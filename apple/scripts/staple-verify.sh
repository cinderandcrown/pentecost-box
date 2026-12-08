#!/usr/bin/env bash
# Staple a notarization ticket and check it.
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
TARGET="${1:-}"
[[ -n "$TARGET" && -e "$TARGET" ]] || die "usage: staple-verify.sh <app-or-dmg>"
require_cmd xcrun
xcrun stapler staple "$TARGET"
xcrun stapler validate "$TARGET"
log "Stapled: $TARGET"
