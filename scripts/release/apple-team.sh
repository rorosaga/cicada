# Cicada's Apple Team ID, checked. Sourced, never run (docs/RELEASING.md, "The Team ID is one variable").
#
# CICADA_TEAM_ID is the ONE place the Team ID is given: a repository variable in CI, an environment variable on a Mac.
# Nothing here or in a workflow names it, and nothing guesses it from a keychain or an Xcode account: a Mac can hold
# certificates and accounts of teams that are not Cicada's, and signing with one of those would be wrong for both.
#
#   cicada_require_team          fails unless CICADA_TEAM_ID is a well-formed Team ID that may sign Cicada
#   cicada_team_refused <id>     true for a team that must never sign Cicada, whatever the variable says

# sha256 of "cicada-refused-team:<TEAMID>", one per line: never the id itself.
CICADA_REFUSED_TEAM_HASHES="
fbceb9164b96b45af7630afac447a0488c17082f59b51f81a7762dedb7ac226c
"

cicada_team_refused() {
  local hash
  hash="$(printf 'cicada-refused-team:%s' "$1" | shasum -a 256 | cut -d' ' -f1)"
  case "$CICADA_REFUSED_TEAM_HASHES" in *"$hash"*) return 0 ;; esac
  return 1
}

cicada_require_team() {
  if [[ ! "${CICADA_TEAM_ID:-}" =~ ^[A-Z0-9]{10}$ ]]; then
    echo "✗ CICADA_TEAM_ID is not set to a Team ID (ten capital letters and digits, from developer.apple.com/account)" >&2
    return 1
  fi
  if cicada_team_refused "$CICADA_TEAM_ID"; then
    echo "✗ CICADA_TEAM_ID names a team that is not Cicada's. Nothing was signed. Use the Team ID of the owner's own membership." >&2
    return 1
  fi
}

# The one Developer ID Application identity of CICADA_TEAM_ID in `security find-identity` output on stdin, by SHA-1
# hash, so no name is ever printed. Any other team's certificate is passed over; a refused team's is never picked.
cicada_pick_developer_id() {
  local line found="" re='^[[:space:]]*[0-9]+\)[[:space:]]+([0-9A-Fa-f]{40})[[:space:]]+"Developer ID Application: .*\(([A-Z0-9]{10})\)"[[:space:]]*$'
  while IFS= read -r line; do
    [[ $line =~ $re ]] || continue
    [ "${BASH_REMATCH[2]}" = "$CICADA_TEAM_ID" ] || continue
    cicada_team_refused "${BASH_REMATCH[2]}" && continue
    [ -n "$found" ] || found="${BASH_REMATCH[1]}"   # read to the end, so the writer never meets a closed pipe
  done
  if [ -n "$found" ]; then printf '%s\n' "$found"; return 0; fi
  echo "✗ no valid \"Developer ID Application\" certificate of the team in CICADA_TEAM_ID" >&2
  return 1
}
