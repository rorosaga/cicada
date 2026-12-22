#!/usr/bin/env bash
#
# Cicada health check. Each check is independent and prints a ✓/✗ line; the
# script never crashes on a failing check (set -e is intentionally NOT used).
# Exit code = number of failed checks (0 = all healthy).
#
# Override env vars (default to real locations):
#   CICADA_MEMORY_PATH   memory dir          (default: ~/cicada/memory)
#   CICADA_REPO          repo root           (default: parent of scripts/)
#   CLAUDE_CLI           claude binary name  (default: claude)
#   CICADA_PORT          backend port        (default: 8000)
#   CLAUDE_SETTINGS      Claude Code settings (default: ~/.claude/settings.json); its
#                        enabledPlugins["cicada@cicada"] says whether the plugin is Claude Code's door

REPO="${CICADA_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
MEMORY_PATH="${CICADA_MEMORY_PATH:-$HOME/cicada/memory}"
CLAUDE_CLI="${CLAUDE_CLI:-claude}"
PORT="${CICADA_PORT:-8000}"
VENV_PY="$REPO/api/.venv/bin/python"
TOKEN_FILE="${CICADA_HOME:-$HOME/.cicada}/api_token"
CLAUDE_SETTINGS="${CLAUDE_SETTINGS:-$HOME/.claude/settings.json}"
# Claude Code's door (owner 2026-10-19): the Cicada plugin when the person enabled it, else install.sh's hooks and MCP
# entry. Never both — each hook would fire twice and every tool would be listed twice. The registry is stdlib.
REG_PY="$VENV_PY"; [ -x "$REG_PY" ] || REG_PY="$(command -v python3 || true)"
# "on" only when enabled, installed and able to run a Cicada; "broken" when enabled but it would run nothing.
PLUGIN_LINE=""
[ -n "$REG_PY" ] && PLUGIN_LINE="$("$REG_PY" -B "$REPO/api/hooks/registry.py" plugin --settings "$CLAUDE_SETTINGS" \
  --cicada-home "${CICADA_HOME:-$HOME/.cicada}" 2>/dev/null)"
PLUGIN_ON=0
case "$PLUGIN_LINE" in on:*) PLUGIN_ON=1 ;; esac

FAILURES=0

pass() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✗\033[0m %s\n' "$1"; FAILURES=$((FAILURES + 1)); }
note() { printf '    \033[2m%s\033[0m\n' "$1"; }

printf '\033[1mCicada doctor\033[0m\n'
echo "  repo:   $REPO"
echo "  memory: $MEMORY_PATH"
if [ "$PLUGIN_ON" -eq 1 ]; then
  echo "  claude: the Cicada plugin (cicada@cicada)"
elif [ "${PLUGIN_LINE%%:*}" = "broken" ]; then
  echo "  claude: install.sh's hooks and MCP entry (the Cicada plugin is enabled but can't run)"
else
  echo "  claude: install.sh's hooks and MCP entry"
fi
echo

# 1. Backend /healthz reachable (+ embeddingMode shown). Its details (mode, model, index) answer only a caller
#    holding the token (owner decision 3, 2026-10-16), so doctor sends this machine's own — as a header read from the
#    file by curl itself, never on a command line another user could list.
TOKEN_FILE="${CICADA_HOME:-$HOME/.cicada}/api_token"
if [ -n "${CICADA_API_TOKEN:-}" ]; then
  HEALTH_JSON=$(printf 'Authorization: Bearer %s\n' "$CICADA_API_TOKEN" | curl -fsS -H @- "http://127.0.0.1:$PORT/healthz" 2>/dev/null || true)
elif [ -r "$TOKEN_FILE" ]; then
  HEALTH_JSON=$(printf 'Authorization: Bearer %s\n' "$(tr -d '[:space:]' < "$TOKEN_FILE")" | curl -fsS -H @- "http://127.0.0.1:$PORT/healthz" 2>/dev/null || true)
else
  HEALTH_JSON=$(curl -fsS "http://127.0.0.1:$PORT/healthz" 2>/dev/null || true)
fi
if [ -n "$HEALTH_JSON" ] && printf '%s' "$HEALTH_JSON" | grep -q '"status"'; then
  MODE=$(printf '%s' "$HEALTH_JSON" | sed -n 's/.*"embeddingMode":"\([^"]*\)".*/\1/p')
  pass "Backend /healthz reachable on :$PORT (embeddingMode=${MODE:-unknown})"
else
  fail "Backend /healthz not reachable on :$PORT"
  note "start it: ./install.sh  (or check logs/backend.err.log)"
fi

# 1a. Search embeddings: the active bank's model and, when its embedder last failed, why
#     (/healthz carries an enum, never a message; the sentences mirror api/services/embedding_health.py).
if [ -n "$HEALTH_JSON" ]; then
  EMB_MODEL=$(printf '%s' "$HEALTH_JSON" | sed -n 's/.*"embeddingModel": *"\([^"]*\)".*/\1/p')
  EMB_PROBLEM=$(printf '%s' "$HEALTH_JSON" | sed -n 's/.*"embeddingProblem": *"\([^"]*\)".*/\1/p')
  case "$EMB_PROBLEM" in
    "") pass "Search embeddings working (${EMB_MODEL:-model not recorded yet})" ;;
    credits) fail "Search embeddings failing: the embedding service says the account is out of credits"
             note "add credits, or set CICADA_EMBEDDING_MODE=local and run 'make embedding-model'" ;;
    rate_limited) fail "Search embeddings failing: the embedding service is limiting requests"
                  note "the next Sleep retries; search matches words only until then" ;;
    auth) fail "Search embeddings failing: the embedding service didn't accept the key"
          note "check the key in api/.env, or set CICADA_EMBEDDING_MODE=local and run 'make embedding-model'" ;;
    unreachable|unavailable) fail "Search embeddings failing: the embedding service couldn't be reached"
                             note "the next Sleep retries; search matches words only until then" ;;
    model_missing) fail "Search embeddings failing: the search model isn't installed"
                   note "run 'make embedding-model'" ;;
    *) fail "Search embeddings failing ($EMB_PROBLEM)" ;;
  esac
