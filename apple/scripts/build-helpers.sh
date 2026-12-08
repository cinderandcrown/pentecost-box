#!/usr/bin/env bash
# Build the three helper programs that ship inside the app, in Contents/Helpers:
#   whisper-server           whisper.cpp tag v1.9.6, MIT, built here from source, static, Metal embedded
#   llama-server             llama.cpp tag b13046, MIT, built here from source, static, Metal embedded
#   sherpa-onnx-offline-tts  sherpa-onnx v2.0.3 macOS arm64 release, Apache-2.0, checked by SHA-256,
#                            plus libonnxruntime.dylib (MIT) in Contents/Frameworks
# Nothing here is GPL. espeak-ng is not part of sherpa-onnx 2.x and is not shipped.
# Output (default apple/build/helpers):
#   Helpers/<programs>   Frameworks/<dylibs>   licenses/<LICENSE files>   versions.txt
# The Xcode build phase apple/scripts/embed-helpers.sh copies and signs them.
# Usage: apple/scripts/build-helpers.sh [OUTPUT_DIR]
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

require_apple_silicon_mac
require_cmd curl shasum tar cmake git otool install_name_tool codesign lipo

OUT="${1:-${PBOX_HELPERS_DIR:-$BUILD_DIR/helpers}}"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/pbox-helpers.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
rm -rf "$OUT"
mkdir -p "$OUT/Helpers" "$OUT/Frameworks" "$OUT/licenses"
JOBS="$(sysctl -n hw.ncpu 2>/dev/null || echo 4)"

clone_pinned() { # url tag expected-object dest
  git clone --quiet --depth 1 --branch "$2" "$1" "$4"
  local got
  got="$(git -C "$4" rev-parse "refs/tags/$2")"
  [[ "$got" == "$3" ]] || die "$1 tag $2 is $got, expected $3. Stop."
}

cmake_static() { # src build target
  cmake -S "$1" -B "$2" -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
    -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_OSX_DEPLOYMENT_TARGET=14.0 \
    -DGGML_METAL=ON -DGGML_METAL_EMBED_LIBRARY=ON -DGGML_NATIVE=OFF \
    -DLLAMA_CURL=OFF -DLLAMA_OPENSSL=OFF -DCMAKE_DISABLE_FIND_PACKAGE_OpenSSL=ON -DCMAKE_DISABLE_FIND_PACKAGE_CURL=ON \
    -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_SERVER=ON \
    -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_EXAMPLES=ON -DWHISPER_SDL2=OFF >/dev/null
  cmake --build "$2" -j "$JOBS" --target "$3" >/dev/null
}

log "whisper.cpp $WHISPER_TAG (static, Metal)"
clone_pinned https://github.com/ggml-org/whisper.cpp "$WHISPER_TAG" "$WHISPER_TAG_OBJECT" "$WORK/whisper.cpp"
cmake_static "$WORK/whisper.cpp" "$WORK/wbuild" whisper-server
cp "$WORK/wbuild/bin/whisper-server" "$OUT/Helpers/whisper-server"
cp "$WORK/whisper.cpp/LICENSE" "$OUT/licenses/LICENSE-whisper.cpp"

log "llama.cpp $LLAMA_TAG (static, Metal)"
clone_pinned https://github.com/ggml-org/llama.cpp "$LLAMA_TAG" "$LLAMA_TAG_OBJECT" "$WORK/llama.cpp"
cmake_static "$WORK/llama.cpp" "$WORK/lbuild" llama-server
cp "$WORK/lbuild/bin/llama-server" "$OUT/Helpers/llama-server"
cp "$WORK/llama.cpp/LICENSE" "$OUT/licenses/LICENSE-llama.cpp"

log "sherpa-onnx $SHERPA_VERSION (release build, SHA-256 checked)"
curl -fsSL --retry 3 -o "$WORK/sherpa.tar.bz2" "$SHERPA_URL"
echo "$SHERPA_SHA256  $WORK/sherpa.tar.bz2" | shasum -a 256 -c - >/dev/null || die "sherpa-onnx archive checksum mismatch"
tar -xjf "$WORK/sherpa.tar.bz2" -C "$WORK"
SHERPA_ROOT="$(dirname "$(dirname "$(find "$WORK" -path '*/bin/sherpa-onnx-offline-tts' -type f | head -n 1)")")"
[[ -d "$SHERPA_ROOT/lib" ]] || die "sherpa-onnx archive layout changed"
cp "$SHERPA_ROOT/bin/sherpa-onnx-offline-tts" "$OUT/Helpers/"
curl -fsSL --retry 3 -o "$OUT/licenses/LICENSE-sherpa-onnx" "https://raw.githubusercontent.com/k2-fsa/sherpa-onnx/v$SHERPA_VERSION/LICENSE"

# Copy every @rpath library the programs need (and what those need) into Frameworks.
queue=("$OUT/Helpers/sherpa-onnx-offline-tts")
while ((${#queue[@]})); do
  item="${queue[0]}"
  queue=("${queue[@]:1}")
  while IFS= read -r ref; do
    name="${ref#@rpath/}"
    [[ -f "$OUT/Frameworks/$name" ]] && continue
    [[ -f "$SHERPA_ROOT/lib/$name" ]] || die "missing library $name for $(basename "$item")"
    cp -L "$SHERPA_ROOT/lib/$name" "$OUT/Frameworks/$name"
    chmod 644 "$OUT/Frameworks/$name"
    queue+=("$OUT/Frameworks/$name")
  done < <(otool -L "$item" | awk 'NR>1 {print $1}' | grep '^@rpath/' | grep -v "/$(basename "$item")\$" || true)
done

for exe in "$OUT/Helpers/"*; do
  if ! otool -l "$exe" | grep -q '@executable_path/../Frameworks'; then
    install_name_tool -add_rpath @executable_path/../Frameworks "$exe"
  fi
done

# Nothing may link a library from outside the app or the system, and everything must be arm64.
for f in "$OUT/Helpers/"* "$OUT/Frameworks/"*; do
  bad="$(otool -L "$f" | awk 'NR>1 {print $1}' | grep -v -E '^(/usr/lib/|/System/Library/|@rpath/|@loader_path/|@executable_path/)' || true)"
  [[ -z "$bad" ]] || die "$(basename "$f") links outside libraries: $bad"
  lipo -archs "$f" | grep -q arm64 || die "$(basename "$f") is not arm64"
done

# Ad-hoc signatures so the programs run straight from this folder. The app build signs them again.
for f in "$OUT/Frameworks/"* "$OUT/Helpers/"*; do codesign --force --sign - "$f"; done

{
  echo "whisper.cpp $WHISPER_TAG $WHISPER_TAG_OBJECT"
  echo "llama.cpp $LLAMA_TAG $LLAMA_TAG_OBJECT"
  echo "sherpa-onnx $SHERPA_VERSION $SHERPA_SHA256"
} > "$OUT/versions.txt"

log "Helper programs:"
ls -l "$OUT/Helpers" "$OUT/Frameworks" >&2
"$OUT/Helpers/llama-server" --version >/dev/null 2>&1 || die "llama-server does not run"
log "Done: $OUT"
