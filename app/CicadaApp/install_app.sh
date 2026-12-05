#!/usr/bin/env bash
# Install CicadaApp as a real ~/Applications/Cicada.app — the "run it like an
# installed app, not two terminals" half of G88.
#
# Builds via bundle.sh (never `swift run` — see bundle.sh's own header for
# why). The install is non-destructive: the new build is staged into a
# hidden sibling dir, signed, and *verified* there — nothing about
# the currently-installed app is touched while any of that can still fail.
# Only once the staged build passes `codesign --verify --deep --strict` do
# we quit a running instance and swap it into place, moving the previous
# app to a backup path first so a failed or interrupted swap can restore it
# (and the next run restores it after a hard kill) rather than leave
# ~/Applications with no working Cicada at all. Uses `ditto`, not
# `cp -r` (ditto preserves the bundle correctly; cp -r can mangle it).
# Code-signing also keeps one stable Launch Services app identity across
# reinstalls instead of a new, unsigned binary each time — a prerequisite for
# G91's future share extension, which needs a signed, installed host app.
# The identity comes from sign_identity.sh: CICADA_SIGN_IDENTITY, else a
# self-signed "Cicada Local" certificate in the keychain, else ad hoc. Only a
# certificate keeps macOS's privacy grants across rebuilds — an ad-hoc
# signature is tied to the build's own hash (scripts/dev/README.md, "Keep
# privacy grants across rebuilds").
#
# Usage:
#   ./install_app.sh                 release build, install, don't launch
#   ./install_app.sh --debug         debug build (faster) — used by `make dev`
#   ./install_app.sh --relaunch      open the installed app when done
set -euo pipefail
cd "$(dirname "$0")"

CONFIG="release"
RELAUNCH=0
for arg in "$@"; do
  case "$arg" in
    --debug)    CONFIG="debug" ;;
    --release)  CONFIG="release" ;;
    --relaunch) RELAUNCH=1 ;;
    *) echo "Unknown flag: $arg (expected --debug/--release/--relaunch)" >&2; exit 2 ;;
  esac
done

ok()   { printf '  \033[32m✓\033[0m %s\n' "$1"; }
step() { printf '  \033[36m→\033[0m %s\n' "$1"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }
err()  { printf '  \033[31m✗\033[0m %s\n' "$1" >&2; }

# CICADA_APP_DIR exists so the swap below can be exercised against a scratch
# directory; nothing in the app or the Makefile sets it.
APP_DIR="${CICADA_APP_DIR:-$HOME/Applications}"
DEST="$APP_DIR/Cicada.app"
STAGING="$APP_DIR/.Cicada.app.staging"
BACKUP="$APP_DIR/.Cicada.app.previous"
QUIT_TIMEOUT="${QUIT_TIMEOUT:-10}"

# --- Recover from an interrupted earlier run BEFORE doing anything else ---
# The swap at the bottom is two moves: $DEST -> $BACKUP, then $STAGING ->
# $DEST. A run killed hard between them (kill -9, a crashed terminal — the
# trap below can't catch those) leaves $BACKUP as the only installed copy, so
# it goes back to $DEST here, before this run can fail or be interrupted
# again. A leftover $STAGING is never the only copy of anything and is simply
# cleared.
mkdir -p "$APP_DIR"
if [ -d "$BACKUP" ] && [ ! -d "$DEST" ]; then
  warn "An earlier run was interrupted mid-install — restoring the previous Cicada.app first"
  mv "$BACKUP" "$DEST"
fi
rm -rf "$STAGING"

step "Building ($CONFIG)…"
if [ "$CONFIG" = "release" ]; then
  ./bundle.sh --release
else
  ./bundle.sh
fi
BIN_DIR="$(swift build -c "$CONFIG" --show-bin-path)"
SRC="$BIN_DIR/Cicada.app"
if [ ! -d "$SRC" ]; then
  err "Build did not produce $SRC"
  exit 1
fi

