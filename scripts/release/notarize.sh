#!/usr/bin/env bash
# Have Apple notarize a signed Cicada.app, or the signed DMG that carries it, staple the ticket to it and check the
# result (G182, docs/RELEASING.md).
#
#   notarize.sh <Cicada.app|Cicada.dmg>                          submit, wait, read the log, staple, check
#   notarize.sh <Cicada.app|Cicada.dmg> --resume <submission>    the same, for a submission already made of this build
#
# An app is zipped to be submitted and must then be accepted by Gatekeeper as an app (spctl -t exec); a DMG is
# submitted as it is and must be accepted as a download to open (spctl -t open --context context:primary-signature).
#
# Credentials, one of:
#   NOTARY_PROFILE                                    a keychain profile on a Mac ("cicada-notary")
#   NOTARY_KEY_P8, NOTARY_KEY_ID, NOTARY_ISSUER_ID    the App Store Connect key, as CI holds it (the .p8 file's text)
# NOTARY_TIMEOUT   how long to wait for Apple's answer (default 240m: the first submission took 2 h 35 min)
# NOTARY_LOG       where Apple's log is kept (default: notary-log.json beside the app)
#
# Exits 0 only for an app that is accepted, stapled and that Gatekeeper calls "Notarized Developer ID". 1: refused, with
# each of Apple's reasons printed. 75: still in progress at the timeout; nothing is lost, run it again with --resume.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=apple-team.sh
. "$HERE/apple-team.sh"
XCRUN="${XCRUN:-xcrun}"
SPCTL="${SPCTL:-spctl}"

APP="${1:?usage: notarize.sh <Cicada.app|Cicada.dmg> [--resume <submission id>]}"
APP="${APP%/}"
ID=""
if [ "${2:-}" = "--resume" ]; then ID="${3:?--resume needs the submission id}"; fi
TIMEOUT="${NOTARY_TIMEOUT:-240m}"
LOG="${NOTARY_LOG:-$(dirname "$APP")/notary-log.json}"

die() { echo "✗ $*" >&2; exit 1; }
case "$APP" in
  *.dmg) KIND=dmg; [ -f "$APP" ] || die "no such disk image: $APP" ;;
  *) KIND=app; [ -d "$APP/Contents/MacOS" ] || die "not an app bundle: $APP" ;;
esac
cicada_require_team || exit 1

WORK="$(mktemp -d)"; chmod 700 "$WORK"
trap 'rm -rf "$WORK"' EXIT
if [ -n "${NOTARY_PROFILE:-}" ]; then
  auth=(--keychain-profile "$NOTARY_PROFILE")
else
  [ -n "${NOTARY_KEY_P8:-}" ] && [ -n "${NOTARY_KEY_ID:-}" ] && [ -n "${NOTARY_ISSUER_ID:-}" ] \
    || die "no notary credentials: set NOTARY_PROFILE, or NOTARY_KEY_P8, NOTARY_KEY_ID and NOTARY_ISSUER_ID"
  case "$NOTARY_KEY_P8" in *"BEGIN PRIVATE KEY"*) ;; *) die "NOTARY_KEY_P8 is not the .p8 file's text (gh secret set NOTARY_KEY_P8 < AuthKey_….p8)" ;; esac
  (umask 077; printf '%s\n' "$NOTARY_KEY_P8" > "$WORK/key.p8")
  auth=(--key "$WORK/key.p8" --key-id "$NOTARY_KEY_ID" --issuer "$NOTARY_ISSUER_ID")
fi
json() { /usr/bin/env python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2]) or "")' "$1" "$2"; }

if [ -z "$ID" ]; then
  if [ "$KIND" = app ]; then upload="$WORK/Cicada.zip"; ditto -c -k --keepParent "$APP" "$upload"; else upload="$APP"; fi
  # Submitted without --wait, so the id is known, and printed, before the long part.
  "$XCRUN" notarytool submit "$upload" "${auth[@]}" --no-wait --output-format json > "$WORK/submit.json" \
    || { cat "$WORK/submit.json" >&2; die "Apple did not take the submission (a 401 or 403 is the key, its role or an agreement waiting to be accepted)"; }
  ID="$(json "$WORK/submit.json" id)"
  [ -n "$ID" ] || { cat "$WORK/submit.json" >&2; die "no submission id in Apple's answer"; }
fi
echo "  submission $ID, waiting up to $TIMEOUT"
"$XCRUN" notarytool wait "$ID" "${auth[@]}" --timeout "$TIMEOUT" > "$WORK/wait.txt" 2>&1 || true
"$XCRUN" notarytool info "$ID" "${auth[@]}" --output-format json > "$WORK/info.json" \
  || { tail -5 "$WORK/wait.txt" >&2; die "could not read submission $ID; try again with --resume $ID"; }
STATUS="$(json "$WORK/info.json" status)"
if [ "$STATUS" = "In Progress" ]; then
  echo "✗ Apple is still working on $ID. Keep this build and run: notarize.sh <this $(basename "$APP")> --resume $ID" >&2
  exit 75
fi

# Apple: "Always check the log file, even if notarization succeeds."
"$XCRUN" notarytool log "$ID" "${auth[@]}" "$LOG" > /dev/null || die "no log for $ID (status: $STATUS)"
/usr/bin/env python3 - "$LOG" <<'PY'
import json, sys
log = json.load(open(sys.argv[1]))
issues = log.get("issues") or []
print(f"  Apple: {log.get('status')} - {log.get('statusSummary')} ({len(issues)} issue(s))")
for i in issues:
    print(f"    {i.get('severity')}: {i.get('path')} [{i.get('architecture')}]: {i.get('message')} {i.get('docUrl') or ''}".rstrip())
PY
[ "$STATUS" = "Accepted" ] || die "notarization: $STATUS. The log is $LOG"

# The ticket can take a moment to appear after "Accepted".
for attempt in 1 2 3 4 5; do
  if "$XCRUN" stapler staple -q "$APP"; then break; fi
  [ "$attempt" -lt 5 ] || die "accepted, but the ticket could not be stapled; run it again with --resume $ID"
  sleep "${NOTARY_STAPLE_DELAY:-15}"
done
"$XCRUN" stapler validate -q "$APP" || die "the stapled ticket does not validate"
if [ "$KIND" = app ]; then assess=(-t exec); else assess=(-t open --context context:primary-signature); fi
"$SPCTL" -a -vv "${assess[@]}" "$APP" > "$WORK/spctl.txt" 2>&1 || { sed '/^origin=/d' "$WORK/spctl.txt" >&2; die "Gatekeeper refuses the notarized $KIND"; }
grep -q '^source=Notarized Developer ID$' "$WORK/spctl.txt" || { sed '/^origin=/d' "$WORK/spctl.txt" >&2; die "Gatekeeper does not call it notarized"; }
echo "  ✓ notarized, stapled, and Gatekeeper accepts it (Notarized Developer ID)"
