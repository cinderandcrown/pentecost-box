#!/usr/bin/env bash
# Builds llama.cpp (llama-server) and whisper.cpp (whisper-server) with CUDA on a reference rig,
# for packing into the offline bundle:  bash build_binaries.sh OUT_DIR CUDA_ARCH
#   CUDA_ARCH: 87 = Jetson Orin, 120 = RTX 50-series (Blackwell desktop), 121 = GB10 (GX10 / DGX Spark)
# Pin LLAMA_TAG / WHISPER_TAG once a version passes the Pentecost Bench, so every unit matches.
set -euo pipefail
OUT="${1:?output dir}"; ARCH="${2:?cuda arch}"
LLAMA_TAG="${LLAMA_TAG:-master}"; WHISPER_TAG="${WHISPER_TAG:-master}"
WORK="$(mktemp -d)"; mkdir -p "$OUT"
export PATH="/usr/local/cuda/bin:$PATH"
command -v nvcc >/dev/null || { echo "nvcc not found: install the CUDA toolkit that matches this JetPack/DGX OS"; exit 1; }
git clone --depth 1 --branch "$LLAMA_TAG" https://github.com/ggml-org/llama.cpp "$WORK/llama.cpp"
cmake -S "$WORK/llama.cpp" -B "$WORK/llama.cpp/build" -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES="$ARCH" \
      -DLLAMA_CURL=OFF -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF
cmake --build "$WORK/llama.cpp/build" -j"$(nproc)" --target llama-server
cp "$WORK/llama.cpp/build/bin/llama-server" "$OUT/"
git clone --depth 1 --branch "$WHISPER_TAG" https://github.com/ggml-org/whisper.cpp "$WORK/whisper.cpp"
cmake -S "$WORK/whisper.cpp" -B "$WORK/whisper.cpp/build" -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES="$ARCH" \
      -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DWHISPER_BUILD_SERVER=ON
cmake --build "$WORK/whisper.cpp/build" -j"$(nproc)" --target whisper-server
cp "$WORK/whisper.cpp/build/bin/whisper-server" "$OUT/"
( cd "$WORK/llama.cpp" && git rev-parse HEAD ) > "$OUT/llama.cpp.version"
( cd "$WORK/whisper.cpp" && git rev-parse HEAD ) > "$OUT/whisper.cpp.version"
rm -rf "$WORK"
echo "built into $OUT"
