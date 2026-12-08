#!/usr/bin/env bash
# Shared helpers for the native macOS scripts. Source this file; do not run it.
# shellcheck shell=bash
set -euo pipefail

_here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPTS_DIR="$_here"
APPLE_DIR="$(cd "$SCRIPTS_DIR/.." && pwd)"
REPO_ROOT="$(cd "$APPLE_DIR/.." && pwd)"
BUILD_DIR="${PBOX_BUILD_DIR:-$APPLE_DIR/build}"

# shellcheck source=versions.env
source "$SCRIPTS_DIR/versions.env"

XCODE_DERIVED="$BUILD_DIR/xcode"
BUILT_APP="$XCODE_DERIVED/Build/Products/Release/${APP_NAME}.app"
STAGE_DIR="$BUILD_DIR/stage"
APP_BUNDLE="$STAGE_DIR/${APP_NAME}.app"
DIST_DIR="$BUILD_DIR/dist"
DMG_PATH="$DIST_DIR/${APP_NAME}-${APP_VERSION}-arm64.dmg"
ENTITLEMENTS="$APPLE_DIR/PentecostBoxNative/PentecostBoxNative.entitlements"

log() { printf '==> %s\n' "$*" >&2; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

require_cmd() {
  local c
  for c in "$@"; do
    command -v "$c" >/dev/null 2>&1 || die "missing command: $c"
  done
}

require_env() {
  local n
  for n in "$@"; do
    [[ -n "${!n:-}" ]] || die "environment variable $n is not set"
  done
}

require_apple_silicon_mac() {
  [[ "$(uname -s)" == "Darwin" ]] || die "this step must run on a Mac (this is $(uname -s))"
  [[ "$(uname -m)" == "arm64" ]] || die "this step must run on Apple Silicon (this is $(uname -m))"
}
