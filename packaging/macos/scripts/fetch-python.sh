#!/usr/bin/env bash
# Step 1. Fetch a relocatable Python for Apple Silicon (pinned, checksum-verified) and install the
# server's requirements into it.
#
#   scripts/fetch-python.sh                 full run; needs an Apple Silicon Mac (it runs the arm64 python)
#   scripts/fetch-python.sh --verify-only   only download and check the sha256; works on any computer
#
# Output: build/runtime/python/   (the interpreter plus site-packages)
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

VERIFY_ONLY=0
case "${1:-}" in
  --verify-only) VERIFY_ONLY=1 ;;
  "") ;;
  *) die "usage: fetch-python.sh [--verify-only]" ;;
esac

require_cmd curl tar awk
CACHE_DIR="$BUILD_DIR/cache"
ARCHIVE="$CACHE_DIR/$PBS_ASSET"
URL="https://github.com/astral-sh/python-build-standalone/releases/download/${PBS_RELEASE}/${PBS_ASSET}"
mkdir -p "$CACHE_DIR"

if [[ -f "$ARCHIVE" && "$(sha256_of "$ARCHIVE")" == "$PBS_SHA256" ]]; then
  log "Python archive already downloaded and verified: $PBS_ASSET"
else
  log "Downloading $PBS_ASSET"
  curl --fail --location --silent --show-error --proto '=https' --tlsv1.2 --output "$ARCHIVE.part" "$URL"
  actual="$(sha256_of "$ARCHIVE.part")"
  if [[ "$actual" != "$PBS_SHA256" ]]; then
    rm -f "$ARCHIVE.part"
    die "sha256 mismatch for $PBS_ASSET (expected $PBS_SHA256, got $actual). Not using it."
  fi
  mv "$ARCHIVE.part" "$ARCHIVE"
  log "sha256 OK"
fi
[[ "$VERIFY_ONLY" -eq 1 ]] && exit 0

require_apple_silicon_mac

log "Extracting into $RUNTIME_DIR"
rm -rf "$BUILD_DIR/runtime"
mkdir -p "$BUILD_DIR/runtime"
tar -xzf "$ARCHIVE" -C "$BUILD_DIR/runtime"
PY="$RUNTIME_DIR/bin/python${PY_MAJOR_MINOR}"
[[ -x "$PY" ]] || die "expected $PY after extracting"

# Which requirements: a frozen lock file if one is committed, otherwise the loose list.
REQ="$MAC_DIR/requirements-macos.txt"
if [[ -f "$MAC_DIR/requirements-macos.lock" ]]; then
  REQ="$MAC_DIR/requirements-macos.lock"
fi
log "Installing requirements from $(basename "$REQ") (wheels only, no source builds)"
"$PY" -m pip install --no-input --disable-pip-version-check --only-binary=:all: --no-compile -r "$REQ"

# The server itself. Built from a copy so the repository root gets no build/ or egg-info folders.
SRC_COPY="$BUILD_DIR/server-src"
rm -rf "$SRC_COPY" "$BUILD_DIR/wheels"
mkdir -p "$SRC_COPY" "$BUILD_DIR/wheels"
cp -R "$REPO_ROOT/pentecost_box" "$SRC_COPY/pentecost_box"
cp "$REPO_ROOT/pyproject.toml" "$REPO_ROOT/README.md" "$SRC_COPY/"
find "$SRC_COPY" -name '__pycache__' -type d -prune -exec rm -rf {} +
log "Building and installing the server package"
"$PY" -m pip wheel --no-input --disable-pip-version-check --no-deps -w "$BUILD_DIR/wheels" "$SRC_COPY"
"$PY" -m pip install --no-input --disable-pip-version-check --no-deps --no-compile --force-reinstall "$BUILD_DIR"/wheels/pentecost_box-*.whl

# Keep a record of exactly what went in. Copy it to requirements-macos.lock to freeze the next build.
"$PY" -m pip freeze --all --exclude pentecost-box > "$BUILD_DIR/requirements-macos.frozen.txt"
log "Exact package versions saved to build/requirements-macos.frozen.txt"

# pip and setuptools are not needed at run time (and ship Windows .exe launchers we do not want in a notarized app).
"$PY" -m pip uninstall -y pip setuptools wheel >/dev/null 2>&1 || true
log "Runtime ready: $RUNTIME_DIR"
