#!/usr/bin/env bash
# Decide how CI signs the app, and make the keychain for it (G182, docs/RELEASING.md "When the Developer ID is active").
#
#   ci-signing.sh setup      writes CICADA_SIGN_MODE, CICADA_SIGN_IDENTITY and CICADA_SIGN_KEYCHAIN to $GITHUB_ENV
#   ci-signing.sh cleanup    deletes the keychain; safe to run when there is none
#
# The mode follows from six values: the secrets MACOS_CERT_P12, MACOS_CERT_PASSWORD, NOTARY_KEY_P8, NOTARY_KEY_ID and
# NOTARY_ISSUER_ID, and the repository variable CICADA_TEAM_ID.
#   all six      developer-id   the owner's certificate, imported into a keychain made for this run
#   none         adhoc          as every release before the Developer ID; or, with CICADA_SIGN_REHEARSAL=1,
#                self-signed    a certificate made here and thrown away: the same import, hardened runtime and
#                               timestamp, so everything but Apple's answer is proven without an Apple account
#   some         fails, naming what is missing. Never a quiet fallback: an ad hoc release after a notarized one would
#                drop every permission people gave the app.
# Only for a throwaway CI machine: it changes the keychain search list, so it refuses to run anywhere else.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=apple-team.sh
. "$HERE/apple-team.sh"
SECURITY="${SECURITY:-security}"
OPENSSL="${OPENSSL:-/usr/bin/openssl}"
REHEARSAL_NAME="Cicada Rehearsal"

die() { echo "✗ $*" >&2; exit 1; }

[ "${GITHUB_ACTIONS:-}" = "true" ] || die "ci-signing.sh runs on a CI machine only; on a Mac use scripts/release/notarized-app.sh"
: "${RUNNER_TEMP:?}" "${GITHUB_ENV:?}"
KEYCHAIN="$RUNNER_TEMP/cicada-signing.keychain-db"

say_env() { printf '%s=%s\n' "$1" "$2" >> "$GITHUB_ENV"; }

cleanup() {
  "$SECURITY" delete-keychain "$KEYCHAIN" 2>/dev/null || true
  rm -rf "$RUNNER_TEMP/cicada-signing"
}

setup() {
  local present=() missing=() name work p12 password identity mode
  for name in MACOS_CERT_P12 MACOS_CERT_PASSWORD NOTARY_KEY_P8 NOTARY_KEY_ID NOTARY_ISSUER_ID CICADA_TEAM_ID; do
    if [ -n "${!name:-}" ]; then present+=("$name"); else missing+=("$name"); fi
  done
  if [ ${#present[@]} -gt 0 ] && [ ${#missing[@]} -gt 0 ]; then
    die "signing is half set up: ${missing[*]} missing (docs/RELEASING.md). Not falling back to an ad hoc build."
  fi

  if [ ${#present[@]} -eq 0 ] && [ "${CICADA_SIGN_REHEARSAL:-0}" != "1" ]; then
    say_env CICADA_SIGN_MODE adhoc
    say_env CICADA_SIGN_IDENTITY -
    echo "Signing ad hoc: no Developer ID is set up."
    return
  fi

  work="$RUNNER_TEMP/cicada-signing"
  mkdir -p "$work"; chmod 700 "$work"
  p12="$work/id.p12"
  if [ ${#present[@]} -gt 0 ]; then
    mode=developer-id
    cicada_require_team || exit 1
    printf '%s' "$MACOS_CERT_P12" | base64 --decode > "$p12" 2>/dev/null || die "MACOS_CERT_P12 is not base64 (base64 -i it.p12 | gh secret set MACOS_CERT_P12)"
    password="$MACOS_CERT_PASSWORD"
    # Apple's intermediate, so the chain is whole on a machine that lacks it. A failed download is not fatal: if it
    # was needed, no valid identity is found below and the run stops there.
    curl -fsSL --retry 3 -o "$work/intermediate.cer" https://www.apple.com/certificateauthority/DeveloperIDG2CA.cer || true
  else
    mode=self-signed
    password="$("$OPENSSL" rand -hex 16)"
    cat > "$work/cert.cnf" <<CNF
[ req ]
distinguished_name = dn
prompt = no
x509_extensions = ext
[ dn ]
CN = $REHEARSAL_NAME
[ ext ]
basicConstraints = critical, CA:false
keyUsage = critical, digitalSignature
extendedKeyUsage = critical, codeSigning
CNF
    "$OPENSSL" req -x509 -newkey rsa:2048 -nodes -sha256 -days 2 -config "$work/cert.cnf" \
      -keyout "$work/key.pem" -out "$work/cert.pem" 2>/dev/null
    "$OPENSSL" pkcs12 -export -inkey "$work/key.pem" -in "$work/cert.pem" -name "$REHEARSAL_NAME" -out "$p12" -passout "pass:$password"
  fi

  local kcpass; kcpass="$("$OPENSSL" rand -hex 24)"
  "$SECURITY" delete-keychain "$KEYCHAIN" 2>/dev/null || true
  "$SECURITY" create-keychain -p "$kcpass" "$KEYCHAIN"
  "$SECURITY" set-keychain-settings -lut 21600 "$KEYCHAIN"
  "$SECURITY" unlock-keychain -p "$kcpass" "$KEYCHAIN"
  [ ! -s "$work/intermediate.cer" ] || "$SECURITY" import "$work/intermediate.cer" -k "$KEYCHAIN" >/dev/null 2>&1 || true
  "$SECURITY" import "$p12" -k "$KEYCHAIN" -P "$password" -f pkcs12 -T /usr/bin/codesign >/dev/null 2>&1 \
    || die "the certificate did not import: a wrong MACOS_CERT_PASSWORD, or a .p12 without its private key"
  "$SECURITY" set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$kcpass" "$KEYCHAIN" >/dev/null
  # This keychain first, then what the machine had.
  local others=() line
  while IFS= read -r line; do
    line="${line#*\"}"; line="${line%\"*}"
    [ -n "$line" ] && [ "$line" != "$KEYCHAIN" ] && others+=("$line")
  done < <("$SECURITY" list-keychains -d user)
  "$SECURITY" list-keychains -d user -s "$KEYCHAIN" ${others[@]+"${others[@]}"}

  if [ "$mode" = developer-id ]; then
    identity="$("$SECURITY" find-identity -v -p codesigning "$KEYCHAIN" | cicada_pick_developer_id)" || exit 1
  else
    # A self-signed certificate is listed only without -v (macOS does not trust it); codesign signs with it.
    identity="$("$SECURITY" find-identity -p codesigning "$KEYCHAIN" | awk -v name="\"$REHEARSAL_NAME\"" 'index($0, name) { print $2; exit }')"
    [ -n "$identity" ] || die "the rehearsal certificate is not listed as a signing identity"
  fi
  rm -rf "$work"
  say_env CICADA_SIGN_MODE "$mode"
  say_env CICADA_SIGN_IDENTITY "$identity"
  say_env CICADA_SIGN_KEYCHAIN "$KEYCHAIN"
  echo "Signing: $mode, hardened runtime, timestamp."
}

case "${1:-}" in
  setup) setup ;;
  cleanup) cleanup ;;
  *) echo "usage: ci-signing.sh setup|cleanup" >&2; exit 2 ;;
esac
