#!/usr/bin/env bash
# Checks that every secret the TestFlight upload needs is present, without printing any value.
# Exits 0 when all are set, 3 when some are missing (and names them), 4 when one is malformed.
# Runs anywhere bash runs, so CI can test the "secrets are missing" path before the account exists.
# Usage: apple/scripts/testflight-preflight.sh [--upload]
set -uo pipefail

REQUIRED=(APPLE_TEAM_ID MAS_APP_CERT_P12 MAS_APP_CERT_PASSWORD MAS_INSTALLER_CERT_P12 MAS_INSTALLER_CERT_PASSWORD MAS_PROVISIONING_PROFILE)
if [[ "${1:-}" == "--upload" ]]; then
  REQUIRED+=(ASC_KEY_ID ASC_ISSUER_ID ASC_KEY_P8)
fi

annotate() { # GitHub shows ::error:: lines at the top of the run.
  if [[ -n "${GITHUB_ACTIONS:-}" ]]; then echo "::error title=TestFlight setup::$*"; fi
  echo "ERROR: $*" >&2
}

missing=()
for name in "${REQUIRED[@]}"; do
  [[ -n "${!name:-}" ]] || missing+=("$name")
done
if ((${#missing[@]})); then
  annotate "Missing secrets: ${missing[*]}. Nothing was built or uploaded. Add them in GitHub > Settings > Secrets and variables > Actions, then run again. The exact steps are in apple/TESTFLIGHT_CHECKLIST.md."
  exit 3
fi

problems=()
[[ "$APPLE_TEAM_ID" =~ ^[A-Z0-9]{10}$ ]] || problems+=("APPLE_TEAM_ID must be the 10-character team id")
[[ "$APPLE_TEAM_ID" != "YOUR_TEAM_ID" ]] || problems+=("APPLE_TEAM_ID is still the placeholder")
for name in MAS_APP_CERT_P12 MAS_INSTALLER_CERT_P12 MAS_PROVISIONING_PROFILE; do
  if ! printf '%s' "${!name}" | base64 --decode >/dev/null 2>&1; then
    problems+=("$name is not base64 (encode the file with: base64 -i FILE | pbcopy)")
  fi
done
if [[ "${1:-}" == "--upload" ]]; then
  grep -q "BEGIN PRIVATE KEY" <<<"$ASC_KEY_P8" || problems+=("ASC_KEY_P8 must be the full text of the AuthKey_XXXX.p8 file")
  [[ "$ASC_KEY_ID" =~ ^[A-Z0-9]{10}$ ]] || problems+=("ASC_KEY_ID must be the 10-character key id")
  [[ "$ASC_ISSUER_ID" =~ ^[0-9a-fA-F-]{36}$ ]] || problems+=("ASC_ISSUER_ID must be the issuer UUID")
fi
if ((${#problems[@]})); then
  for p in "${problems[@]}"; do annotate "$p"; done
  exit 4
fi
echo "All TestFlight secrets are present (values not shown)."
