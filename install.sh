#!/usr/bin/env bash
#
# Cicada plug-and-play installer.
#
# One idempotent script: every step state-checks before acting, so it is safe
# to re-run. It provisions the memory tree, syncs the Python venv, scaffolds
# api/.env (filling only missing keys — never clobbering), registers the MCP
# server, and bootstraps a launchd backend that keeps uvicorn alive.
#
# Usage:
#   ./install.sh                 full install (prompts for optional API keys)
#   ./install.sh --dry-run       print every action without executing
#   ./install.sh --skill         also copy SKILL.md to ~/.claude/skills/cicada/
#   ./install.sh --cli           also link ~/.local/bin/cicada to scripts/cicada (G180)
#   ./install.sh --uninstall     unload+remove launchd + MCP entry (keeps memory)
#   On Linux (a headless server, G181) the background service is a systemd user unit
#   (scripts/install-backend-service.sh) instead of the launchd agent; everything else is the same.
#   Every full install also registers the G105 session-capture hook under
#   hooks.Stop in ~/.claude/settings.json (and ~/.codex/hooks.json when the
#   codex CLI is present) — merged in, never clobbering other hooks; re-run
#   after moving the repo. --uninstall removes it.
#   It also registers the G149 recall hooks (hooks.SessionStart + hooks.UserPromptSubmit →
#   api/hooks/recall.py) the same way; CICADA_RECALL=off skips them, and the G244 source-edit hook
#   (hooks.PostToolUse on Claude Code's file tools → api/hooks/source_edit.py).
#   Claude Code's door is the Cicada plugin when it is enabled, installed and able to run a
#   Cicada (owner 2026-10-19; `registry.py plugin`): it carries the MCP server, the skill and
#   every Claude Code hook, so this script registers none of them for Claude Code and removes
#   the ones it registered before (no double fire). An enabled plugin that cannot run keeps
#   this script's entries, with a warning naming the fix (never zero doors). Codex, Cursor,
#   the venv, the backend and the memory folder stay this script's either way.
#   Google Antigravity (when its `agy` command is present) gets one Antigravity plugin carrying the
#   MCP server, the skill, the capture hook and (unless CICADA_RECALL=off) the recall hooks, built
#   under $CICADA_HOME and installed by `agy plugin install` (api/hooks/antigravity_plugin.py).
#
# Test/override env vars (default to real locations):
#   CICADA_MEMORY_PATH   memory dir            (default: ~/cicada/memory)
#   CICADA_REPO          repo root             (default: script dir)
#   LAUNCH_AGENTS_DIR    LaunchAgents dir      (default: ~/Library/LaunchAgents)
#   CLAUDE_SKILLS_DIR    skills dir            (default: ~/.claude/skills)
#   CLAUDE_CLI           claude binary name    (default: claude)
#   CLAUDE_SETTINGS      Claude Code settings  (default: ~/.claude/settings.json)
#   CODEX_HOOKS          Codex hooks file      (default: ~/.codex/hooks.json)
#   CICADA_RECALL        off = don't register the recall hooks (G149)
#
set -euo pipefail

# ---------- paths & flags ----------

REPO="${CICADA_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
MEMORY_PATH="${CICADA_MEMORY_PATH:-$HOME/cicada/memory}"
LAUNCH_AGENTS_DIR="${LAUNCH_AGENTS_DIR:-$HOME/Library/LaunchAgents}"
CLAUDE_SKILLS_DIR="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"
CLAUDE_CLI="${CLAUDE_CLI:-claude}"
CLAUDE_SETTINGS="${CLAUDE_SETTINGS:-$HOME/.claude/settings.json}"
CODEX_HOOKS="${CODEX_HOOKS:-$HOME/.codex/hooks.json}"
CODEX_AGENTS_MD="$(dirname "$CODEX_HOOKS")/AGENTS.md"
CURSOR_HOOKS="${CURSOR_HOOKS:-$HOME/.cursor/hooks.json}"

