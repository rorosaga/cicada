#!/usr/bin/env bash
# Build the headless bundle (G181, G182): the backend, the MCP server and the `cicada` command with their own
# relocatable CPython 3.12 and the server's dependency set already installed, for the machine this runs on
# (Linux x86_64 or arm64, macOS arm64). One tarball the person unpacks and installs with `./install`: no uv, no
# compiler and no PyPI on their machine (git and curl are still needed; the search model downloads at install).
#
#   scripts/release/build-server-bundle.sh [OUT_DIR]      (default: dist/)
#
# Writes OUT_DIR/cicada-headless-<version>-<os>-<arch>.tar.gz and prints its path. Built natively: CI runs it on a
# runner of each architecture (.github/workflows/downloads.yml), so the bundle's own Python is what checks it.
#
# The dependency set is the one scripts/sync-server-env.sh installs on a server and the Homebrew formula on a Mac:
# every package api/uv.lock pins, at the lock's versions and hashes, minus sentence-transformers and what only it
# needs (torch, CUDA). Wheels only; pyaes (sdist only) is vendored in api/vendor, as in the app.
#
# Env: CICADA_RELEASE_CACHE  download cache (default ~/.cache/cicada-release, ~/Library/Caches/... on a Mac)
#      UV                    the uv binary (default: uv on PATH)
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
OUT_DIR="${1:-$REPO/dist}"
UV="${UV:-uv}"
PY_MM="3.12"
export PYTHONDONTWRITEBYTECODE=1

# shellcheck source=inputs.env
. "$HERE/inputs.env"

step() { printf '  \033[36m→\033[0m %s\n' "$1"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$1"; }
die()  { printf '  \033[31m✗\033[0m %s\n' "$1" >&2; exit 1; }

sha256() { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }

case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)  OS=linux; ARCH=x86_64; GOOS=linux;  GOARCH=amd64; PBS="$PBS_LINUX_X86_64_URL"; PBS_SHA="$PBS_LINUX_X86_64_SHA256" ;;
  Linux-aarch64|Linux-arm64) OS=linux; ARCH=arm64; GOOS=linux; GOARCH=arm64; PBS="$PBS_LINUX_ARM64_URL"; PBS_SHA="$PBS_LINUX_ARM64_SHA256" ;;
  Darwin-arm64)  OS=macos; ARCH=arm64; GOOS=darwin; GOARCH=arm64; PBS="$PBS_URL"; PBS_SHA="$PBS_SHA256" ;;
  *) die "no headless bundle for $(uname -s) $(uname -m): Linux x86_64/arm64 and macOS arm64 only" ;;
esac
if [ "$OS" = macos ]; then CACHE="${CICADA_RELEASE_CACHE:-$HOME/Library/Caches/cicada-release}"
else CACHE="${CICADA_RELEASE_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/cicada-release}"; fi
command -v "$UV" >/dev/null 2>&1 || die "uv is needed to build (https://docs.astral.sh/uv/)"
command -v go >/dev/null 2>&1 || die "Go is needed to build the tailnet node (tailnet/go.mod names the version)"

VERSION="$(tr -d '[:space:]' < "$REPO/VERSION")"
NAME="cicada-headless-$VERSION-$OS-$ARCH"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/cicada-bundle.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
OUT="$WORK/$NAME"
mkdir -p "$OUT" "$OUT_DIR" "$CACHE"

# fetch URL SHA256 NAME -> prints the cached path; a hash mismatch is fatal and the file is dropped.
fetch() {
  local url="$1" sha="$2" name="$3" path="$CACHE/$3"
  if [ ! -f "$path" ] || [ "$(sha256 "$path")" != "$sha" ]; then
    curl -fsSL --retry 3 -o "$path.part" "$url" || die "download failed: $url"
    mv "$path.part" "$path"
  fi
  [ "$(sha256 "$path")" = "$sha" ] || { rm -f "$path"; die "sha256 mismatch for $name — refusing to build with it"; }
  printf '%s' "$path"
}

# --- 1. CPython ---------------------------------------------------------------------------------------------------
step "CPython $PY_MM (python-build-standalone, $OS-$ARCH)…"
tar -xzf "$(fetch "$PBS" "$PBS_SHA" "cpython-$PY_MM-$OS-$ARCH.tar.gz")" -C "$OUT"
PY="$OUT/python/bin/python$PY_MM"
STDLIB="$OUT/python/lib/python$PY_MM"
SITE="$STDLIB/site-packages"
rm -rf "$OUT/python/include" "$OUT/python/share" "$OUT/python/lib/pkgconfig" \
  "$OUT"/python/lib/tcl* "$OUT"/python/lib/tk* "$OUT"/python/lib/itcl* "$OUT"/python/lib/thread* \
  "$OUT"/python/lib/libtcl* "$OUT"/python/lib/libtk* \
  "$STDLIB"/{idlelib,tkinter,turtledemo,lib2to3,pydoc_data,test,turtle.py} \
  "$STDLIB"/lib-dynload/_tkinter* "$STDLIB"/config-*
