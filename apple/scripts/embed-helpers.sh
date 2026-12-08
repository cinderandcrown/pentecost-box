#!/usr/bin/env bash
# Xcode "Embed helper programs" build phase. Runs after resources are copied and before Xcode signs the app.
# Copies apple/build/helpers (made by build-helpers.sh) into the app:
#   Contents/Helpers/*      whisper-server, llama-server, sherpa-onnx-offline-tts
#   Contents/Frameworks/*   libonnxruntime.dylib
#   Contents/Resources/ThirdPartyLicenses/*
# and signs them inside-out with the identity Xcode is using. The programs get Helpers.entitlements
# (App Sandbox + inherit), so they run inside the app's sandbox. Without an identity they are signed ad hoc.
# If the helpers were not built, the build continues with a warning unless PBOX_REQUIRE_HELPERS=1.
set -euo pipefail

SRC="${PBOX_HELPERS_DIR:-$SRCROOT/../build/helpers}"
APP="$TARGET_BUILD_DIR/$WRAPPER_NAME"
ENTITLEMENTS="$SRCROOT/Helpers.entitlements"

if [[ ! -d "$SRC/Helpers" ]]; then
  if [[ "${PBOX_REQUIRE_HELPERS:-0}" == "1" ]]; then
    echo "error: helper programs are missing at $SRC. Run apple/scripts/build-helpers.sh first."
    exit 1
  fi
  echo "warning: helper programs not found at $SRC. This app build has no Whisper, llama, or Kokoro programs inside."
  exit 0
fi

mkdir -p "$APP/Contents/Helpers" "$APP/Contents/Frameworks" "$APP/Contents/Resources/ThirdPartyLicenses"
ditto "$SRC/Helpers" "$APP/Contents/Helpers"
ditto "$SRC/Frameworks" "$APP/Contents/Frameworks"
ditto "$SRC/licenses" "$APP/Contents/Resources/ThirdPartyLicenses"

identity="${EXPANDED_CODE_SIGN_IDENTITY:-}"
if [[ "${CODE_SIGNING_ALLOWED:-YES}" != "YES" || -z "$identity" ]]; then
  identity="-"
fi
args=(--force --sign "$identity" --options runtime)
if [[ "$identity" != "-" && "${PBOX_SIGN_TIMESTAMP:-0}" == "1" ]]; then
  args+=(--timestamp)
else
  args+=(--timestamp=none)
fi
if [[ -n "${OTHER_CODE_SIGN_FLAGS:-}" ]]; then
  # shellcheck disable=SC2206
  args+=(${OTHER_CODE_SIGN_FLAGS})
fi

for lib in "$APP/Contents/Frameworks/"*.dylib; do
  [[ -e "$lib" ]] || continue
  codesign "${args[@]}" "$lib"
done
for exe in "$APP/Contents/Helpers/"*; do
  codesign "${args[@]}" --entitlements "$ENTITLEMENTS" "$exe"
done
echo "Embedded and signed helper programs (identity: $([[ "$identity" == "-" ]] && echo ad-hoc || echo from Xcode))"