API_DIR="$REPO/api"
VENV="$API_DIR/.venv"
VENV_PY="$VENV/bin/python"
# NOTE: the plist (scripts/install-backend-agent.sh) runs `$VENV_PY -m uvicorn`,
# never $VENV/bin/uvicorn. A venv console script hardcodes its interpreter path
# in the shebang, so moving the repo silently breaks it (launchd then fails
# with EX_CONFIG and an empty log). `python -m` resolves through the venv
# symlink and survives a move.
ENV_FILE="$API_DIR/.env"
ENV_EXAMPLE="$API_DIR/.env.example"
MCP_SERVER="$REPO/mcp/server.py"
HOOK_SCRIPT="$REPO/api/hooks/capture.py"
HOOKS_REGISTRY="$REPO/api/hooks/registry.py"
CURSOR_REGISTRY="$REPO/api/hooks/cursor_registry.py"
ANTIGRAVITY_PLUGIN="$REPO/api/hooks/antigravity_plugin.py"
# The registered command, quoted per path so a space in $HOME survives the
# harness's `sh -c`. One function so install, uninstall and doctor agree.
hook_command() { printf '"%s" "%s" --harness %s' "$VENV_PY" "$HOOK_SCRIPT" "$1"; }
RECALL_SCRIPT="$REPO/api/hooks/recall.py"
# G149: the recall hook's command — `agent_wiring.recall_hook_command`, character for character.
recall_command() { printf '"%s" "%s" --harness %s' "$VENV_PY" "$RECALL_SCRIPT" "$1"; }
# G244: the PostToolUse hook that records an agent's edit of a watched source file (Claude Code's file tools).
SOURCE_EDIT_SCRIPT="$REPO/api/hooks/source_edit.py"
SOURCE_EDIT_MATCHER='Edit|Write|MultiEdit|NotebookEdit'
source_edit_command() { printf '"%s" "%s" --harness %s' "$VENV_PY" "$SOURCE_EDIT_SCRIPT" "$1"; }
# The Claude Code plugin (owner 2026-10-19): `registry.py plugin` prints "<state>: <detail>" — on (enabled, installed
# and able to run a Cicada: Claude Code's door, and this script registers no Claude Code hook or MCP entry), off, or
# broken (enabled but it would run nothing: this script's entries stay). Read-only (-B: not even a bytecode cache); the
# registry is stdlib, so python3 serves before the venv exists.
reg_py() { if [ -x "$VENV_PY" ]; then printf '%s' "$VENV_PY"; else command -v python3 || true; fi; }
claude_plugin_state() {
  local py; py="$(reg_py)"
  [ -n "$py" ] || { echo "off: "; return; }
  "$py" -B "$HOOKS_REGISTRY" plugin --settings "$CLAUDE_SETTINGS" --cicada-home "${CICADA_HOME:-$HOME/.cicada}" \
    2>/dev/null || true
}
PLIST_LABEL="com.cicada.backend"
PLIST_PATH="$LAUNCH_AGENTS_DIR/$PLIST_LABEL.plist"
PORT=8000
# G181: Linux gets the systemd user unit; a Mac keeps launchd. SYSTEMD_USER_DIR is the test override.
OS_NAME="$(uname -s)"
SERVICE_UNIT="${SYSTEMD_USER_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user}/cicada-backend.service"

DRY_RUN=0
DO_SKILL=0
DO_CLI=0
DO_UNINSTALL=0

for arg in "$@"; do
  case "$arg" in
    --dry-run)   DRY_RUN=1 ;;
    --skill)     DO_SKILL=1 ;;
    --cli)       DO_CLI=1 ;;
    --uninstall) DO_UNINSTALL=1 ;;
    -h|--help)
      sed -n '3,39p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *) echo "Unknown flag: $arg (try --help)" >&2; exit 2 ;;
  esac
done

# ---------- output helpers ----------

ok()   { printf '  \033[32m✓\033[0m %s\n' "$1"; }
step() { printf '  \033[36m→\033[0m %s\n' "$1"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }
err()  { printf '  \033[31m✗\033[0m %s\n' "$1" >&2; }
hdr()  { printf '\n\033[1m%s\033[0m\n' "$1"; }

# Run a command, or just print it when --dry-run.
run() {
  if [ "$DRY_RUN" -eq 1 ]; then
    printf '  \033[2m$ %s\033[0m\n' "$*"
  else
    "$@"
  fi
}

# True if a Cicada backend already answers /healthz on $PORT.
backend_healthy() {
  curl -fsS "http://127.0.0.1:$PORT/healthz" 2>/dev/null | grep -q '"status"'
}

# G181 phase 3: a machine whose memory lives on a server (CICADA_API_BASE, or the app's $CICADA_HOME/api_base) runs no
# backend of its own and holds no memory folder — its hooks, MCP and `cicada` already talk to the server (the same rule
# as hook_client.raw_base). Decided once, here, so step 3 (the folder), step 4/5 (its path) and step 6 agree.
CLIENT_OF=""
if [ -n "$(printf '%s' "${CICADA_API_BASE:-}" | tr -d '[:space:]')" ]; then
  CLIENT_OF="CICADA_API_BASE"
elif [ -s "${CICADA_HOME:-$HOME/.cicada}/api_base" ] \
    && [ -n "$(tr -d '[:space:]' < "${CICADA_HOME:-$HOME/.cicada}/api_base" 2>/dev/null)" ]; then
  CLIENT_OF="${CICADA_HOME:-$HOME/.cicada}/api_base"
fi

# The check to run next: `make doctor` from a checkout that has make and its Makefile; the script itself elsewhere
# (a minimal Linux server has no make, and a Homebrew keg has no Makefile).
doctor_hint() {
  if command -v make >/dev/null 2>&1 && [ -f "$REPO/Makefile" ]; then
    printf "make -C '%s' doctor" "$REPO"
  else
    printf "bash '%s/scripts/doctor.sh'" "$REPO"
  fi
}

