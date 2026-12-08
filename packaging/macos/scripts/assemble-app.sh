#!/usr/bin/env bash
# Step 3. Put the Python runtime and the license files inside the built app, and trim what a notarized app
# does not need. Result: build/stage/PentecostBox.app (still unsigned).
set -euo pipefail
# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

[[ -d "$BUILT_APP" ]] || die "no built app at $BUILT_APP. Run scripts/build-swift.sh first."
[[ -x "$RUNTIME_DIR/bin/python${PY_MAJOR_MINOR}" ]] || die "no Python runtime at $RUNTIME_DIR. Run scripts/fetch-python.sh first."
require_cmd ditto

log "Copying the app"
rm -rf "$STAGE_DIR"
mkdir -p "$STAGE_DIR"
ditto "$BUILT_APP" "$APP_BUNDLE"

RES="$APP_BUNDLE/Contents/Resources"
mkdir -p "$RES"

# Fallback icon for a bundle whose asset catalog did not already write AppIcon.icns.
# An Xcode build compiles Assets.xcassets into Resources/AppIcon.icns; this copy is
# only used if that file is missing.
if [[ ! -f "$RES/AppIcon.icns" && -f "$MAC_DIR/PentecostBox/AppIcon.icns" ]]; then
  log "Adding fallback AppIcon.icns"
  cp "$MAC_DIR/PentecostBox/AppIcon.icns" "$RES/AppIcon.icns"
fi

log "Embedding Python into Contents/Resources/python"
ditto "$RUNTIME_DIR" "$RES/python"

# The first-run model download (the menu-bar app runs it with the bundled Python). Plain shell scripts, not code,
# so they are not signed individually; the app's seal covers them as resources.
log "Adding the first-run model scripts"
mkdir -p "$RES/scripts"
for f in first-run-models.sh fetch-runtimes.sh; do
  cp "$SCRIPTS_DIR/$f" "$RES/scripts/$f"
  chmod 755 "$RES/scripts/$f"
done

PYROOT="$RES/python"
log "Trimming the runtime"
# Console scripts (uvicorn, pbox, ...) have absolute shebang paths from the build machine; they are not used.
# Keep only the interpreter and its two symlinks.
find "$PYROOT/bin" -mindepth 1 -maxdepth 1 \
  ! -name "python${PY_MAJOR_MINOR}" ! -name python3 ! -name python \
  -exec rm -rf {} +
rm -rf "$PYROOT/include" "$PYROOT/share"
rm -rf "$PYROOT/lib/python${PY_MAJOR_MINOR}/test" \
       "$PYROOT/lib/python${PY_MAJOR_MINOR}/idlelib" \
       "$PYROOT/lib/python${PY_MAJOR_MINOR}/turtledemo" \
       "$PYROOT/lib/python${PY_MAJOR_MINOR}"/config-*
# Windows launcher stubs that some packages ship; notarization does not need them.
find "$PYROOT" -name '*.exe' -type f -delete

# Compile .pyc now, BEFORE signing. At run time the app sets PYTHONDONTWRITEBYTECODE so the signed bundle never changes.
log "Pre-compiling Python files"
"$PYROOT/bin/python${PY_MAJOR_MINOR}" -m compileall -q -j 0 "$PYROOT/lib" || warn "some files did not compile (see above)"

log "Adding license files (Apache-2.0 requires NOTICE to travel with the app)"
for f in LICENSE NOTICE THIRD_PARTY_LICENSES.md TRADEMARKS.md; do
  if [[ -f "$REPO_ROOT/$f" ]]; then cp "$REPO_ROOT/$f" "$RES/$f"; else warn "$f not found in repository root"; fi
done

{
  echo "python-build-standalone ${PBS_RELEASE}  CPython ${PBS_PYTHON}  sha256 ${PBS_SHA256}"
  echo "built $(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$RES/BUILD_INFO.txt"

log "Assembled: $APP_BUNDLE"
