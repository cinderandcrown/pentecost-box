#!/usr/bin/env bash
# Step 4. Sign the app INSIDE-OUT with the Developer ID Application certificate.
#
# Every Mach-O file (.so, .dylib, executables) is signed one at a time, deepest first, with the hardened
# runtime and a secure timestamp. The app bundle itself is signed last. We never use --deep: it signs in an
# order Apple does not guarantee and hides which file broke notarization.
#
# Environment:
#   SIGN_IDENTITY    required. Certificate name ("Developer ID Application: ... (TEAMID)") or its SHA-1 hash.
#   KEYCHAIN_PATH    optional. A specific keychain to search (the CI job uses a temporary one).
#   PBOX_DRY_RUN=1   print what would be signed and sign nothing (works on any computer; used to test the order).
#
# Usage: scripts/sign-app.sh [path/to/PentecostBox.app]
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

APP="${1:-$APP_BUNDLE}"
DRY_RUN="${PBOX_DRY_RUN:-0}"
[[ -d "$APP" ]] || die "app not found: $APP"
require_cmd file find awk sort cut
if [[ "$DRY_RUN" != "1" ]]; then
  require_cmd codesign
  require_env SIGN_IDENTITY
fi
SIGN_IDENTITY="${SIGN_IDENTITY:-<identity>}"

PYTHON_EXE="$APP/Contents/Resources/python/bin/python${PY_MAJOR_MINOR}"

sign_one() {
  # sign_one <path> [entitlements-file]
  local target="$1" ent="${2:-}"
  local args=(--force --options runtime --timestamp --sign "$SIGN_IDENTITY")
  if [[ -n "${KEYCHAIN_PATH:-}" ]]; then args+=(--keychain "$KEYCHAIN_PATH"); fi
  if [[ -n "$ent" ]]; then args+=(--entitlements "$ent"); fi
  if [[ "$DRY_RUN" == "1" ]]; then
    printf 'DRY-RUN codesign %s %s%s\n' "${args[*]:0:4}" "${target#"$APP"/}" "${ent:+   [entitlements: $(basename "$ent")]}"
    return 0
  fi
  codesign "${args[@]}" "$target"
}

# 1. Find every Mach-O file inside the app, except the main executable (the final signing step handles it).
log "Looking for code to sign inside $(basename "$APP")"
MACHO_LIST="$(mktemp)"
trap 'rm -f "$MACHO_LIST"' EXIT
while IFS= read -r f; do
  if file -b "$f" | grep -q 'Mach-O'; then
    printf '%s\n' "$f"
  fi
done < <(find "$APP/Contents" -type f \( -name '*.so' -o -name '*.dylib' -o -name '*.bundle' -o -perm -u+x \) \
           ! -path "$APP/Contents/MacOS/*" -print) \
  | awk -F/ '{ print NF "\t" $0 }' | sort -rn | cut -f2- > "$MACHO_LIST"

COUNT="$(wc -l < "$MACHO_LIST" | tr -d ' ')"
log "Signing $COUNT embedded Mach-O files, deepest first"
[[ "$COUNT" -gt 0 ]] || warn "no embedded code found; is the Python runtime inside the app?"

while IFS= read -r f; do
  if [[ "$f" == "$PYTHON_EXE" ]]; then
    sign_one "$f" "$ENT_PYTHON"          # the interpreter: microphone + library/JIT entitlements
  else
    sign_one "$f"                        # libraries and helpers: no entitlements
  fi
done < "$MACHO_LIST"

# 2. The app bundle last. This signs Contents/MacOS/PentecostBox and seals everything inside.
log "Signing the app bundle"
sign_one "$APP" "$ENT_APP"

if [[ "$DRY_RUN" == "1" ]]; then
  log "Dry run finished. Nothing was signed."
  exit 0
fi

# 3. Verify.
log "Verifying the signature"
codesign --verify --strict --verbose=2 "$APP"
log "Entitlements on the interpreter (should show audio-input):"
codesign -d --entitlements - "$PYTHON_EXE" 2>&1 | grep -E 'audio-input|library-validation|unsigned-executable' || true
log "Signed: $APP"