# ============================================================
# Uninstall path
# ============================================================
if [ "$DO_UNINSTALL" -eq 1 ]; then
  hdr "Uninstalling Cicada (memory dir is never touched)"

  if [ "$OS_NAME" = "Linux" ]; then
    step "Removing the systemd backend service"
    if [ "$DRY_RUN" -eq 1 ]; then
      CICADA_REPO="$REPO" bash "$REPO/scripts/install-backend-service.sh" --uninstall --dry-run
    else
      CICADA_REPO="$REPO" bash "$REPO/scripts/install-backend-service.sh" --uninstall || true
    fi
    ok "Backend service removed (if it existed)"
  elif [ -f "$PLIST_PATH" ]; then
    step "Unloading launchd agent $PLIST_LABEL"
    run launchctl bootout "gui/$(id -u)/$PLIST_LABEL" 2>/dev/null || true
    run rm -f "$PLIST_PATH"
    ok "Removed $PLIST_PATH"
  else
    ok "No launchd plist to remove"
  fi

  if command -v "$CLAUDE_CLI" >/dev/null 2>&1; then
    step "Removing MCP registration 'cicada'"
    run "$CLAUDE_CLI" mcp remove cicada 2>/dev/null || true
    ok "MCP entry removed (if it existed)"
  else
    warn "claude CLI not found — remove the 'cicada' MCP entry manually"
  fi

  if [ -x "$VENV_PY" ]; then
    step "Removing the session-capture, recall and source-edit hooks"
    run "$VENV_PY" "$HOOKS_REGISTRY" uninstall --settings "$CLAUDE_SETTINGS" || true
    [ -f "$CODEX_HOOKS" ] && { run "$VENV_PY" "$HOOKS_REGISTRY" uninstall --settings "$CODEX_HOOKS" || true; }
    [ -f "$CODEX_AGENTS_MD" ] && { run "$VENV_PY" "$HOOKS_REGISTRY" agents-md-uninstall --settings "$CODEX_AGENTS_MD" || true; }
    [ -f "$CURSOR_HOOKS" ] && { run "$VENV_PY" "$CURSOR_REGISTRY" uninstall --settings "$CURSOR_HOOKS" || true; }
    command -v agy >/dev/null 2>&1 && { run "$VENV_PY" "$ANTIGRAVITY_PLUGIN" uninstall || true; }
    ok "Capture, recall and source-edit hooks removed (if they existed)"
  else
    warn "venv missing — remove the api/hooks/capture.py and api/hooks/recall.py entries from $CLAUDE_SETTINGS by hand"
  fi
  case "$(claude_plugin_state)" in
    off:*) ;;
    *) warn "Claude Code's Cicada plugin is still enabled — remove it there: /plugin uninstall cicada@cicada" ;;
  esac

  if [ -n "$CLIENT_OF" ] && [ ! -d "$MEMORY_PATH" ]; then
    ok "No memory folder on this machine — the memory lives on the server ($CLIENT_OF)"
  else
    ok "Memory dir left intact: $MEMORY_PATH"
  fi
  hdr "Uninstall complete."
  exit 0
fi

# ============================================================
# Install path
# ============================================================
hdr "Installing Cicada"
[ "$DRY_RUN" -eq 1 ] && warn "DRY RUN — no changes will be made"
echo "  repo:   $REPO"
if [ -n "$CLIENT_OF" ]; then
  echo "  memory: on the server ($CLIENT_OF)"
else
  echo "  memory: $MEMORY_PATH"
fi

# --- 1. Preflight: required tools ---
hdr "1. Preflight"
missing=0
if command -v uv >/dev/null 2>&1; then
  ok "uv present ($(command -v uv))"
elif [ -x "$VENV_PY" ]; then
  ok "no uv needed: the Python environment is already here ($VENV)"   # a release bundle's (headless-install.sh)
else
  err "uv not found — install with: curl -LsSf https://astral.sh/uv/install.sh | sh"
  missing=1
fi
if command -v git >/dev/null 2>&1; then
  ok "git present"
else
  err "git not found"
  missing=1
fi
if [ "$missing" -eq 1 ]; then
  err "Missing prerequisites — aborting."
  exit 2
fi

# --- 2. Python venv (uv sync) ---
hdr "2. Python environment"
if [ -x "$VENV_PY" ]; then
  ok "venv present ($VENV)"
else
  step "Creating venv via uv sync"
  run sh -c "cd '$API_DIR' && uv sync"
  if [ "$DRY_RUN" -eq 0 ] && [ ! -x "$VENV_PY" ]; then
    err "uv sync did not produce $VENV_PY"
    exit 1
  fi
  ok "venv ready"
fi

# --- 2b. On-device embedding model ---
# The release app's own small model (pins in scripts/release/inputs.env, each file
# sha256-checked) into ${CICADA_HOME:-~/.cicada}/models, where the backend finds it.
hdr "2b. Search model"
if [ -f "${CICADA_HOME:-$HOME/.cicada}/models/multilingual-e5-small/cicada-model.json" ]; then
  ok "search model present"
else
  step "Fetching the on-device search model (~130 MB, once)"
  if run bash "$REPO/scripts/fetch-embedding-model.sh"; then
    ok "search model ready"
  else
    warn "Could not fetch the search model — search will match words only until 'make embedding-model' succeeds"
  fi
fi
# EmbeddingGemma 2 on the Neural Engine (owner 2026-10-09) where this Mac runs it: macOS 15+ on Apple silicon.
# Pinned and sha256-checked (api/data/embeddinggemma-2.lock.json); ~585 MB and a ~90 s first load, once. Without
# it the small model above answers; 'make embedding-model-gemma2' retries.
MACOS_MAJOR="$(sw_vers -productVersion 2>/dev/null | cut -d. -f1 || true)"  # no sw_vers on Linux (G181)
if [ "$(uname -m)" = "arm64" ] && [ "${MACOS_MAJOR:-0}" -ge 15 ] 2>/dev/null; then
  if [ -f "${CICADA_HOME:-$HOME/.cicada}/models/embeddinggemma-2/cicada-model.json" ]; then
    ok "Neural Engine search model present"
  else
    step "Fetching the Neural Engine search model (~585 MB, once; then ~90 s to get it ready)"
    if run sh -c "cd '$REPO' && '$VENV_PY' -m api.services.model_fetch"; then
      ok "Neural Engine search model ready"
    else
      warn "Could not fetch the Neural Engine search model — search keeps the small model until 'make embedding-model-gemma2' succeeds"
    fi
  fi