# --- Stage + sign + verify BEFORE touching anything installed ---
# Nothing below this point can delete a working Cicada.app: the new build
# lands in a hidden sibling dir first, and only a build that passes
# `codesign --verify` ever gets anywhere near $DEST. A failure here (it has
# happened twice for real while building this: a bad Unicode-adjacent var
# expansion, then codesign choking on an unsigned nested resource bundle)
# leaves the previously installed app completely untouched.
step "Staging to ${STAGING}…"
ditto "$SRC" "$STAGING"
ok "Staged ($CONFIG build)"

# Strip extended attributes first. Files under Sources/CicadaApp/Resources pick up
# `com.apple.provenance` (and, after a Finder round-trip, FinderInfo/resource forks)
# on this machine; `ditto` preserves them into the nested resource bundle and
# codesign then refuses with "resource fork, Finder information, or similar
# detritus not allowed" (seen for real on 2026-09-02, G109's graph.js edit).
# The attributes carry nothing the app needs, so clearing them on the staged
# copy — never on the source tree — is the whole fix.
xattr -cr "$STAGING" 2>/dev/null || true

# shellcheck source=sign_identity.sh
. ./sign_identity.sh
cicada_sign_identity
sign_args=(--force --deep --sign "$SIGN_IDENTITY")
# A certificate signature would otherwise ask Apple's timestamp server; a
# local build has no use for a trusted timestamp and must not need the network.
[ "$SIGN_IDENTITY" = "-" ] || sign_args+=(--timestamp=none)
step "Code-signing the staged build (${SIGN_LABEL})…"
# Unattended (the dev auto-update sets CICADA_UNATTENDED=1), a certificate signature runs under a time limit: a key
# macOS never authorised for codesign raises a dialog nobody will answer. Past the limit the update is skipped and the
# installed app kept (`make signing-identity` authorises the key). At the keyboard, the dialog waits for the person.
sign_status=0
if [ "${CICADA_UNATTENDED:-0}" = "1" ] && [ "$SIGN_IDENTITY" != "-" ]; then
  cicada_codesign_bounded "${CICADA_CODESIGN_TIMEOUT:-120}" "${sign_args[@]}" "$STAGING" || sign_status=$?
else
  codesign "${sign_args[@]}" "$STAGING" || sign_status=$?
fi
if [ "$sign_status" -eq 124 ]; then
  err "codesign did not finish within ${CICADA_CODESIGN_TIMEOUT:-120} s — it is waiting on macOS's key prompt (${SIGN_LABEL})."
  err "Update skipped; the installed Cicada.app at $DEST was never touched. Authorise the key once: make signing-identity"
  rm -rf "$STAGING"
  exit 1
fi
if [ "$sign_status" -ne 0 ]; then
  err "Code-signing failed on the staged build (${SIGN_LABEL})."
  err "The previously installed Cicada.app at $DEST was never touched."
  rm -rf "$STAGING"
  exit 1
fi

step "Verifying the staged signature before touching the installed app…"
if ! codesign --verify --deep --strict "$STAGING" >/dev/null 2>&1; then
  err "Signature verification failed on the staged build."
  err "The previously installed Cicada.app at $DEST was never touched."
  rm -rf "$STAGING"
  exit 1
fi
if [ "$SIGN_IDENTITY" = "-" ]; then
  ok "Signed and verified (ad hoc — stabilizes the Launch Services identity across reinstalls; privacy grants are asked again after each rebuild; not a Gatekeeper-trusted signature)"
  warn "Ad hoc: macOS forgets Full Disk Access and every other permission at each rebuild or update. Once per Mac: make signing-identity"
else
  ok "Signed and verified with ${SIGN_LABEL} — privacy grants carry across rebuilds; not a Gatekeeper-trusted signature"
fi

