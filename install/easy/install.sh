#!/usr/bin/env bash
# Pentecost Box: one-command install for Mac and Linux.
#
#   bash install/easy/install.sh               # from a downloaded copy of the project
#   curl -fsSL https://raw.githubusercontent.com/cinderandcrown/pentecost-box/main/install/easy/install.sh | bash
#
# Options are passed on to setup_box.py:  --dry-run  --yes  --test  --no-voices  --langs en,es  --port 8090  --help
# Everything goes in ~/PentecostBox (or $PBOX_HOME). No administrator rights are needed and it never runs sudo.
# (If a system package is missing it tells you the exact command to run yourself.)
# Safe to run again: it only does what is still missing.
set -euo pipefail

PB_HOME="${PBOX_HOME:-$HOME/PentecostBox}"
REPO_TGZ="https://codeload.github.com/cinderandcrown/pentecost-box/tar.gz/refs/heads/main"
say()  { printf '\n\033[1;33m==>\033[0m %s\n' "$*"; }
ok()   { printf '    \033[1;32mok\033[0m %s\n' "$*"; }
stop() { printf '\n\033[1;31mSTOPPED:\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || stop "Please run this as your normal user, not with sudo. Everything is installed for your user."
case "$(uname -s)" in Darwin) OS=mac;; Linux) OS=linux;; *) stop "This script is for Mac and Linux. On Windows use install\\easy\\install.ps1";; esac

say "Pentecost Box setup (folder: $PB_HOME)"
mkdir -p "$PB_HOME"

# ---- 1. Python 3.10 or newer
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then PY="$(command -v "$c")"; break; fi
done
if [ -z "$PY" ]; then
  if [ "$OS" = mac ]; then
    stop "Python 3.10 or newer is needed. Install it from https://www.python.org/downloads/macos/ (the normal installer), then run this again."
  else
    stop "Python 3.10 or newer is needed. On Ubuntu or Debian run:  sudo apt install python3 python3-venv   then run this again."
  fi
fi
ok "Python: $("$PY" --version 2>&1)"
if ! "$PY" -c 'import venv, ensurepip' >/dev/null 2>&1; then
  [ "$OS" = linux ] && stop "Python's venv module is missing. Run:  sudo apt install python3-venv   (it asks for your password), then run this again."
  stop "Python's venv module is missing. Reinstall Python from python.org, then run this again."
fi

# ---- 2. the program: this copy, or download it
HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
if [ -n "$HERE" ] && [ -f "$HERE/../../pyproject.toml" ] && [ -f "$HERE/setup_box.py" ]; then
  SRC="$(cd "$HERE/../.." && pwd)"
  ok "using this copy of Pentecost Box: $SRC"
else
  say "Downloading Pentecost Box"
  command -v curl >/dev/null 2>&1 || stop "curl is needed. Install it, then run this again."
  rm -rf "$PB_HOME/app.new" && mkdir -p "$PB_HOME/app.new"
  curl -fL --progress-bar "$REPO_TGZ" | tar -xz -C "$PB_HOME/app.new" --strip-components=1 || stop "the download failed; check the internet connection"
  rm -rf "$PB_HOME/app" && mv "$PB_HOME/app.new" "$PB_HOME/app"
  SRC="$PB_HOME/app"
  ok "program in $SRC"
fi

# ---- 3. private Python environment (nothing is installed into the system)
VENV="$PB_HOME/venv"
if [ ! -x "$VENV/bin/python" ]; then
  say "Making a private Python environment"
  "$PY" -m venv "$VENV" || stop "could not make the Python environment in $VENV"
fi
say "Installing Pentecost Box into it (a few minutes the first time)"
"$VENV/bin/python" -m pip install -q --disable-pip-version-check --upgrade pip >/dev/null
"$VENV/bin/python" -m pip install -q --disable-pip-version-check "$SRC" || stop "the Python packages did not install; check the internet connection and run this again"
ok "Pentecost Box $("$VENV/bin/python" -c 'import pentecost_box; print(pentecost_box.__version__)')"

# ---- 4. hardware, models, Ollama, settings, shortcut, start (shared with Windows)
exec "$VENV/bin/python" "$SRC/install/easy/setup_box.py" --home "$PB_HOME" "$@"