fi

# --- 2c. Cicada's tailnet node (ruling 51g) ---
# Built from tailnet/ when Go is here; nothing starts until the person clicks Connect in Settings > Devices.
hdr "2c. Tailnet node"
if [ -x "$REPO/tailnet/bin/cicada-tailnet" ] && [ ! -f "$REPO/tailnet/go.mod" ]; then
  ok "tailnet node present (built with the release)"
elif command -v go >/dev/null 2>&1; then
  step "Building the tailnet node"
  if run make -C "$REPO" tailnet; then
    ok "tailnet node ready"
  else
    warn "Could not build the tailnet node; 'make tailnet' retries. Devices still pair through your own Tailscale app or the home network"
  fi
else
  warn "No Go here: the tailnet node is not built. Install Go and run 'make tailnet', or pair through your own Tailscale app"
fi

# --- 2d. The Secure Enclave helper (G281) ---
# Seals the saved keys for this Mac once the person turns that on (Settings > Privacy). A release brings it built.
if [ "$(uname -s)" = "Darwin" ] && [ -f "$REPO/enclave/main.swift" ] && command -v swiftc >/dev/null 2>&1; then
  run make -C "$REPO" enclave || warn "Could not build the key helper; 'make enclave' retries. Keys stay in their private file"
fi

# --- 3. Memory tree + git ---
hdr "3. Memory directory"
if [ -n "$CLIENT_OF" ]; then
  # Owner decision 4 (2026-10-16): a client holds no bank, so it gets no empty one either.
  ok "This machine's memory lives on a server ($CLIENT_OF) — no local memory folder"
else
for sub in entities nudges clarifications inbox episodes hubs sources; do
  d="$MEMORY_PATH/$sub"
  if [ -d "$d" ]; then
    : # already there
  else
    step "mkdir $sub/"
    run mkdir -p "$d"
  fi
done
ok "Subdirs present (entities nudges clarifications inbox episodes hubs sources)"
# G276: the memory is this account's alone. Never a home folder given by mistake; the backend does the same at every
# start (api/services/private_folder.py) and tightens what is inside.
if [ "$MEMORY_PATH" != "$HOME" ] && [ "$MEMORY_PATH" != / ]; then
  run chmod go-rwx "$MEMORY_PATH" || true
fi

if [ -d "$MEMORY_PATH/.git" ]; then
  ok "memory is already a git repo"
else
  step "git init memory + initial commit"
  # G181: a fresh server has no git identity and git refuses to commit; the bank (only) gets a placeholder one,
  # the same as the backend's git_service.ensure_commit_identity_sync. A resolving identity is never overridden.
  run sh -c "cd '$MEMORY_PATH' && git init -q && { { git -c user.useConfigOnly=true -c user.email=probe@cicada.invalid var GIT_AUTHOR_IDENT && git -c user.useConfigOnly=true -c user.email=probe@cicada.invalid var GIT_COMMITTER_IDENT; } >/dev/null 2>&1 || git config user.name Cicada; } && { [ -n \"\$EMAIL\" ] || { git -c user.useConfigOnly=true -c user.name=probe var GIT_AUTHOR_IDENT && git -c user.useConfigOnly=true -c user.name=probe var GIT_COMMITTER_IDENT; } >/dev/null 2>&1 || git config user.email cicada@localhost; } && git add -A && git commit -q -m 'Initial Cicada memory' --allow-empty"
  ok "memory git repo initialized"
fi
fi

# --- 4. Scaffold api/.env (fill missing keys only, never clobber) ---
hdr "4. Configuration (api/.env)"

# Read an existing value for KEY from $ENV_FILE (empty if absent/blank).
env_value() {
  local key="$1"
  [ -f "$ENV_FILE" ] || { echo ""; return; }
  local line
  line=$(grep -E "^${key}=" "$ENV_FILE" | tail -n1 || true)
  echo "${line#${key}=}"
}

# Append KEY=VALUE to $ENV_FILE only if KEY is not already present.
ensure_env() {
  local key="$1" val="$2"
  if [ -f "$ENV_FILE" ] && grep -qE "^${key}=" "$ENV_FILE"; then
    return 0  # never clobber an existing value
  fi
  if [ "$DRY_RUN" -eq 1 ]; then
    if [ "$key" = "OPENAI_API_KEY" ] || [ "$key" = "ANTHROPIC_API_KEY" ]; then
      printf '  \033[2m$ echo "%s=***" >> %s\033[0m\n' "$key" "$ENV_FILE"
    else
      printf '  \033[2m$ echo "%s=%s" >> %s\033[0m\n' "$key" "$val" "$ENV_FILE"
    fi
  else
    umask 077
    printf '%s=%s\n' "$key" "$val" >> "$ENV_FILE"
  fi
}

if [ "$DRY_RUN" -eq 0 ]; then
  ( umask 077; touch "$ENV_FILE" )
fi
if [ -f "$ENV_FILE" ]; then
  ok "api/.env exists — filling only missing keys"
else
  step "Creating api/.env (umask 077)"
fi

# Memory path + embedding default always present (no memory path on a client: it has none).
[ -n "$CLIENT_OF" ] || ensure_env CICADA_MEMORY_PATH "$MEMORY_PATH"
# Search embeds on this Mac with the model step 2b fetched: no key, no account, no spend.
ensure_env CICADA_EMBEDDING_MODE "local"
# LiteLLM defaults sourced from the example.
ensure_env CICADA_LITELLM_MODEL "gpt-5.4-mini"
ensure_env CICADA_LITELLM_DISAMBIGUATION_MODEL "gpt-5.4-nano"

