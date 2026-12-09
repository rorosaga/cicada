#!/usr/bin/env bash
# Cicada headless, from a release bundle (G181, G182): copied into each cicada-headless-<version>-<os>-<arch>.tar.gz
# as `install` by scripts/release/build-server-bundle.sh. Run it from the unpacked folder, as the user who will own
# the memory (not root):
#
#   ./install                 install, or update to this bundle's version (run it again with a newer bundle)
#   ./install --uninstall     the service, hooks, MCP entry and `cicada` link, then this install's code;
#                             the memory folder and ~/.cicada stay
#   Any other flag passes to install.sh (--dry-run, --no-skill, ...); --cli is always on.
#
# Env: CICADA_DIR          where the code goes (default ~/.local/share/cicada-headless)
#      CICADA_MEMORY_PATH  the memory folder (default ~/cicada/memory), as for install.sh
#
# What it does: copies the bundle's Python and code into CICADA_DIR (an update swaps both and carries api/.env
# across), makes api/.venv on the bundle's Python (its packages are already installed: no uv, no compiler, no PyPI),
# then runs the code's own scripts/cicada-setup.sh — install.sh against CICADA_DIR/app, the Homebrew path — which
# fetches the search model, makes the memory folder, registers the hooks and MCP, installs the background service
# (a systemd user unit, or the launchd agent on a Mac) and links ~/.local/bin/cicada. It never runs sudo, never
# turns on lingering and opens no port beyond 127.0.0.1.
set -euo pipefail

BUNDLE="$(cd "$(dirname "$0")" && pwd)"
DEST="${CICADA_DIR:-$HOME/.local/share/cicada-headless}"
MARK="$DEST/.cicada-headless"

say()  { printf '\033[36m→\033[0m %s\n' "$1"; }
ok()   { printf '\033[32m✓\033[0m %s\n' "$1"; }
warn() { printf '\033[33m!\033[0m %s\n' "$1" >&2; }
die()  { printf '\033[31m✗\033[0m %s\n' "$1" >&2; exit "${2:-1}"; }

uninstall=0
for arg in "$@"; do [ "$arg" = "--uninstall" ] && uninstall=1; done

[ "$(id -u)" -ne 0 ] || die "Run this as the user who will own the memory, not as root." 2

# --- uninstall ---------------------------------------------------------------------------------------------------------
if [ "$uninstall" -eq 1 ]; then
  [ -f "$MARK" ] || die "No headless install at $DEST (CICADA_DIR names another folder?)."
  CICADA_REPO="$DEST/app" bash "$DEST/app/scripts/cicada-setup.sh" "$@"
  link="$HOME/.local/bin/cicada"
  if [ -L "$link" ] && [ "$(readlink "$link")" = "$DEST/app/scripts/cicada" ]; then rm -f "$link"; fi
  rm -rf "$DEST"
  ok "Removed $DEST. Your memory folder and ~/.cicada are kept."
  exit 0
fi

# --- this machine ------------------------------------------------------------------------------------------------------
[ -x "$BUNDLE/python/bin/python3.12" ] && [ -f "$BUNDLE/app/install.sh" ] \
  || die "Run ./install from the unpacked cicada-headless folder."
VERSION="$(tr -d '[:space:]' < "$BUNDLE/VERSION")"
case "$(basename "$BUNDLE")" in
  *-linux-x86_64) want="Linux x86_64" ;;
  *-linux-arm64)  want="Linux aarch64" ;;
  *-macos-arm64)  want="Darwin arm64" ;;
  *) want="" ;;
esac
have="$(uname -s) $(uname -m)"
[ "$have" = "Linux arm64" ] && have="Linux aarch64"
[ -z "$want" ] || [ "$want" = "$have" ] || die "This bundle is for $want; this machine is $have. Download the one for $have." 2

missing=()
command -v git  >/dev/null 2>&1 || missing+=("git")
command -v curl >/dev/null 2>&1 || missing+=("curl")
if [ "${#missing[@]}" -gt 0 ]; then
  die "Install ${missing[*]} first (apt install ${missing[*]} · dnf install ${missing[*]}), then run ./install again. Nothing was installed." 2