fi

# 1b. Bearer-token auth: /status must accept the token in $CICADA_HOME/api_token.
if [ -r "$TOKEN_FILE" ]; then
  if curl -fsS -H "Authorization: Bearer $(cat "$TOKEN_FILE")" "http://127.0.0.1:$PORT/status" >/dev/null 2>&1; then
    pass "API auth: token accepted"
  else
    fail "API auth: /status rejected the token in $TOKEN_FILE"
  fi
else
  fail "API auth: no token file yet at $TOKEN_FILE"
  note "start the backend once to generate it: ./install.sh"
fi

# 2. Memory dir exists.
if [ -d "$MEMORY_PATH" ]; then
  pass "Memory directory exists"
else
  fail "Memory directory missing: $MEMORY_PATH"
  note "run ./install.sh to create it"
fi

# 3. Memory dir is a git repo.
if git -C "$MEMORY_PATH" rev-parse --git-dir >/dev/null 2>&1; then
  pass "Memory dir is a git repo"
else
  fail "Memory dir is not a git repo"
  note "run ./install.sh to git init it"
fi

# 4. _index.md present (hub-tier entry point).
if [ -f "$MEMORY_PATH/_index.md" ]; then
  pass "_index.md present (hub-tier entry point)"
else
  fail "_index.md missing"
  note "run a sleep cycle (POST /sleep/trigger) to regenerate the hub tier"
fi