# Prompt for API keys only if missing AND interactive AND not dry-run.
prompt_key() {
  local key="$1" hint="$2"
  if [ -n "$(env_value "$key")" ]; then
    ok "$key already set"
    return
  fi
  if [ "$DRY_RUN" -eq 1 ] || [ ! -t 0 ]; then
    ensure_env "$key" ""
    warn "$key left blank ($hint)"
    return
  fi
  local entered
  printf '  Enter %s (%s, leave blank to skip): ' "$key" "$hint"
  read -r entered || entered=""
  ensure_env "$key" "$entered"
  if [ -n "$entered" ]; then ok "$key saved"; else warn "$key skipped"; fi
}

# A key is only an option: Sleep reads with it only when the person chooses it (CICADA_LLM_MODE=byok or Settings →
# Engines). The default is Auto — the Claude plan, else the ChatGPT plan, else Ollama — never a key by itself (2026-10-19).
prompt_key OPENAI_API_KEY "optional; read only if you choose an OpenAI model as Sleep's engine"
prompt_key ANTHROPIC_API_KEY "optional; read only if you choose an Anthropic model as Sleep's engine"
ensure_env GEMINI_API_KEY ""

ok "api/.env ready"

# --- 5. Register MCP server ---
hdr "5. MCP server registration"
PLUGIN_ON=0
PLUGIN_LINE="$(claude_plugin_state)"
case "$PLUGIN_LINE" in
  on:*) PLUGIN_ON=1 ;;
  broken:*)
    # Enabled, but it would capture nothing and serve no tools: removing this script's entries would leave Claude Code
    # with no Cicada at all. Keep them, and say how to finish the switch.
    warn "Claude Code's Cicada plugin is enabled but ${PLUGIN_LINE#broken: } — keeping this script's Claude Code entries"
    warn "fix: /plugin install cicada@cicada, then set its cicada_repo to $REPO (or open the Cicada app once); re-run ./install.sh" ;;
esac
if [ "$PLUGIN_ON" -eq 1 ]; then
  ok "Claude Code has Cicada through its plugin (cicada@cicada) — no MCP entry registered here"
  if command -v "$CLAUDE_CLI" >/dev/null 2>&1 && "$CLAUDE_CLI" mcp list 2>/dev/null | grep -q '^cicada\b'; then
    step "Removing the older user-scope 'cicada' MCP entry (the plugin carries the server now)"
    run "$CLAUDE_CLI" mcp remove cicada -s user || warn "could not remove it — run: $CLAUDE_CLI mcp remove cicada -s user"
  fi
elif command -v "$CLAUDE_CLI" >/dev/null 2>&1; then
  if "$CLAUDE_CLI" mcp list 2>/dev/null | grep -q '^cicada\b'; then
    ok "MCP server 'cicada' already registered"
  else
    step "Registering 'cicada' via claude mcp add"
    if [ -n "$CLIENT_OF" ]; then
      # A client's MCP server sends every tool to the server: it names no memory folder of this machine.
      run "$CLAUDE_CLI" mcp add cicada -s user -- "$VENV_PY" "$MCP_SERVER"
    else
      run "$CLAUDE_CLI" mcp add cicada \
        -s user \
        --env "CICADA_MEMORY_PATH=$MEMORY_PATH" \
        -- "$VENV_PY" "$MCP_SERVER"
    fi
    ok "MCP server registered"
  fi
else
  warn "claude CLI not found — add this entry to your MCP config manually:"
  if [ -n "$CLIENT_OF" ]; then MCP_ENV_JSON='{}'; else MCP_ENV_JSON="{ \"CICADA_MEMORY_PATH\": \"$MEMORY_PATH\" }"; fi
  cat <<EOF
  {
    "mcpServers": {
      "cicada": {
        "command": "$VENV_PY",
        "args": ["$MCP_SERVER"],
        "env": $MCP_ENV_JSON
      }
    }
  }
EOF
fi

# --- 5b. Session-capture hook (G105) ---
# Stop, not SessionEnd: SessionEnd only fires on a graceful exit and shares a
# 1.5 s budget; Stop fires after every reply, and the endpoint is idempotent
# (same content hash = no write), so the LAST Stop is the session's end
# however it ended. The hook never reads the transcript — the backend does,
# after validating the path against the harness root.
hdr "5b. Session-capture hook"
if [ "$PLUGIN_ON" -eq 1 ]; then
  # Recall off is the person's choice (CICADA_RECALL=off, or the app's switch: a capture hook here with no recall
  # hook). The plugin's recall is on unless its own setting says otherwise, so carry the choice into that setting
  # before this script's entries go — handing over never turns recall back on.
  RECALL_WAS_OFF=0
  [ "$(printf '%s' "${CICADA_RECALL:-}" | tr '[:upper:]' '[:lower:]')" = "off" ] && RECALL_WAS_OFF=1
  REG="$(reg_py)"
  if [ -n "$REG" ]; then
    stop_rc=0; "$REG" -B "$HOOKS_REGISTRY" status --settings "$CLAUDE_SETTINGS" --event Stop \
      --command "$(hook_command claude-code)" >/dev/null 2>&1 || stop_rc=$?
    recall_rc=0; "$REG" -B "$HOOKS_REGISTRY" status --settings "$CLAUDE_SETTINGS" --event SessionStart \
      --command "$(recall_command claude-code)" >/dev/null 2>&1 || recall_rc=$?
    { [ "$stop_rc" -eq 0 ] || [ "$stop_rc" -eq 2 ]; } && [ "$recall_rc" -eq 1 ] && RECALL_WAS_OFF=1
  fi
  if [ "$RECALL_WAS_OFF" -eq 1 ]; then
    if run "$VENV_PY" "$HOOKS_REGISTRY" plugin-recall-off --settings "$CLAUDE_SETTINGS"; then
      ok "Recall stays off: the plugin's Remember automatically setting is now off"
    else
      warn "Could not turn the plugin's recall off — turn Remember automatically off in Claude Code's /plugin"
    fi
  fi
  # The plugin's own hooks capture and recall; Cicada's entries in the settings file would fire a second time.
  if run "$VENV_PY" "$HOOKS_REGISTRY" uninstall --settings "$CLAUDE_SETTINGS"; then
    ok "Claude Code's capture and recall hooks come from its plugin — none left in $CLAUDE_SETTINGS"
  else
    warn "Could not remove Cicada's older hooks from $CLAUDE_SETTINGS — they fire beside the plugin's until removed"
  fi