fi
if [ "$(uname -s)" = "Linux" ]; then
  glibc="$(getconf GNU_LIBC_VERSION 2>/dev/null | awk '{print $2}')"
  if [ -z "$glibc" ]; then
    die "This bundle needs glibc (Debian, Ubuntu, Fedora, Raspberry Pi OS, ...); musl systems such as Alpine can't run it." 2
  fi
  if [ "$(printf '%s\n2.28\n' "$glibc" | sort -V | head -n1)" != "2.28" ]; then
    die "This bundle needs glibc 2.28 or newer (Debian 10+, Ubuntu 20.04+, RHEL 8+); this machine has $glibc." 2
  fi
  if [ -z "${CICADA_API_BASE:-}" ] && ! systemctl --user show-environment >/dev/null 2>&1; then
    warn "systemd's user manager isn't reachable from this shell, so the background service can't be installed."
    warn "Log in as $(id -un) directly (SSH, not su/sudo); or have an admin run 'sudo loginctl enable-linger $(id -un)' and then: export XDG_RUNTIME_DIR=/run/user/\$(id -u)"
    die "Nothing was installed." 2
  fi
fi

# --- the code ----------------------------------------------------------------------------------------------------------
if [ -e "$DEST" ] && [ ! -f "$MARK" ]; then
  die "$DEST exists and isn't a headless install of Cicada; it was left alone. Set CICADA_DIR to another folder." 2
fi
current=""
[ -f "$MARK" ] && current="$(tr -d '[:space:]' < "$MARK")"
if [ "$current" = "$VERSION" ] && [ -x "$DEST/app/api/.venv/bin/python" ]; then
  ok "Cicada $VERSION is already installed in $DEST"
else
  say "Installing Cicada $VERSION into ${DEST}…"
  mkdir -p "$DEST"
  stage="$DEST/.incoming.$$"
  old="$DEST/.previous.$$"
  rm -rf "$stage" "$old"
  trap 'rm -rf "$stage"' EXIT
  mkdir -p "$stage"
  cp -R "$BUNDLE/python" "$BUNDLE/app" "$stage/"
  mkdir -p "$old"
  # Settings the person or install.sh wrote into the old tree come across (api/.env holds their choices).
  if [ -f "$DEST/app/api/.env" ]; then cp -p "$DEST/app/api/.env" "$stage/app/api/.env"; fi
  for part in python app; do
    if [ -e "$DEST/$part" ]; then mv "$DEST/$part" "$old/$part"; fi
    mv "$stage/$part" "$DEST/$part"
  done
  rm -rf "$old"
  # The environment the launchers and the service run: the bundle's Python, its packages already in place.
  "$DEST/python/bin/python3.12" -m venv --without-pip --system-site-packages "$DEST/app/api/.venv"
  "$DEST/app/api/.venv/bin/python" -B -c 'import fastapi, onnxruntime, sqlite_vec' \
    || die "The installed Python can't load its packages; please report this with the output above."
  printf '%s\n' "$VERSION" > "$MARK"
  ok "Code and Python environment in $DEST ${current:+(was $current)}"
fi

# --- install.sh: search model, memory folder, hooks, MCP, the service, ~/.local/bin/cicada ------------------------------
has_cli=0
for arg in "$@"; do [ "$arg" = "--cli" ] && has_cli=1; done
args=("$@")
[ "$has_cli" -eq 1 ] || args+=("--cli")
if [ "$current" = "$VERSION" ]; then
  # The same version: install.sh alone fills in what is missing and leaves a running backend as it is.
  CICADA_REPO="$DEST/app" CICADA_LOG_DIR="${CICADA_LOG_DIR:-${CICADA_HOME:-$HOME/.cicada}/logs}" \
    bash "$DEST/app/install.sh" "${args[@]}"
else
  # A new version: cicada-setup.sh also restarts a running service of this install on the new code.
  CICADA_REPO="$DEST/app" bash "$DEST/app/scripts/cicada-setup.sh" "${args[@]}"
fi

if [ "$(uname -s)" = "Linux" ] && command -v loginctl >/dev/null 2>&1 \
    && [ "$(loginctl show-user "$(id -un)" --property=Linger --value 2>/dev/null || true)" != "yes" ]; then
  echo
  echo "  linger: off — the backend stops when you log out; to keep it running: sudo loginctl enable-linger $(id -un)"
fi
case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) echo "  PATH:   add ~/.local/bin to your PATH to run 'cicada' (export PATH=\"\$HOME/.local/bin:\$PATH\")" ;;
esac
