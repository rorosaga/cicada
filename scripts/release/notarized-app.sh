#!/usr/bin/env bash
# Build the signed and notarized Cicada.app on a Mac, the way CI does, and publish nothing (G182, docs/RELEASING.md).
#
#   CICADA_TEAM_ID=<the Team ID> scripts/release/notarized-app.sh [OUT_DIR]     default OUT_DIR: dist/
#   scripts/release/notarized-app.sh --rehearse [OUT_DIR]
#
# Signs with the Developer ID Application certificate of that team in the login keychain (macOS asks once whether
# codesign may use the key: Always Allow), checks every code file, smoke-tests the hardened app, has Apple notarize it
# with the keychain profile NOTARY_PROFILE (default "cicada-notary"), staples it and writes OUT_DIR/Cicada-<version>.zip.
#
# --rehearse needs no Apple account and opens no keychain: an ad hoc signature with the same hardened runtime and
# entitlements, every check but Apple's, and no zip.
# Env: CICADA_APP  an app bundle.sh --release --with-backend already built: signed again here, not built.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
# shellcheck source=apple-team.sh
. "$HERE/apple-team.sh"
REHEARSE=0
if [ "${1:-}" = "--rehearse" ]; then REHEARSE=1; shift; fi
OUT="${1:-$REPO/dist}"
PORT="${CICADA_SMOKE_PORT:-18000}"

if [ "$REHEARSE" = 1 ]; then
  export CICADA_SIGN_IDENTITY=- CICADA_SIGN_HARDENED=1
  check=(--rehearsal)
else
  cicada_require_team || exit 1
  CICADA_SIGN_IDENTITY="$(security find-identity -v -p codesigning | cicada_pick_developer_id)" || exit 1
  export CICADA_SIGN_IDENTITY
  check=(--team "$CICADA_TEAM_ID")
fi

if [ -n "${CICADA_APP:-}" ]; then
  APP="$CICADA_APP"
  "$HERE/sign-app.sh" "$APP"
else
  (cd "$REPO/app/CicadaApp" && ./bundle.sh --release --with-backend)
  APP="$REPO/app/CicadaApp/.build/release/Cicada.app"
fi
python3 "$HERE/check_signed.py" "$APP" "${check[@]}"
"$HERE/smoke-test.sh" "$APP" "$PORT"
if [ "$REHEARSE" = 1 ]; then
  echo "✓ rehearsed: everything but the certificate and Apple's answer. Nothing was submitted."
  exit 0
fi
NOTARY_PROFILE="${NOTARY_PROFILE:-cicada-notary}" "$HERE/notarize.sh" "$APP"
mkdir -p "$OUT"
ZIP="$OUT/Cicada-$(tr -d '[:space:]' < "$REPO/VERSION").zip"
ditto -c -k --keepParent "$APP" "$ZIP"   # after stapling, so the ticket is in it
echo "✓ $ZIP ($(shasum -a 256 "$ZIP" | cut -d' ' -f1)). Nothing was published."