# 5. Vector index present: sqlite-vec's vector_index.db (G19: LEANN's leann/*.meta.json sidecars are only on old
#    banks, so the old check failed on every install made after LEANN went).
if [ -f "$MEMORY_PATH/vector_index.db" ] || ls "$MEMORY_PATH"/leann/*.meta.json >/dev/null 2>&1; then
  pass "Vector index present"
else
  fail "No vector index found"
  note "run a sleep cycle or 'make rebuild-episodes MEMORY=$MEMORY_PATH' to build the index"
fi

# 6. MCP registered (tolerate CLI absence). With the plugin on, the plugin carries the server: a user-scope 'cicada'
#    entry beside it lists every tool twice. An enabled plugin that would run nothing is a failure of its own, and
#    install.sh's entries are checked as before.
if [ "${PLUGIN_LINE%%:*}" = "broken" ]; then
  fail "The Cicada plugin is enabled but ${PLUGIN_LINE#broken: }"
  note "/plugin install cicada@cicada, set its cicada_repo to $REPO (or open the Cicada app once), then ./install.sh"
fi
if [ "$PLUGIN_ON" -eq 1 ]; then
  if command -v "$CLAUDE_CLI" >/dev/null 2>&1 && "$CLAUDE_CLI" mcp list 2>/dev/null | grep -q '^cicada\b'; then
    fail "MCP server 'cicada' is registered twice: by the plugin and as a user-scope entry"
    note "run ./install.sh (it removes the older entry) or: $CLAUDE_CLI mcp remove cicada -s user"
  else
    pass "MCP server comes from Claude Code's Cicada plugin"
  fi
  pass "The plugin runs ${PLUGIN_LINE#on: }"
elif command -v "$CLAUDE_CLI" >/dev/null 2>&1; then
  if "$CLAUDE_CLI" mcp list 2>/dev/null | grep -q 'cicada'; then
    pass "MCP server 'cicada' registered"
  else
    fail "MCP server 'cicada' not registered"
    note "run ./install.sh to register it"
  fi
else
  pass "claude CLI absent — skipping MCP check (not a failure)"
fi

# 7. venv imports api.main.
if [ -x "$VENV_PY" ] && "$VENV_PY" -c "import api.main" >/dev/null 2>&1; then
  pass "api venv imports api.main"
else
  fail "api venv cannot import api.main"
  note "run ./install.sh (uv sync) from the repo"
fi

# 8. The background service: the launchd agent on a Mac, the systemd user unit on Linux (G181 headless).
if [ "$(uname -s)" = "Linux" ]; then
  if systemctl --user is-active --quiet cicada-backend.service 2>/dev/null; then
    pass "systemd backend service active (cicada-backend.service)"
  else
    fail "systemd backend service not active"
    note "run ./install.sh (or scripts/install-backend-service.sh); logs: journalctl --user -u cicada-backend.service"
  fi
elif launchctl print "gui/$(id -u)/com.cicada.backend" >/dev/null 2>&1; then
  pass "launchd backend agent loaded"
else
  fail "launchd backend agent not loaded"
  note "run ./install.sh to bootstrap it (or use the dev BackendProcess path)"
fi

# 9. A Sleep engine resolves to something real.
# Fix round 1, L1: when the backend itself never answered, check 1 already
# reported the real cause — an empty $CONN_JSON from a dead backend must not
# also print "no connection is live" (a Plans & keys / claude-auth remedy
# that has nothing to do with a backend that isn't running).
if [ -z "$HEALTH_JSON" ]; then
  fail "Sleep engine: can't check — backend is unreachable (see check 1 above)"
else
  CONN_JSON=""
  if [ -r "$TOKEN_FILE" ]; then
    CONN_JSON=$(curl -fsS -H "Authorization: Bearer $(cat "$TOKEN_FILE")" \
                     "http://127.0.0.1:$PORT/connections" 2>/dev/null || true)
  fi
  if printf '%s' "$CONN_JSON" | grep -q '"connected":true'; then
    pass "Sleep engine: at least one connection is live"
  else
    fail "Sleep engine: no connection is live — Sleep has nothing to run on"
    note "open Settings → Sleep, or run: claude auth login"
  fi
fi

# 10. `claude -p` still authenticates with OAuth, not an API key.
#     The announced flip of `-p` to bare-by-default would silently break the
#     agent rung: --bare forces ANTHROPIC_API_KEY and never reads OAuth.
#
#     Fix round 1, M4: this is a REAL `claude -p` call — it spends a
#     fraction of a cent of plan quota, and network trouble could otherwise
#     hang it indefinitely. Opt-in only (CICADA_DOCTOR_PROBE=1), so a plain
#     `bash scripts/doctor.sh` (CI, a casual run) never spends anything or
#     blocks; and bounded by a portable background-watcher timeout — macOS
#     ships neither GNU `timeout` nor `gtimeout` by default, so this can't
#     rely on either.
if [ "${CICADA_DOCTOR_PROBE:-0}" != "1" ]; then
  pass "claude -p OAuth probe skipped (set CICADA_DOCTOR_PROBE=1 to run it — spends a fraction of a cent of plan quota)"
elif command -v "$CLAUDE_CLI" >/dev/null 2>&1; then
  PROBE_OUT=$(mktemp)
  ( env -u ANTHROPIC_API_KEY "$CLAUDE_CLI" -p --output-format json --safe-mode \
        --strict-mcp-config --tools "" --no-session-persistence \
        --system-prompt 'Reply with the single word ok.' <<< 'ok' >"$PROBE_OUT" 2>/dev/null ) &
  PROBE_PID=$!
  ( sleep 20; kill -TERM "$PROBE_PID" 2>/dev/null ) &
  WATCHER_PID=$!
  wait "$PROBE_PID" 2>/dev/null
  kill "$WATCHER_PID" 2>/dev/null; wait "$WATCHER_PID" 2>/dev/null
  PROBE=$(cat "$PROBE_OUT" 2>/dev/null)
  rm -f "$PROBE_OUT"
  if printf '%s' "$PROBE" | grep -q '"is_error":false'; then
    pass "claude -p works on OAuth with no API key (agent rung is viable)"
  else
    fail "claude -p did not succeed without ANTHROPIC_API_KEY (or timed out after 20s)"
    note "check 'claude auth status --json' shows loggedIn + authMethod claude.ai"
    note "if -p has flipped to bare-by-default, the agent rung needs the OAuth flag"
  fi
else
  pass "claude CLI absent — skipping the agent-rung probe (not a failure)"
fi

# 11. No stray ANTHROPIC_API_KEY diverting a plan call to metered billing.
if [ -n "${ANTHROPIC_API_KEY:-}" ]; then
  fail "ANTHROPIC_API_KEY is set in this environment"
  note "claude would bill the API key instead of your plan; unset it (Cicada's own"
  note "subprocesses scrub it, but a shell export still misleads anything you run by hand)"
else
  pass "No ANTHROPIC_API_KEY in the environment"
fi

# 12. Session-capture hook registered (G105). `install.sh` registers it under
#     hooks.Stop; a moved repo shows as "stale" (exit 2) and is fixed by
#     re-running ./install.sh. Doctor is the loop-until-green target (G76).
HOOK_CMD=$(printf '"%s" "%s" --harness claude-code' "$VENV_PY" "$REPO/api/hooks/capture.py")
RECALL_CMD=$(printf '"%s" "%s" --harness claude-code' "$VENV_PY" "$REPO/api/hooks/recall.py")
if [ "$PLUGIN_ON" -eq 1 ]; then
  # 12–13 with the plugin: its own hooks capture and recall, so any Cicada entry left in the settings file fires twice.
  LEFT=""
  for pair in "Stop:$HOOK_CMD" "PreCompact:$HOOK_CMD" "SessionEnd:$HOOK_CMD" \
              "SessionStart:$RECALL_CMD" "UserPromptSubmit:$RECALL_CMD" \
              "Interrupt:$RECALL_CMD" "StopFailure:$RECALL_CMD" "PostToolBatch:$RECALL_CMD"; do
    ev="${pair%%:*}"; cmd="${pair#*:}"
    "$REG_PY" -B "$REPO/api/hooks/registry.py" status --settings "$CLAUDE_SETTINGS" --event "$ev" --command "$cmd" \
      >/dev/null 2>&1; rc=$?
    { [ "$rc" -eq 0 ] || [ "$rc" -eq 2 ]; } && LEFT="$LEFT $ev"
  done
  if [ -z "$LEFT" ]; then
    pass "Claude Code's capture and recall hooks come from its Cicada plugin"
  else
    fail "Cicada's hooks are in both the plugin and $CLAUDE_SETTINGS ($LEFT ) — each fires twice"
    note "run ./install.sh: with the plugin on it removes its older entries from the settings file"
  fi
elif [ -x "$VENV_PY" ] && "$VENV_PY" "$REPO/api/hooks/registry.py" status \
      --settings "$CLAUDE_SETTINGS" --event Stop --command "$HOOK_CMD" >/dev/null 2>&1; then
  pass "Session-capture Stop hook registered in $CLAUDE_SETTINGS"
else
  fail "Session-capture Stop hook not registered (or stale) in $CLAUDE_SETTINGS"
  note "run ./install.sh to register it — sessions are not captured until then"
fi

# 12b. The capture flush (G110 gate A): the same command under PreCompact and SessionEnd. Stop alone
#     decides whether sessions are captured, so absent (an install from before the flush) passes with a
#     note; half-registered or stale is a failure, like the Stop hook's.
F1=1; F2=1
if [ "$PLUGIN_ON" -eq 1 ]; then
  :
elif [ -x "$VENV_PY" ]; then
  "$VENV_PY" "$REPO/api/hooks/registry.py" status --settings "$CLAUDE_SETTINGS" --event PreCompact \
    --command "$HOOK_CMD" >/dev/null 2>&1 && F1=0 || F1=$?
  "$VENV_PY" "$REPO/api/hooks/registry.py" status --settings "$CLAUDE_SETTINGS" --event SessionEnd \
    --command "$HOOK_CMD" >/dev/null 2>&1 && F2=0 || F2=$?
fi
if [ "$PLUGIN_ON" -eq 1 ]; then
  :
elif [ "$F1" -eq 0 ] && [ "$F2" -eq 0 ]; then
  pass "Capture flush registered in $CLAUDE_SETTINGS (PreCompact, SessionEnd)"
elif [ "$F1" -eq 1 ] && [ "$F2" -eq 1 ]; then
  pass "Capture flush not registered — the Stop hook still captures every reply"
  note "re-run ./install.sh to also save a turn interrupted before /compact, /clear or quitting"
else
  fail "Capture flush half-registered or stale in $CLAUDE_SETTINGS"
  note "run ./install.sh to fix it"
fi

# 13. Implicit recall hooks (G149). Registered by install.sh unless CICADA_RECALL=off, and turned
#     on or off on the Agents page. Absent is a choice, not a failure; half-registered or stale
#     (a moved repo) is a failure, like the Stop hook's.
S1=1; S2=1
if [ "$PLUGIN_ON" -eq 1 ]; then
  :
elif [ -x "$VENV_PY" ]; then
  "$VENV_PY" "$REPO/api/hooks/registry.py" status --settings "$CLAUDE_SETTINGS" --event SessionStart \
    --command "$RECALL_CMD" >/dev/null 2>&1 && S1=0 || S1=$?
  "$VENV_PY" "$REPO/api/hooks/registry.py" status --settings "$CLAUDE_SETTINGS" --event UserPromptSubmit \
    --command "$RECALL_CMD" >/dev/null 2>&1 && S2=0 || S2=$?
fi
if [ "$PLUGIN_ON" -eq 1 ]; then
  :
elif [ "$S1" -eq 0 ] && [ "$S2" -eq 0 ]; then
  pass "Recall hooks registered in $CLAUDE_SETTINGS (Claude Code remembers automatically)"
elif [ "$S1" -eq 1 ] && [ "$S2" -eq 1 ]; then
  pass "Recall hooks are off for Claude Code"
  note "the Agents page → Remembers automatically turns them on"
else
  fail "Recall hooks half-registered or stale in $CLAUDE_SETTINGS"
  note "run ./install.sh (or the Agents page → Update) to fix them"
fi

# Local Cursor startup and chat capture are independent of MCP connectivity and of each other.
if [ -d "$HOME/.cursor" ] && [ -x "$VENV_PY" ]; then
  CURSOR_STATE=0
  "$VENV_PY" "$REPO/api/hooks/cursor_registry.py" status --settings "${CURSOR_HOOKS:-$HOME/.cursor/hooks.json}" \
    >/dev/null 2>&1 || CURSOR_STATE=$?
  if [ "$CURSOR_STATE" -eq 0 ]; then
    pass "Cursor sessionStart hook configured (installed delivery unverified)"
  elif [ "$CURSOR_STATE" -eq 1 ]; then
    pass "Cursor startup hook off — the Agents page turns it on"
  else
    fail "Cursor startup hook stale or invalid — repair hooks.json or use the Agents page → Update"
  fi
  CURSOR_SAVE=0
  "$VENV_PY" "$REPO/api/hooks/cursor_registry.py" status --hook capture \
    --settings "${CURSOR_HOOKS:-$HOME/.cursor/hooks.json}" >/dev/null 2>&1 || CURSOR_SAVE=$?
  if [ "$CURSOR_SAVE" -eq 0 ]; then
    pass "Cursor chat capture configured (installed delivery unverified; see capture.log)"
  elif [ "$CURSOR_SAVE" -eq 1 ]; then
    pass "Cursor chat capture off — the Agents page → Cursor turns it on"
  else
    fail "Cursor capture hooks stale or invalid — repair hooks.json or use the Agents page"
  fi
  note "Cursor MCP connectivity is separate from both hooks"
fi

echo
if [ "$FAILURES" -eq 0 ]; then
  printf '\033[32m%s\033[0m\n' "All checks passed."
else
  printf '\033[31m%s\033[0m\n' "$FAILURES check(s) failed."
fi
exit "$FAILURES"
