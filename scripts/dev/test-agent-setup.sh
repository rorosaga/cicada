#!/usr/bin/env bash
#
# Follow the prompt a person pastes into their agent (install.md, "Ask your agent"; G76) on a clean, throwaway machine,
# word for word, with the real agent programs installed and signed in to nothing. Run by .github/workflows/agent-setup.yml.
#
#   scripts/dev/test-agent-setup.sh          (CICADA_CLEAN_MACHINE=1 says this machine may be installed on)
#
# The commands are read out of install.md, never copied here; only the branch in their address becomes this commit, since
# `main` has the last release's scripts. No model runs: what an agent decides is not tested here, what it is told to run is.
#   1. the installer line exits 0 with nobody connected and one memory made;
#   2. `cicada connect` from an agent's shell shows and changes nothing; with --yes it connects that agent alone;
#   3. a second agent then connects itself, and finds the same memory;
#   4. naming another agent is refused, and so is `cicada setup`.
set -euo pipefail
[ "${CICADA_CLEAN_MACHINE:-}" = 1 ] || { echo "This installs Cicada for real: only on a throwaway machine (CICADA_CLEAN_MACHINE=1)." >&2; exit 2; }
[ ! -e "$HOME/.cicada" ] && [ ! -e "$HOME/cicada" ] || { echo "This machine already has a Cicada; it was left alone." >&2; exit 2; }

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
SHA="${GITHUB_SHA:-$(git -C "$REPO" rev-parse HEAD)}"
OUT="$(mktemp -d)"
pass() { printf '\033[32mPASS\033[0m %s\n' "$1"; }
fail() { printf '\033[31mFAIL\033[0m %s\n' "$1" >&2; for f in "$OUT"/*.txt; do echo "--- $f"; tail -40 "$f"; done >&2; exit 1; }

if [ "$(uname -s)" = Darwin ]; then OS=Mac; CLI="$HOME/.cicada/bin/cicada"; else OS=Linux; CLI="$HOME/.local/bin/cicada"; fi
line="$(sed -n "s/^   $OS: \(f=.*\)$/\1/p" "$REPO/install.md" | head -1)"
[ -n "$line" ] || fail "install.md has no $OS line"
grep -qF "~${CLI#"$HOME"} connect" "$REPO/install.md" || fail "install.md does not name $CLI connect"

# 1. the installer, as the prompt has it
echo "\$ $line"
start=$(date +%s)
at="/$SHA/"   # a variable: macOS's bash 3.2 keeps a backslash written in the replacement
bash -c "${line//\/main\//$at}" > "$OUT/install.txt" 2>&1 < /dev/null || fail "the installer line exited $?"
echo "installed in $(( $(date +%s) - start )) s"
[ -x "$CLI" ] || fail "no command at $CLI"
curl -fsS http://127.0.0.1:8000/healthz | grep -q '"status"' || fail "the backend does not answer"
grep -qF "$CLI connect" "$OUT/install.txt" || fail "the installer did not say what comes next"
[ -d "$HOME/cicada/memory" ] || fail "no memory folder"
if grep -rqs cicada "$HOME/.claude.json" "$HOME/.claude/settings.json" "$HOME/.codex" "$HOME/.gemini/settings.json" "$HOME/.cursor"; then
  fail "the installer connected an agent"
fi
pass "the installer line works here, made one memory and connected nobody"

# An agent's shell: only the variable that agent itself sets.
as() { local who="$1"; shift; case "$who" in
  claude-code) env CLAUDECODE=1 CLAUDE_CODE_SESSION_ID=11111111-2222-4333-8444-555555555555 "$@" ;;
  codex) env CODEX_THREAD_ID=0199a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b "$@" ;;
  gemini-cli) env GEMINI_CLI=1 "$@" ;;
esac < /dev/null; }
wired() { case "$1" in
  claude-code) grep -qs cicada "$HOME/.claude.json" && grep -qs cicada "$HOME/.claude/settings.json" ;;
  codex) grep -qs cicada "$HOME/.codex/config.toml" && grep -qs cicada "$HOME/.codex/hooks.json" ;;
  gemini-cli) grep -qs cicada "$HOME/.gemini/settings.json" ;;
esac; }

# 2. and 3. each agent in turn: shown first, then itself alone
done_agents=""
for agent in claude-code codex gemini-cli; do
  as "$agent" "$CLI" connect > "$OUT/$agent-shown.txt" 2>&1 || fail "$agent: connect exited $?"
  grep -q "Nothing has changed yet" "$OUT/$agent-shown.txt" || fail "$agent: connect did not ask first"
  wired "$agent" && fail "$agent was connected before a yes"
  as "$agent" "$CLI" connect --yes > "$OUT/$agent-yes.txt" 2>&1 || fail "$agent: connect --yes exited $?"
  wired "$agent" || fail "$agent is not connected"
  grep -q "$agent is connected to Cicada" "$OUT/$agent-yes.txt" || fail "$agent: Cicada could not confirm it"
  grep -q "Left for the person" "$OUT/$agent-yes.txt" || fail "$agent: not told what is left"
  done_agents="$done_agents $agent"
  for other in claude-code codex gemini-cli; do
    case " $done_agents " in *" $other "*) ;; *) wired "$other" && fail "$agent also connected $other" ;; esac
  done
  pass "$agent connected itself, after a yes, and no other"
done
sed 's/^/    /' "$OUT/claude-code-yes.txt"
grep -q '"made_by": "claude-code"' "$HOME/.cicada/setup.json" || fail "setup.json does not name the first agent"
pass "the memory says which agent set it up, once"

# 4. the limits
if as claude-code "$CLI" connect --agent codex --yes > "$OUT/other.txt" 2>&1; then fail "claude-code connected codex"; fi
if as claude-code "$CLI" setup > "$OUT/setup.txt" 2>&1; then fail "cicada setup ran from an agent's shell"; fi
pass "another agent, and cicada setup, are refused"
token="$(cat "$HOME/.cicada/api_token")"
if grep -qF -e "$token" "$OUT"/*.txt; then echo "FAIL a token was printed" >&2; exit 1; fi
pass "no token was printed"