# ensurepip stays: `python -m venv` (the installer's) needs it importable even with --without-pip.
rm -rf "$SITE" && mkdir -p "$SITE"
rm -f "$OUT"/python/bin/{pip*,idle*,pydoc*,2to3*,python*-config}
"$PY" -c 'import sqlite3; c = sqlite3.connect(":memory:"); c.enable_load_extension(True)' \
  || die "the bundled Python cannot load SQLite extensions (sqlite-vec needs them)"
ok "CPython $("$PY" -c 'import platform; print(platform.python_version())')"

# --- 2. Dependencies ------------------------------------------------------------------------------------------------
step "Dependencies (api/uv.lock's server set, wheels only, hashes checked)…"
"$UV" export --directory "$REPO/api" --frozen --no-dev --no-emit-project --prune sentence-transformers \
  --no-emit-package pyaes --quiet -o "$WORK/requirements.txt"
"$UV" pip install -q --target "$SITE" --python "$PY" --only-binary :all: --require-hashes --no-deps \
  -r "$WORK/requirements.txt" || die "a dependency has no wheel for $OS-$ARCH (above)"
for banned in torch sentence_transformers transformers; do
  [ ! -e "$SITE/$banned" ] || die "$banned is in the headless set — it must stay out (G182)"
done
find "$SITE" -type d \( -name tests -o -name test \) -prune -exec rm -rf {} +
find "$SITE" -name '*.pyi' -delete
rm -rf "$SITE/litellm/proxy/_experimental/out" "$SITE/litellm/proxy/swagger" \
  "$SITE/onnxruntime/transformers" "$SITE/onnxruntime/quantization" "$SITE/onnxruntime/tools" \
  "$SITE"/hf_xet "$SITE"/hf_xet-*.dist-info "$SITE"/bin
ok "$(find "$SITE" -maxdepth 1 -name '*.dist-info' | wc -l | tr -d ' ') packages"

# --- 3. Cicada's code -------------------------------------------------------------------------------------------------
# Tracked files only, so an untracked api/.env (a person's keys) can never ride along. The Homebrew formula's set.
step "Cicada's code…"
mkdir -p "$OUT/app"
(cd "$REPO" && git ls-files -z -- api mcp scripts skills SKILL.md VERSION LICENSE README.md install.sh \
  | tr '\0' '\n' \
  | grep -Ev '^api/tests/|^api/\.env$|^mcp/mcp_config\.json$|^scripts/dev/' \
  | while IFS= read -r f; do [ -f "$f" ] && printf '%s\0' "$f"; done \
  | xargs -0 tar -cf - ) | tar -xf - -C "$OUT/app"
for need in install.sh api/.env.example api/main.py mcp/server.py scripts/cicada scripts/cicada-setup.sh; do
  [ -e "$OUT/app/$need" ] || die "$need missing from the bundle"
done
ok "version $VERSION"

# --- 4. The tailnet node (ruling 51g) ---------------------------------------------------------------------------------
step "the tailnet node…"
mkdir -p "$OUT/app/tailnet/bin"
(cd "$REPO/tailnet" && CGO_ENABLED=0 GOOS="$GOOS" GOARCH="$GOARCH" go build -tags "$(cat build-tags)" -trimpath \
  -ldflags="-s -w" -o "$OUT/app/tailnet/bin/cicada-tailnet" .)
[ -x "$OUT/app/tailnet/bin/cicada-tailnet" ] || die "the tailnet node did not build"
ok "cicada-tailnet $(du -h "$OUT/app/tailnet/bin/cicada-tailnet" | cut -f1)"

# --- 5. The installer and the manifest --------------------------------------------------------------------------------
cp "$HERE/headless-install.sh" "$OUT/install"
chmod 755 "$OUT/install"
printf '%s\n' "$VERSION" > "$OUT/VERSION"
cat > "$OUT/README.txt" <<EOF
Cicada $VERSION, headless ($OS $ARCH): the backend, the MCP server and the cicada command.

  ./install                 install for this user (as yourself, not root); run it again to update
  ./install --uninstall     remove the service, hooks and command; your memory and ~/.cicada stay

Needs git and curl$( [ "$OS" = linux ] && printf ', glibc 2.28 or newer and a systemd user manager for the background service'). See
https://github.com/rorosaga/cicada/blob/main/docs/architecture/headless.md
EOF

# --- 6. Smoke test: the bundle's own Python imports the backend, the MCP server and the CLI ----------------------------
step "Smoke test…"
(cd "$OUT/app" && PYTHONPATH="$OUT/app" "$PY" -B -c 'import api.main, api.cli, onnxruntime, sqlite_vec, nacl; print("ok")' >/dev/null) \
  || die "the bundle's Python cannot import the backend"
PYTHONPATH="$OUT/app" "$PY" -B -P -m api.cli --help >/dev/null || die "the cicada command does not start"
find "$OUT" -name __pycache__ -prune -exec rm -rf {} +
ok "imports and --help"

tar -C "$WORK" -czf "$OUT_DIR/$NAME.tar.gz" "$NAME"
ok "$NAME.tar.gz $(du -h "$OUT_DIR/$NAME.tar.gz" | cut -f1)"
echo "$OUT_DIR/$NAME.tar.gz"
