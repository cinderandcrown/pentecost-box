#!/usr/bin/env bash
# UNTESTED on a Mac (written on Linux). Gets the two helper programs the Mac profile starts:
#   llama-server   from the llama.cpp release (MIT), pinned by version and SHA-256
#   whisper-server built from the whisper.cpp source (MIT) at a pinned tag, with Metal
# Output: a folder you pass to "pbox bundle build --binaries". Needs: curl, tar, shasum, and for whisper.cpp git, cmake and
# the Xcode command line tools (xcode-select --install).
set -euo pipefail

LLAMA_TAG="b13046"
LLAMA_ASSET="llama-${LLAMA_TAG}-bin-macos-arm64.tar.gz"
LLAMA_SHA256="ea79f109ac189c22f4da4fdc398875770480bdd53193074aa0b9a82fcf7db076"   # checked 2026-12-07
WHISPER_TAG="v1.9.6"
WHISPER_COMMIT="00c1630c14fc8fc187aa4c5ae3975d81ac2e6517"   # tag object for v1.9.6 (checked 2026-12-07); re-check on bump

OUT="${1:?usage: fetch-runtimes.sh OUTPUT_DIR}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$OUT"

[ "$(uname -s)" = "Darwin" ] && [ "$(uname -m)" = "arm64" ] || { echo "This is for Apple Silicon Macs."; exit 1; }

echo "==> llama.cpp $LLAMA_TAG (Metal)"
curl -fL --retry 3 -o "$WORK/llama.tgz" "https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA_TAG/$LLAMA_ASSET"
echo "$LLAMA_SHA256  $WORK/llama.tgz" | shasum -a 256 -c -
tar xzf "$WORK/llama.tgz" -C "$WORK"
# llama-server and its dylibs must stay in one folder
cp -R "$WORK/llama-$LLAMA_TAG/." "$OUT/"

echo "==> whisper.cpp $WHISPER_TAG (build from source, Metal)"
git clone --depth 1 --branch "$WHISPER_TAG" https://github.com/ggml-org/whisper.cpp "$WORK/whisper.cpp"
TAG_OBJ="$(git -C "$WORK/whisper.cpp" rev-parse "refs/tags/$WHISPER_TAG")"
[ "$TAG_OBJ" = "$WHISPER_COMMIT" ] || { echo "whisper.cpp tag does not match the pinned value. Stop."; exit 1; }
cmake -S "$WORK/whisper.cpp" -B "$WORK/wbuild" -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_METAL=ON -DGGML_METAL_EMBED_LIBRARY=ON
cmake --build "$WORK/wbuild" -j --target whisper-server
cp "$WORK/wbuild/bin/whisper-server" "$OUT/whisper-server"
cp "$WORK/whisper.cpp/LICENSE" "$OUT/LICENSE-whisper.cpp"

echo "Done. Helper programs are in $OUT"
echo "Note: they are not notarized. Programs fetched by curl or git carry no quarantine flag; Apple Silicon still needs a signature."
echo "llama.cpp's release builds are ad-hoc signed (not verified here); the whisper-server you just built gets an ad-hoc signature from the linker."
