#!/usr/bin/env bash
# Put a built (and, for a release, stapled) Cicada.app into the DMG people download (G182): the app, a link to
# /Applications to drag it onto, and the website's green light behind them (dmg/background.png, drawn by
# dmg/make_background.py). The updater and the Homebrew cask keep using the zip; this is the browser download.
#
#   make-dmg.sh <Cicada.app> <out.dmg>
#
# env CICADA_SIGN_IDENTITY   sign the DMG with this identity (a Developer ID for a release); unset or "-": unsigned
#     CICADA_SIGN_KEYCHAIN   the keychain holding it (CI's throwaway one)
#
# Built with dmgbuild, pinned by hash in dmg/requirements.lock and installed into a throwaway venv: it writes the
# window's layout straight into .DS_Store, so no Finder scripting runs and nothing can wait on a permission prompt.
# Then the image is checked as a downloader gets it: it verifies, mounts read-only, holds exactly Cicada.app and the
# Applications link, carries its background, and the app inside is the same signed code as the app given.
# Notarizing it is notarize.sh's job (it takes a .dmg too).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
APP="${1:?usage: make-dmg.sh <Cicada.app> <out.dmg>}"; APP="${APP%/}"
OUT="${2:?usage: make-dmg.sh <Cicada.app> <out.dmg>}"
IDENTITY="${CICADA_SIGN_IDENTITY:--}"
UV="${UV:-uv}"

die() { echo "✗ $*" >&2; exit 1; }
[ -d "$APP/Contents/MacOS" ] || die "not an app bundle: $APP"
[ "$(basename "$APP")" = "Cicada.app" ] || die "the app must be named Cicada.app (the window's layout names it)"
case "$OUT" in *.dmg) ;; *) die "the output must end in .dmg: $OUT" ;; esac

WORK="$(mktemp -d)"
MOUNT=""
cleanup() {
  [ -z "$MOUNT" ] || hdiutil detach -quiet "$MOUNT" 2>/dev/null || hdiutil detach -quiet -force "$MOUNT" 2>/dev/null || true
  rm -rf "$WORK"
}
trap cleanup EXIT

"$UV" venv -q --python 3.12 "$WORK/venv"
"$UV" pip install -q --python "$WORK/venv/bin/python" --require-hashes --no-deps --only-binary :all: \
  -r "$HERE/dmg/requirements.lock"

rm -f "$OUT"
mkdir -p "$(dirname "$OUT")"
# -I: the venv's Python ignores the environment and the current folder.
"$WORK/venv/bin/python" -I -m dmgbuild -s "$HERE/dmg/settings.py" -D "app=$APP" -D "here=$HERE/dmg" \
  Cicada "$OUT" > "$WORK/dmgbuild.log" 2>&1 || { tail -30 "$WORK/dmgbuild.log" >&2; die "dmgbuild failed"; }

if [ "$IDENTITY" != "-" ]; then
  kc=(); [ -z "${CICADA_SIGN_KEYCHAIN:-}" ] || kc=(--keychain "$CICADA_SIGN_KEYCHAIN")
  codesign --sign "$IDENTITY" ${kc[@]+"${kc[@]}"} --timestamp "$OUT"
  codesign --verify --strict "$OUT"
fi

# As a downloader gets it.
hdiutil verify -quiet "$OUT" || die "the image does not verify"
MOUNT="$WORK/mnt"; mkdir -p "$MOUNT"
hdiutil attach -quiet -readonly -nobrowse -noautoopen -mountpoint "$MOUNT" "$OUT" || { MOUNT=""; die "the image does not mount"; }
listed="$(cd "$MOUNT" && ls -A | grep -v -E '^\.(fseventsd|Trashes|DS_Store|background\.tiff?|background\.png|VolumeIcon\.icns)$' | sort | tr '\n' ' ')"
[ "$listed" = "Applications Cicada.app " ] || die "the image holds: $listed (expected Cicada.app and Applications)"
[ "$(readlink "$MOUNT/Applications")" = "/Applications" ] || die "Applications is not a link to /Applications"
[ -s "$MOUNT/.DS_Store" ] || die "no window layout (.DS_Store)"
ls "$MOUNT"/.background.* > /dev/null 2>&1 || die "no background picture"
cdhash() { codesign -dvvv "$1" 2>&1 | sed -n 's/^CDHash=//p'; }
[ -n "$(cdhash "$APP")" ] && [ "$(cdhash "$MOUNT/Cicada.app")" = "$(cdhash "$APP")" ] \
  || die "the app in the image is not the same signed code as $APP"
if xcrun stapler validate -q "$APP" 2>/dev/null; then
  xcrun stapler validate -q "$MOUNT/Cicada.app" || die "the app was stapled, its copy in the image is not"
fi
hdiutil detach -quiet "$MOUNT"; MOUNT=""

signed="unsigned"; [ "$IDENTITY" = "-" ] || signed="signed"
echo "✓ $(basename "$OUT"): Cicada.app and Applications over the background, $signed, $(du -h "$OUT" | cut -f1 | tr -d ' ')"
