#!/usr/bin/env bash
# Assemble the release app's backend (G182): a relocatable CPython 3.12, the
# release dependency set (no torch), Cicada's own code, a portable git and the
# bundled embedding model, into one directory that bundle.sh --with-backend
# copies to Cicada.app/Contents/Resources/backend.
#
# Nothing here is writable at runtime: the app is signed, so a byte written
# inside it breaks the seal. No bytecode ships (it would be ~60 MB); the
# launchers set PYTHONPYCACHEPREFIX to ~/.cicada/cache/pycache, so Python
# compiles each module once, outside the app. Everything the backend writes
# lives under ~/.cicada and the bank.
#
# Usage: scripts/release/build-backend.sh [OUT_DIR]
#   OUT_DIR   default: app/CicadaApp/.build/release-backend/backend
# Env:
#   CICADA_RELEASE_CACHE   download cache (default ~/Library/Caches/cicada-release)
#   UV                     the uv binary (default: uv on PATH)
# arm64 only (the owner's decision, 2026-10-05).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
OUT="${1:-$REPO/app/CicadaApp/.build/release-backend/backend}"
CACHE="${CICADA_RELEASE_CACHE:-$HOME/Library/Caches/cicada-release}"
UV="${UV:-uv}"
PY_MM="3.12"
# The build's own Python calls must not leave bytecode in the tree either.
export PYTHONDONTWRITEBYTECODE=1

# shellcheck source=inputs.env
. "$HERE/inputs.env"