elif run "$VENV_PY" "$HOOKS_REGISTRY" install --settings "$CLAUDE_SETTINGS" --event Stop --command "$(hook_command claude-code)"; then
  ok "Claude Code Stop hook registered in $CLAUDE_SETTINGS (idempotent)"
else
  warn "Could not register the Stop hook in $CLAUDE_SETTINGS — fix the file and re-run ./install.sh"
fi
if command -v codex >/dev/null 2>&1; then
  if run "$VENV_PY" "$HOOKS_REGISTRY" install --settings "$CODEX_HOOKS" --event Stop --command "$(hook_command codex)"; then
    ok "Codex Stop hook registered in $CODEX_HOOKS"
  else
    warn "Could not register the Codex hook in $CODEX_HOOKS"
  fi
  # 2026-10-23: one marked block in Codex's own AGENTS.md tells it to use Cicada (idempotent; --uninstall removes it).
  if run "$VENV_PY" "$HOOKS_REGISTRY" agents-md-install --settings "$CODEX_AGENTS_MD"; then
    ok "Cicada block in $CODEX_AGENTS_MD (idempotent)"
  else
    # The registry printed why (a symlinked file, with the block to paste by hand; or markers that do not pair).
    warn "Did not add the Cicada block to $CODEX_AGENTS_MD — the reason is above; the rest of the install goes on"
  fi
fi
# G110 gate A: the same command under PreCompact and SessionEnd, as a best-effort
# flush — Stop stays the trigger; a flush is idempotent and catches a turn the
# person interrupted (no Stop) before compacting, clearing or quitting.
for ev in PreCompact SessionEnd; do
  if [ "$PLUGIN_ON" -eq 1 ]; then
    :
  elif run "$VENV_PY" "$HOOKS_REGISTRY" install --settings "$CLAUDE_SETTINGS" --event "$ev" --command "$(hook_command claude-code)"; then
    ok "Claude Code $ev capture flush registered in $CLAUDE_SETTINGS (idempotent)"
  else
    warn "Could not register the $ev capture flush in $CLAUDE_SETTINGS — fix the file and re-run ./install.sh"
  fi
  if command -v codex >/dev/null 2>&1; then
    # Codex caps a SessionEnd hook at 3 s and warns on every start when asked for more.
    codex_timeout=""; [ "$ev" = SessionEnd ] && codex_timeout="--timeout=3"
    if run "$VENV_PY" "$HOOKS_REGISTRY" install --settings "$CODEX_HOOKS" --event "$ev" --command "$(hook_command codex)" $codex_timeout; then
      ok "Codex $ev capture flush registered in $CODEX_HOOKS"
    else
      warn "Could not register the Codex $ev capture flush in $CODEX_HOOKS"
    fi
  fi
done

# G244 (ruling 76): the same hook family's PostToolUse entry — after Claude Code's file tools edit a file, the edit of a
# watched source file is recorded with its harness and session. It does nothing for a file outside a watched folder,
# and costs no request for one (the folder list is cached). The plugin carries it when it is on; `registry.py
# uninstall` (no --hook) removes it with the others.
if [ "$PLUGIN_ON" -eq 1 ]; then
  ok "Claude Code's source-edit hook comes from its plugin"
elif run "$VENV_PY" "$HOOKS_REGISTRY" install --settings "$CLAUDE_SETTINGS" --event PostToolUse \
    --matcher "$SOURCE_EDIT_MATCHER" --command "$(source_edit_command claude-code)"; then
  ok "Claude Code PostToolUse source-edit hook registered in $CLAUDE_SETTINGS (idempotent)"
else
  warn "Could not register the PostToolUse source-edit hook in $CLAUDE_SETTINGS — fix the file and re-run ./install.sh"
fi

# --- 5c. Implicit recall hooks (G149) ---
# SessionStart sends the primer and UserPromptSubmit a short note of what memory
# holds about names in the message, so recall no longer depends on a model
# choosing to call cicada_recall. Read-only; the prompt is never logged.
hdr "5c. Implicit recall hooks"
if [ "$(printf '%s' "${CICADA_RECALL:-}" | tr '[:upper:]' '[:lower:]')" = "off" ]; then
  if [ "$PLUGIN_ON" -eq 1 ]; then
    ok "CICADA_RECALL=off — Claude Code's plugin recall is off (its Remember automatically setting)"
  else
    ok "CICADA_RECALL=off — recall hooks not registered (the Agents page turns them on)"
  fi
