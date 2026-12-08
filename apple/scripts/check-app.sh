#!/usr/bin/env bash
# Checks a built PentecostBoxNative.app for what the Mac App Store and the sandbox need.
# Usage: apple/scripts/check-app.sh path/to/PentecostBoxNative.app
# Set PBOX_REQUIRE_HELPERS=1 to also require the three helper programs.
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

APP="${1:?usage: check-app.sh path/to/App.app}"
[[ -d "$APP" ]] || die "no app at $APP"
require_cmd plutil codesign
PLIST="$APP/Contents/Info.plist"
fail=0
bad() { printf 'CHECK FAILED: %s\n' "$*" >&2; fail=1; }
ok() { printf 'ok: %s\n' "$*" >&2; }

value() { plutil -extract "$1" raw -o - "$PLIST" 2>/dev/null || true; }

[[ "$(value CFBundleIdentifier)" == "$BUNDLE_ID" ]] && ok "bundle id $BUNDLE_ID" || bad "bundle id is $(value CFBundleIdentifier)"
for key in CFBundleShortVersionString CFBundleVersion LSApplicationCategoryType LSMinimumSystemVersion \
           NSMicrophoneUsageDescription NSLocalNetworkUsageDescription NSSpeechRecognitionUsageDescription \
           CFBundleIconName NSHumanReadableCopyright; do
  [[ -n "$(value "$key")" ]] && ok "Info.plist $key" || bad "Info.plist is missing $key"
done
[[ "$(value ITSAppUsesNonExemptEncryption)" == "false" ]] && ok "export compliance key" || bad "ITSAppUsesNonExemptEncryption is not set to NO"
[[ "$(value CFBundleShortVersionString)" =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?$ ]] || bad "marketing version must look like 1.2.3"

for f in PrivacyInfo.xcprivacy Assets.car LICENSE NOTICE THIRD_PARTY_LICENSES.md WebAssets/listener/index.html; do
  [[ -e "$APP/Contents/Resources/$f" ]] && ok "resource $f" || bad "missing resource $f"
done
plutil -lint "$APP/Contents/Resources/PrivacyInfo.xcprivacy" >/dev/null || bad "PrivacyInfo.xcprivacy is not a valid plist"

ents="$(codesign -d --entitlements - --xml "$APP" 2>/dev/null || true)"
for key in com.apple.security.app-sandbox com.apple.security.network.server com.apple.security.network.client com.apple.security.device.audio-input; do
  grep -q "$key" <<<"$ents" && ok "entitlement $key" || bad "app is missing entitlement $key"
done
for key in com.apple.security.cs.disable-library-validation com.apple.security.cs.allow-jit com.apple.security.cs.allow-unsigned-executable-memory; do
  grep -q "$key" <<<"$ents" && bad "app has $key, which this app does not need"
done
codesign -d --verbose=2 "$APP" 2>&1 | grep -q "runtime" && ok "hardened runtime" || bad "hardened runtime flag is not set"

helpers=(whisper-server llama-server sherpa-onnx-offline-tts)
if [[ -d "$APP/Contents/Helpers" ]]; then
  for h in "${helpers[@]}"; do
    exe="$APP/Contents/Helpers/$h"
    if [[ ! -x "$exe" ]]; then bad "helper $h is missing"; continue; fi
    hents="$(codesign -d --entitlements - --xml "$exe" 2>/dev/null || true)"
    grep -q com.apple.security.app-sandbox <<<"$hents" && grep -q com.apple.security.inherit <<<"$hents" \
      && ok "helper $h is sandboxed and inherits" || bad "helper $h lacks sandbox + inherit entitlements"
  done
elif [[ "${PBOX_REQUIRE_HELPERS:-0}" == "1" ]]; then
  bad "Contents/Helpers is missing"
fi

if find "$APP" \( -iname '*espeak*' -o -iname '*piper*' \) | grep -q .; then bad "GPL espeak-ng or Piper files found in the app"; else ok "no espeak-ng or Piper files"; fi
if find "$APP" -iname '*.gguf' -o -iname 'ggml-*.bin' -o -iname '*.onnx' | grep -q .; then bad "model weights found inside the app (they must download at runtime)"; else ok "no model weights bundled"; fi

codesign --verify --strict --verbose=2 "$APP" >/dev/null 2>&1 && ok "signature verifies" || bad "codesign --verify failed"

[[ "$fail" -eq 0 ]] || die "app checks failed"
log "App checks passed: $APP"