step() { printf '  \033[36m→\033[0m %s\n' "$1"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$1"; }
die()  { printf '  \033[31m✗\033[0m %s\n' "$1" >&2; exit 1; }

[ "$(uname -m)" = "arm64" ] || die "the release backend is built on Apple silicon (arm64) only"
command -v "$UV" >/dev/null 2>&1 || die "uv is needed to install the dependency set (https://docs.astral.sh/uv/)"

# fetch URL SHA256 NAME -> prints the cached path; a hash mismatch is fatal and the file is dropped.
fetch() {
  local url="$1" sha="$2" name="$3" path
  path="$CACHE/$name"
  mkdir -p "$CACHE"
  if [ ! -f "$path" ] || [ "$(shasum -a 256 "$path" | cut -d' ' -f1)" != "$sha" ]; then
    curl -fsSL --retry 3 -o "$path.part" "$url" || die "download failed: $url"
    mv "$path.part" "$path"
  fi
  if [ "$(shasum -a 256 "$path" | cut -d' ' -f1)" != "$sha" ]; then
    rm -f "$path"
    die "sha256 mismatch for $name — refusing to build with it"
  fi
  printf '%s' "$path"
}

rm -rf "$OUT"
mkdir -p "$OUT"/{app,bin,models}

# --- 1. CPython ---------------------------------------------------------------
step "CPython $PY_MM (python-build-standalone)…"
tar -xzf "$(fetch "$PBS_URL" "$PBS_SHA256" "cpython-$PY_MM-arm64.tar.gz")" -C "$OUT"
PY="$OUT/python/bin/python$PY_MM"
STDLIB="$OUT/python/lib/python$PY_MM"
SITE="$STDLIB/site-packages"
# Nothing Cicada runs needs Tk, IDLE, the test suite, pip or headers.
rm -rf "$OUT/python/include" "$OUT/python/share" "$OUT/python/lib/pkgconfig" \
  "$OUT"/python/lib/tcl* "$OUT"/python/lib/tk* "$OUT"/python/lib/itcl* "$OUT"/python/lib/thread* \
  "$OUT"/python/lib/libtcl* "$OUT"/python/lib/libtk* \
  "$STDLIB"/{idlelib,tkinter,turtledemo,ensurepip,lib2to3,pydoc_data,test,turtle.py} \
  "$STDLIB"/lib-dynload/_tkinter* "$STDLIB"/config-*-darwin
rm -rf "$SITE" && mkdir -p "$SITE"
rm -f "$OUT"/python/bin/{pip*,idle*,pydoc*,2to3*,python*-config}
"$PY" - <<'PYCHECK' || die "the bundled Python cannot load SQLite extensions (sqlite-vec needs them)"
import sqlite3
c = sqlite3.connect(":memory:")
c.enable_load_extension(True)
PYCHECK
ok "CPython $("$PY" -c 'import platform; print(platform.python_version())')"

# --- 2. Dependencies ----------------------------------------------------------
step "Dependencies (requirements.lock, wheels only, hashes checked)…"
"$UV" pip install -q --target "$SITE" --python "$PY" --only-binary :all: --require-hashes --no-deps \
  --python-platform aarch64-apple-darwin -r "$HERE/requirements.lock"
# Never in a release: the developer-only embedder and what it drags in.
for banned in torch sentence_transformers transformers; do
  [ ! -e "$SITE/$banned" ] || die "$banned is in the release set — it must stay out (G182)"
done
# What no code path imports at runtime: test suites, type stubs, litellm's proxy
# web UI, onnxruntime's graph tools and hf_xet (huggingface_hub falls back to plain
# HTTPS without it). sympy and mpmath stay: coremltools imports them (EmbeddingGemma 2).
find "$SITE" -type d \( -name tests -o -name test \) -prune -exec rm -rf {} +
find "$SITE" -name '*.pyi' -delete
rm -rf "$SITE/litellm/proxy/_experimental/out" "$SITE/litellm/proxy/swagger" \
  "$SITE/onnxruntime/transformers" "$SITE/onnxruntime/quantization" "$SITE/onnxruntime/tools" \
  "$SITE"/hf_xet "$SITE"/hf_xet-*.dist-info "$SITE"/bin
cat > "$SITE/sitecustomize.py" <<'PY'
# Cicada (G182): the optional larger search model's packages live in ~/.cicada/extras,
# outside the signed app. Appended after the bundled site-packages, so a shared package
# always resolves to the bundled copy.
import os
import site

_extras = os.environ.get("CICADA_EXTRAS_SITE", "")
if _extras and os.path.isdir(_extras):
    site.addsitedir(_extras)
PY
ok "$(find "$SITE" -maxdepth 1 -name '*.dist-info' | wc -l | tr -d ' ') packages"

# --- 3. Cicada's code -----------------------------------------------------------
# Tracked files only, so an untracked api/.env (a person's keys) can never ride along.
step "Cicada's code…"
(cd "$REPO" && git ls-files -z -- api mcp skills SKILL.md VERSION LICENSE scripts/install-backend-agent.sh \
  | tr '\0' '\n' \
  | grep -Ev '^api/tests/|^api/\.env|^api/uv\.lock$|^api/\.python-version$|^api/\.gitignore$|^api/routers/\.gitignore$|^mcp/mcp_config\.json$' \
  | while IFS= read -r f; do [ -f "$f" ] && printf '%s\0' "$f"; done \
  | xargs -0 tar -cf - ) | tar -xf - -C "$OUT/app"
for shipped in predicates-seed.yaml extras-requirements.lock embeddinggemma-2.lock.json; do
  [ -f "$OUT/app/api/data/$shipped" ] || die "api/data/$shipped missing from the bundle"
done
# The web UI's graph is the Mac app's own graph.js and its d3 (G187), served from api/web/graph.
mkdir -p "$OUT/app/api/web/graph"
cp "$REPO"/app/CicadaApp/Sources/CicadaApp/Resources/graph/*.js "$OUT/app/api/web/graph/"
[ -f "$OUT/app/api/web/graph/graph.js" ] || die "the graph missing from the bundle"
[ -f "$OUT/app/VERSION" ] || die "VERSION missing from the bundle"
ok "version $(cat "$OUT/app/VERSION")"

# --- 3b. Cicada's tailnet node (ruling 51g) ------------------------------------
# The embedded Tailscale node (tailnet/, Go): built from the pinned go.mod/go.sum, never fetched prebuilt.
step "the tailnet node…"
command -v go >/dev/null 2>&1 || die "Go is needed to build the tailnet node (tailnet/go.mod names the version)"
# Log upload, the peer API and router port mapping are compiled out (tailnet/build-tags).
(cd "$REPO/tailnet" && CGO_ENABLED=0 GOOS=darwin GOARCH=arm64 go build -tags "$(cat build-tags)" -trimpath \
  -ldflags="-s -w" -o "$OUT/bin/cicada-tailnet" .)
[ -x "$OUT/bin/cicada-tailnet" ] || die "the tailnet node did not build"
ok "cicada-tailnet $(du -h "$OUT/bin/cicada-tailnet" | cut -f1)"

# --- 3c. The Secure Enclave helper (G281) --------------------------------------
# One Swift file on Apple's CryptoKit, no dependency. Off until the person seals their keys in Settings.
step "the Enclave helper…"
xcrun swiftc -O -target arm64-apple-macos14 -o "$OUT/bin/cicada-enclave" "$REPO/enclave/main.swift"
[ -x "$OUT/bin/cicada-enclave" ] || die "the Enclave helper did not build"
ok "cicada-enclave $(du -h "$OUT/bin/cicada-enclave" | cut -f1)"

# --- 4. git -------------------------------------------------------------------
step "git $GIT_VERSION (dugite-native)…"
mkdir -p "$OUT/git"
tar -xzf "$(fetch "$GIT_URL" "$GIT_SHA256" "dugite-native-$GIT_VERSION-arm64.tar.gz")" -C "$OUT/git"
# Keep git itself; drop Git Credential Manager (.NET), git-lfs, scalar and the
# server-side programs a personal bank never runs.
(
  cd "$OUT/git/libexec/git-core"
  find . -maxdepth 1 -mindepth 1 ! -name 'git' ! -name 'git-*' ! -name mergetools -exec rm -rf {} +
  rm -rf git-credential-manager* git-lfs git-daemon git-imap-send git-http-backend git-http-push git-shell \
    git-gui git-gui--askpass git-citool
)
rm -rf "$OUT/git/bin/scalar" "$OUT/git/share/bash-completion"
cp "$(fetch "$GIT_COPYING_URL" "$GIT_COPYING_SHA256" "git-$GIT_VERSION-COPYING")" "$OUT/git/COPYING"
cat > "$OUT/git/SOURCE.md" <<EOF
# git $GIT_VERSION, bundled with Cicada

Git is free software under the GNU General Public License, version 2 (see COPYING).
This copy is the macOS arm64 build of dugite-native, unmodified apart from files
removed to save space (Git Credential Manager, git-lfs, scalar, git-daemon,
git-imap-send, git-http-backend, git-http-push, git-shell).

- Binary: $GIT_URL
- Build scripts: https://github.com/desktop/dugite-native
- Git source for this version: https://github.com/git/git/tree/v$GIT_VERSION
  (and https://mirrors.edge.kernel.org/pub/software/scm/git/git-$GIT_VERSION.tar.xz)
EOF
ok "git $(env GIT_EXEC_PATH="$OUT/git/libexec/git-core" "$OUT/git/bin/git" --version | awk '{print $3}')"

# --- 5. The embedding model ------------------------------------------------------
# The same script a developer checkout runs (`make embedding-model`): one reader of the pins.
step "Embedding model ($MODEL_ID)…"
MODEL_OUT="$(CICADA_RELEASE_CACHE="$CACHE" /bin/bash "$REPO/scripts/fetch-embedding-model.sh" "$OUT/models")" \
  || die "the embedding model could not be fetched"
ok "$(du -sh "$MODEL_OUT" | cut -f1)"

# --- 6. Launchers ---------------------------------------------------------------
# The app writes ~/.cicada/bin/cicada-{backend,mcp,hook,python} and `cicada` pointing at these; agents
# and launchd only ever see the stable ~/.cicada/bin paths. One writer, shared with the tests (G180).
step "Launchers…"
/bin/bash "$HERE/write-launchers.sh" "$OUT/bin"
ok "bin/: $(ls "$OUT/bin" | tr '\n' ' ')"

# --- 7. Bytecode, manifest, cleanup --------------------------------------------------
step "Checking the assembled backend…"
# A throwaway home and bank: the import check must never touch the builder's own ~/.cicada or memory.
CHECK_HOME="$(mktemp -d)"
CICADA_HOME="$CHECK_HOME/home" CICADA_MEMORY_PATH="$CHECK_HOME/bank" CICADA_CAPTURE=off \
  "$OUT/bin/cicada-python" - <<'PYCHECK' || die "the assembled backend does not import"
import api.main, sqlite_vec, onnxruntime, tokenizers, certifi, pypdfium2, pyrage, resvg_py  # noqa: F401
from api.version import __version__
print(f"    imports ok · version {__version__}")
# Telegram's client loads with its AES as the release carries it: cryptg's wheel, pyaes as source (#504 review B5).
from api.services import telegram_port
telegram_port.load_telethon()
import telethon.crypto.aes as _tg_aes
assert _tg_aes.cryptg is not None, "cryptg is not in the bundle"
print("    telegram client ok")
# One real SVG icon drawn the way the backend draws it: a child of THIS Python, `-I`, empty environment, no new file
# descriptor (api/services/svg_raster.py) — so a bundle whose renderer cannot load in that child fails here, not later.
import asyncio
from api.services import svg_raster
_svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" fill="#c33"/></svg>'
assert svg_raster.png_is_icon(asyncio.run(svg_raster.svg_to_png(_svg)) or b""), "the SVG icon renderer did not draw"
print("    svg icon renderer ok")
# The page reader's second extractor answers "" when it cannot load, so a bundle without it would only read less.
from api.services import page_text
_said = "The harbour council met on Tuesday to agree the new timetable for the island ferry. " * 3
assert _said.strip() in page_text._second(f"<html><body><main></main><div><p>{_said}</p></div></body></html>"), \
    "the page extractor did not read"
print("    page extractor ok")
PYCHECK
rm -rf "$CHECK_HOME"
# No bytecode in the app (see the header); the check above wrote its own under CHECK_HOME.
find "$OUT" -name '__pycache__' -type d -prune -exec rm -rf {} +
cat > "$OUT/manifest.json" <<EOF
{
  "version": "$(cat "$OUT/app/VERSION" | tr -d '[:space:]')",
  "python": "$("$PY" -c 'import platform; print(platform.python_version())')",
  "python_source": "$PBS_URL",
  "git": "$GIT_VERSION",
  "git_source": "$GIT_URL",
  "embedding_model": "$MODEL_ID",
  "embedding_model_source": "$MODEL_SOURCE",
  "commit": "$(cd "$REPO" && git rev-parse HEAD 2>/dev/null || echo unknown)"
}
EOF
xattr -cr "$OUT" 2>/dev/null || true
ok "backend assembled at $OUT ($(du -sh "$OUT" | cut -f1))"