else
  if [ "$PLUGIN_ON" -eq 1 ]; then
    ok "Claude Code's recall hooks come from its plugin (its Remember automatically setting turns them off)"
  else
    for ev in SessionStart UserPromptSubmit; do
      if run "$VENV_PY" "$HOOKS_REGISTRY" install --settings "$CLAUDE_SETTINGS" --event "$ev" --command "$(recall_command claude-code)"; then
        ok "Claude Code $ev recall hook registered in $CLAUDE_SETTINGS (idempotent)"
      else
        warn "Could not register the $ev recall hook in $CLAUDE_SETTINGS — fix the file and re-run ./install.sh"
      fi
    done
    # Ruling 119: these tell when a turn ended with no reply or is still going, its time only, so a project's page shows it
    # at work while it is. The registry writes them only for a version that knows them, and prints which it did.
    for ev in Interrupt StopFailure PostToolBatch; do
      run "$VENV_PY" "$HOOKS_REGISTRY" install --settings "$CLAUDE_SETTINGS" --event "$ev" --command "$(recall_command claude-code)" \
        || warn "Could not register the $ev hook in $CLAUDE_SETTINGS"
    done
  fi
  if command -v codex >/dev/null 2>&1; then
    for ev in SessionStart UserPromptSubmit; do
      if run "$VENV_PY" "$HOOKS_REGISTRY" install --settings "$CODEX_HOOKS" --event "$ev" --command "$(recall_command codex)"; then
        ok "Codex $ev recall hook registered in $CODEX_HOOKS"
      else
        warn "Could not register the Codex $ev recall hook in $CODEX_HOOKS"
      fi
    done
    for ev in Interrupt PostToolUse; do
      run "$VENV_PY" "$HOOKS_REGISTRY" install --settings "$CODEX_HOOKS" --event "$ev" --command "$(recall_command codex)" \
        || warn "Could not register the Codex $ev hook in $CODEX_HOOKS"
    done
    warn "Codex runs a new hook only once you trust it: at its next start choose \"Trust all and continue\" (or /hooks)"
  fi
fi

# Cursor user-level startup delivery only; MCP and chat capture are separate switches. Capture stays the person's
# click on the Agents page until it is checked in an installed Cursor (its prompt hook holds each message).
if [ -d "$HOME/.cursor" ] && [ "$(printf '%s' "${CICADA_RECALL:-}" | tr '[:upper:]' '[:lower:]')" != "off" ]; then
  if run "$VENV_PY" "$CURSOR_REGISTRY" install --settings "$CURSOR_HOOKS"; then
    ok "Cursor sessionStart context registered (MCP setup and saving chats are separate, on the Agents page)"
  else
    warn "Cursor hooks config needs repair — unchanged; use the Agents page or fix $CURSOR_HOOKS"
  fi
fi

# Google Antigravity: one plugin carries its MCP server, the skill, the capture hook and the recall hooks; `agy` itself
# installs it (Antigravity is the only writer of its own folder). Re-running rebuilds and reinstalls it, so a moved
# checkout or a new Cicada is picked up.
if command -v agy >/dev/null 2>&1 && [ -x "$VENV_PY" ]; then
  hdr "5d. Antigravity"
  agy_recall=(--recall "$(recall_command antigravity)")
  [ "$(printf '%s' "${CICADA_RECALL:-}" | tr '[:upper:]' '[:lower:]')" = "off" ] && agy_recall=()
  agy_server="$("$VENV_PY" -c 'import json,sys; print(json.dumps({"command": sys.argv[1], "args": [sys.argv[2]], "env": {"CICADA_MEMORY_PATH": sys.argv[3]}}))' "$VENV_PY" "$MCP_SERVER" "$MEMORY_PATH")"
  if run "$VENV_PY" "$ANTIGRAVITY_PLUGIN" install --capture "$(hook_command antigravity)" ${agy_recall[@]+"${agy_recall[@]}"} \
      --server "$agy_server" --skill "$REPO/SKILL.md" --logo "$REPO/plugins/cicada/.claude-plugin/icon.png"; then
    ok "Antigravity has Cicada through its plugin (MCP server, skill, capture${agy_recall:+ and recall} hooks)"
  else
    warn "Could not install Antigravity's Cicada plugin — the reason is above; the rest of the install goes on"
  fi
fi

# --- 6. Background service: launchd on a Mac, a systemd user unit on Linux (G181) ---
if [ "$OS_NAME" = "Linux" ]; then
  hdr "6. Backend service (systemd user unit)"
else
  hdr "6. Backend service (launchd)"
fi
# CLIENT_OF (decided at the top): a client runs no backend of its own.
if [ -n "$CLIENT_OF" ]; then
  ok "This machine's memory lives on a server ($CLIENT_OF) — no local backend service"
elif backend_healthy; then
  ok "A Cicada backend is already serving /healthz on :$PORT — skipping the service install"