# --- Replace-while-running, handled deterministically ---
# Only now — with a verified build ready to install — do we quit a live
# instance. SIGTERM, never an AppleScript quit: an Apple Event makes macOS ask
# whether this shell may control Cicada, and the app turns SIGTERM into its
# own ⌘Q (`TerminateOnSignal`), so a held Inbox answer is still sent. The poll
# loop decides when to move on; a build too old to have that handler just
# exits on the signal.
#
# Only the app this install replaces, matched by its executable's own path: the
# process name alone also matches a verify copy or a build run from elsewhere.
INSTALLED_EXEC="$(cd "$APP_DIR" && pwd -P)/Cicada.app/Contents/MacOS/CicadaApp"
installed_pids() {
  local pid
  for pid in $(pgrep -x CicadaApp 2>/dev/null); do
    if [ "$(ps -o comm= -p "$pid" 2>/dev/null)" = "$INSTALLED_EXEC" ]; then echo "$pid"; fi
  done
  return 0
}
signal_installed() {
  local pid
  for pid in $(installed_pids); do kill "-$1" "$pid" 2>/dev/null || true; done
}
if [ -n "$(installed_pids)" ]; then
  step "Quitting the running Cicada instance…"
  signal_installed TERM
  waited=0
  while [ -n "$(installed_pids)" ]; do
    if [ "$waited" -ge "$QUIT_TIMEOUT" ]; then
      warn "Cicada didn't quit within ${QUIT_TIMEOUT}s — sending SIGKILL"
      signal_installed KILL
      sleep 1
      break
    fi
    sleep 1
    waited=$((waited + 1))
  done
  if [ -n "$(installed_pids)" ]; then
    err "Cicada is still running and would not quit — aborting before touching $DEST"
    err "(the verified staged build is left at $STAGING; nothing installed was changed)"
    err "Quit it manually (Cmd-Q, or Activity Monitor) and re-run."
    exit 1
  fi
  ok "Previous instance quit"
fi

# --- Atomic-ish swap: move the old app aside, move the new one in, and if
# the second move fails for any reason — or this shell is interrupted
# between the two moves — put the old one straight back. The trap is armed
# only for the window in which $DEST is missing, and $BACKUP is only ever
# cleared while $DEST exists, so no exit path leaves ~/Applications with no
# Cicada.app at all. ---
restore_previous() {
  if [ ! -d "$DEST" ] && [ -d "$BACKUP" ]; then
    mv "$BACKUP" "$DEST"
    err "Interrupted mid-install — restored the previously installed Cicada.app at $DEST."
  fi
}
step "Installing to ${DEST}…"
if [ -d "$DEST" ]; then
  rm -rf "$BACKUP"
  trap 'restore_previous' EXIT
  trap 'restore_previous; exit 1' INT TERM
  mv "$DEST" "$BACKUP"
fi
if mv "$STAGING" "$DEST"; then
  trap - EXIT INT TERM
  rm -rf "$BACKUP"
  ok "Installed ($CONFIG build)"
else
  trap - EXIT INT TERM
  err "Failed to move the verified build into place at $DEST."
  if [ -d "$BACKUP" ]; then
    mv "$BACKUP" "$DEST"
    err "Restored the previously installed Cicada.app — nothing was lost."
  else
    err "No previous install existed to restore."
  fi
  exit 1
fi

VERSION="$(defaults read "$DEST/Contents/Info" CFBundleShortVersionString 2>/dev/null || echo '?')"
echo
echo "  Cicada.app ($VERSION, $CONFIG build) → $DEST"

if [ "$RELAUNCH" -eq 1 ]; then
  step "Launching…"
  if [ "${CICADA_UNATTENDED:-0}" = "1" ]; then
    # The dev auto-updater's relaunch (2026-12-05): behind the person's work, never pulled to the front
    # (`open -g`, and the app's own `background` launch kind takes no focus). `make dev` is the person's own
    # launch and still comes forward.
    open -g "$DEST" --args -CicadaLaunchKind background
  else
    open "$DEST"
  fi
  ok "Relaunched"
else
  echo
  warn "Gatekeeper trade-off: this build is local (not downloaded), so it normally carries no"
  warn "quarantine flag and opens without a prompt. If macOS ever blocks it as 'unidentified"
  warn "developer' (e.g. after it's been zipped/AirDropped/downloaded), right-click Cicada.app"
  warn "in Finder -> Open -> Open, once — that one-time click is the whole trade-off of shipping"
  warn "a local signature rather than through notarization."
  echo "  Launch it: open \"$DEST\"  (or find Cicada in ~/Applications / Spotlight)"
fi