elif [ "$OS_NAME" = "Linux" ]; then
  step "Installing the background service (scripts/install-backend-service.sh)"
  if [ "$DRY_RUN" -eq 1 ]; then
    CICADA_REPO="$REPO" CICADA_MEMORY_PATH="$MEMORY_PATH" CICADA_PORT="$PORT" \
      bash "$REPO/scripts/install-backend-service.sh" --dry-run
    ok "systemd service (dry-run)"
  else
    CICADA_REPO="$REPO" CICADA_MEMORY_PATH="$MEMORY_PATH" CICADA_PORT="$PORT" \
      bash "$REPO/scripts/install-backend-service.sh" || warn "the service did not start — see above"
    step "Waiting for backend /healthz ..."
    for _ in $(seq 1 10); do
      backend_healthy && break
      sleep 1
    done
    if backend_healthy; then ok "Backend is up on 127.0.0.1:$PORT"; else warn "Backend not yet healthy — check $REPO/logs/backend.err.log"; fi
  fi
else
  step "Installing the background service (scripts/install-backend-agent.sh)"
  if [ "$DRY_RUN" -eq 1 ]; then
    CICADA_REPO="$REPO" CICADA_MEMORY_PATH="$MEMORY_PATH" LAUNCH_AGENTS_DIR="$LAUNCH_AGENTS_DIR" CICADA_PORT="$PORT" \
      bash "$REPO/scripts/install-backend-agent.sh" --dry-run
    ok "launchd bootstrap (dry-run)"
  else
    CICADA_REPO="$REPO" CICADA_MEMORY_PATH="$MEMORY_PATH" LAUNCH_AGENTS_DIR="$LAUNCH_AGENTS_DIR" CICADA_PORT="$PORT" \
      bash "$REPO/scripts/install-backend-agent.sh"
    step "Waiting for backend /healthz ..."
    for _ in $(seq 1 10); do
      backend_healthy && break
      sleep 1
    done
    if backend_healthy; then ok "Backend is up on :$PORT"; else warn "Backend not yet healthy — check $REPO/logs/backend.err.log"; fi
  fi
fi

# --- 7. Skill (opt-in) ---
if [ "$DO_SKILL" -eq 1 ]; then
  hdr "7. Claude skill"
  dest="$CLAUDE_SKILLS_DIR/cicada/SKILL.md"
  if [ "$PLUGIN_ON" -eq 1 ]; then
    ok "Claude Code's plugin carries the cicada skill — not copying it"
    [ -f "$dest" ] && warn "an older copy at $dest loads beside the plugin's — remove that folder to keep one"
  else
    step "Copying SKILL.md -> $dest"
    run mkdir -p "$CLAUDE_SKILLS_DIR/cicada"
    run cp "$REPO/SKILL.md" "$dest"
    ok "Skill installed"
  fi
fi

# --- 8. Command line (opt-in, G180) ---
if [ "$DO_CLI" -eq 1 ]; then
  hdr "8. Command line"
  step "Linking ~/.local/bin/cicada -> $REPO/scripts/cicada"
  run "$REPO/scripts/install-cli.sh" || warn "the cicada link was left as it was (see above)"
fi

# --- Summary ---
hdr "Done — what happened"
if [ -n "$CLIENT_OF" ]; then
  echo "  memory:        on the server ($CLIENT_OF); none on this machine"
else
  echo "  memory:        $MEMORY_PATH"
fi
echo "  venv:          $VENV"
echo "  api/.env:      $ENV_FILE (missing keys filled, existing preserved)"
if [ "$PLUGIN_ON" -eq 1 ]; then
  echo "  Claude Code:   the Cicada plugin (cicada@cicada) carries the MCP server, the skill and the hooks"
elif command -v "$CLAUDE_CLI" >/dev/null 2>&1; then
  echo "  MCP:           registered as 'cicada'"
else
  echo "  MCP:           manual JSON snippet printed above"
fi
if [ "$PLUGIN_ON" -ne 1 ]; then
  echo "  capture hook:  $CLAUDE_SETTINGS (hooks.Stop, + PreCompact/SessionEnd flush → api/hooks/capture.py)"
  echo "  recall hooks:  $CLAUDE_SETTINGS (hooks.SessionStart + hooks.UserPromptSubmit → api/hooks/recall.py)"
fi
if [ -n "$CLIENT_OF" ]; then
  echo "  service:       none — this machine's memory lives on a server ($CLIENT_OF)"
elif [ "$OS_NAME" = "Linux" ]; then
  echo "  service:       $SERVICE_UNIT (systemd --user; 127.0.0.1:$PORT only)"
else
  echo "  launchd:       $PLIST_PATH"
fi
[ "$DO_SKILL" -eq 1 ] && [ "$PLUGIN_ON" -ne 1 ] && echo "  skill:         $CLAUDE_SKILLS_DIR/cicada/SKILL.md"
[ "$DO_CLI" -eq 1 ] && echo "  command line:  ~/.local/bin/cicada -> $REPO/scripts/cicada"
command -v agy >/dev/null 2>&1 && echo "  Antigravity:   the Cicada plugin (~/.gemini/config/plugins/cicada), installed by agy"
if [ -n "$CLIENT_OF" ]; then
  echo "  token:         this device's own, in ${CICADA_HOME:-$HOME/.cicada}/device_token or CICADA_API_TOKEN ('cicada device add <name>' on the server)"
  echo
  echo "  Next: run '$REPO/scripts/cicada status' — it asks the server."
else
  echo "  API token:     ${CICADA_HOME:-$HOME/.cicada}/api_token (the app and MCP server read it automatically)"
  echo
  echo "  Next: run $(doctor_hint) to verify, or 'curl localhost:$PORT/healthz'."
fi
