#!/usr/bin/env bash
#
# End-to-end test of a Linux headless bundle (scripts/release/build-server-bundle.sh, G181) in Docker, on real
# systemd, on clean images of several distributions. CI runs it on each architecture's runner
# (.github/workflows/downloads.yml); it needs Docker and the bundle built for this machine's architecture.
#
#   scripts/dev/test-headless-bundle.sh <cicada-headless-...-linux-<arch>.tar.gz> [debian ubuntu ubuntu22 fedora]
#
# For each distro, as a plain user with no uv, no compiler and no Go on the machine:
#   1. ./install: the unit is active, /healthz answers on 127.0.0.1 only, `cicada status` works, the token file is
#      0600 and its value was never printed, no torch;
#   2. ./install again: a no-op (the backend keeps its PID);
#   3. a newer bundle (the same one, its version raised): the code moves, api/.env is carried across, the backend
#      restarts on it;
#   4. ./install --uninstall: unit, hooks, command and code are gone; the memory folder and ~/.cicada stay.
# PyPI is never asked; the search model's host is. Every container and image it creates is removed on exit.
set -euo pipefail

TARBALL="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
shift
DISTROS=("$@")
[ "${#DISTROS[@]}" -gt 0 ] || DISTROS=(debian ubuntu ubuntu22 fedora)
WORK="$(mktemp -d "${TMPDIR:-/tmp}/cicada-bundle-it.XXXXXX")"
CACHE="${CICADA_TEST_CACHE:-$WORK/cache}"
mkdir -p "$CACHE" && chmod 777 "$CACHE"
CREATED=()
cleanup() {
  for c in "${CREATED[@]+"${CREATED[@]}"}"; do
    docker rm -f "cicada-bt-$c" >/dev/null 2>&1 || true
    docker rmi -f "cicada-bt-$c:test" >/dev/null 2>&1 || true
  done
  rm -rf "$WORK" 2>/dev/null || true   # the container user's cache files; the runner is thrown away
}
trap cleanup EXIT

# --- the bundle, and a "newer" copy of it ----------------------------------------------------------------------------
mkdir -p "$WORK/srv"
tar -xzf "$TARBALL" -C "$WORK/srv"
name="$(basename "$TARBALL" .tar.gz)"
version="$(tr -d '[:space:]' < "$WORK/srv/$name/VERSION")"
next="90.0.$(( RANDOM % 100 ))"
next_name="${name/$version/$next}"
cp -R "$WORK/srv/$name" "$WORK/srv/$next_name"
printf '%s\n' "$next" > "$WORK/srv/$next_name/VERSION"
mv "$WORK/srv/$name" "$WORK/srv/current"
mv "$WORK/srv/$next_name" "$WORK/srv/newer"
# The folder name carries the platform the installer checks; keep it under a fixed parent.
mkdir -p "$WORK/srv/a" "$WORK/srv/b"
mv "$WORK/srv/current" "$WORK/srv/a/$name"
mv "$WORK/srv/newer" "$WORK/srv/b/$next_name"
printf 'A=%s\nB=%s\nNEXT=%s\n' "/srv/a/$name" "/srv/b/$next_name" "$next" > "$WORK/srv/paths.env"

cat > "$WORK/srv/checks.sh" <<'CHECKS'
#!/bin/bash
set -uo pipefail
export XDG_RUNTIME_DIR="/run/user/$(id -u)" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus"
export CICADA_RELEASE_CACHE=/cache/model PATH="/usr/local/bin:/usr/bin:/bin"
. /srv/paths.env
fail() { echo "FAIL: $*"; exit 1; }
pass() { echo "PASS: $*"; }
pid() { systemctl --user show -p MainPID --value cicada-backend.service; }
healthy() { for _ in $(seq 1 60); do curl -fsS http://127.0.0.1:8000/healthz 2>/dev/null | grep -q '"status"' && return 0; sleep 1; done; return 1; }
DEST=~/.local/share/cicada-headless
for tool in uv gcc cc go pip pip3; do command -v "$tool" >/dev/null 2>&1 && fail "$tool is on this machine; the test needs a clean one"; done

# The bundle sits read-only under /srv: copy it as a download would be unpacked.
mkdir -p ~/a ~/b && cp -R "$A" ~/a/ && cp -R "$B" ~/b/
a=~/a/"$(basename "$A")"; b=~/b/"$(basename "$B")"

# 1. install
start=$(date +%s)
"$a/install" > ~/install1.log 2>&1 || { tail -40 ~/install1.log; fail "first install"; }
echo "first install took $(( $(date +%s) - start )) s"
healthy || fail "/healthz"
systemctl --user is-active --quiet cicada-backend.service || fail "unit not active"
listen="$(awk '$4 == "0A" && $2 ~ /:1F40$/ {print $2}' /proc/net/tcp /proc/net/tcp6 | sort -u | tr '\n' ' ')"
[ "$listen" = "0100007F:1F40 " ] || fail "port 8000 listens on '$listen', not 127.0.0.1 only"
~/.local/bin/cicada status > ~/status.txt 2>&1 || { cat ~/status.txt; fail "cicada status"; }
token=~/.cicada/api_token
[ -f "$token" ] || fail "no backend token"
[ "$(stat -c %a "$token")" = "600" ] || fail "token mode $(stat -c %a "$token")"
grep -qF -e "$(cat "$token")" ~/install1.log ~/status.txt && fail "the token value was printed"
[ -d ~/cicada/memory/.git ] || fail "memory folder is not a git repo"
[ -e "$DEST/python/lib/python3.12/site-packages/torch" ] && fail "torch is installed"
grep -q "$DEST/app/api/.venv/bin/python" ~/.config/systemd/user/cicada-backend.service || fail "the unit runs another Python"
[ -x "$DEST/app/tailnet/bin/cicada-tailnet" ] || fail "no tailnet node"
echo "installed size: $(du -sh "$DEST" | cut -f1)"
pass "installed: unit active, loopback only, CLI works, token 0600 and never printed, no torch, no uv/compiler needed"

# 2. again: a no-op
p1="$(pid)"
"$a/install" > ~/install2.log 2>&1 || { tail -40 ~/install2.log; fail "re-run"; }
[ "$(pid)" = "$p1" ] || fail "re-run restarted the backend"
pass "re-run is a no-op (backend PID $p1 kept)"

# 3. a newer bundle
echo "CICADA_TEST_MARK=kept" >> "$DEST/app/api/.env"
"$b/install" > ~/install3.log 2>&1 || { tail -40 ~/install3.log; fail "update"; }
[ "$(tr -d '[:space:]' < "$DEST/.cicada-headless")" = "$NEXT" ] || fail "the install mark did not move to $NEXT"
[ "$(tr -d '[:space:]' < "$DEST/app/VERSION")" = "$(tr -d '[:space:]' < "$b/app/VERSION")" ] || fail "code did not move"
grep -q "^CICADA_TEST_MARK=kept" "$DEST/app/api/.env" || fail "api/.env was not carried across"
healthy || fail "/healthz after the update"
[ "$(pid)" != "$p1" ] || fail "update did not restart the backend"
ls -a "$DEST" | grep -q '^\.\(incoming\|previous\)' && fail "staging folders left behind"
pass "update to $NEXT restarted the backend on the new code and kept api/.env"

# 4. uninstall
"$b/install" --uninstall > ~/uninstall.log 2>&1 || { cat ~/uninstall.log; fail "uninstall"; }
systemctl --user is-active --quiet cicada-backend.service && fail "unit still active"
[ ! -e ~/.config/systemd/user/cicada-backend.service ] || fail "unit file left"
[ ! -e "$DEST" ] || fail "code left"
[ ! -L ~/.local/bin/cicada ] || fail "command left"
grep -q "capture.py\|recall.py" ~/.claude/settings.json 2>/dev/null && fail "hooks left"
[ -d ~/cicada/memory/.git ] || fail "memory removed"
[ -f ~/.cicada/api_token ] || fail "~/.cicada removed"
curl -fsS http://127.0.0.1:8000/healthz >/dev/null 2>&1 && fail "backend still answering"
pass "uninstall removed service, hooks, command and code; kept the memory and ~/.cicada"
echo "ALL PASSED"
CHECKS
chmod -R a+rwX "$WORK/srv"
chmod 755 "$WORK/srv/checks.sh" "$WORK/srv/a/$name/install" "$WORK/srv/b/$next_name/install"

dockerfile() {
  case "$1" in
    debian) printf 'FROM debian:12\nRUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq systemd systemd-sysv dbus dbus-user-session git curl ca-certificates >/dev/null && apt-get clean && rm -rf /var/lib/apt/lists/*\n' ;;
    ubuntu) printf 'FROM ubuntu:24.04\nRUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq systemd systemd-sysv dbus dbus-user-session git curl ca-certificates >/dev/null && apt-get clean && rm -rf /var/lib/apt/lists/*\n' ;;
    ubuntu22) printf 'FROM ubuntu:22.04\nRUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq systemd systemd-sysv dbus dbus-user-session git curl ca-certificates >/dev/null && apt-get clean && rm -rf /var/lib/apt/lists/*\n' ;;
    # A container's PAM can't read the account for systemd's user manager (unix_chkpwd: "could not obtain user
    # info"); a real Fedora login can. The test image alone lets that account check pass.
    fedora) printf 'FROM fedora:41\nRUN dnf -y -q install systemd dbus dbus-broker git-core curl ca-certificates procps-ng >/dev/null && dnf clean all\nRUN f=/etc/pam.d/systemd-user; [ -f $f ] || cp /usr/lib/pam.d/systemd-user $f; sed -i "1i account sufficient pam_permit.so" $f\n' ;;
    *) echo "unknown distro $1" >&2; exit 2 ;;
  esac
  printf 'RUN useradd -m -s /bin/bash alice-example\nSTOPSIGNAL SIGRTMIN+3\nCMD ["/sbin/init"]\n'
}

status=0
for d in "${DISTROS[@]}"; do
  echo "=== $d ==="
  CREATED+=("$d")
  dockerfile "$d" | docker build -q -t "cicada-bt-$d:test" - >/dev/null
  docker run -d --name "cicada-bt-$d" --privileged --cgroupns=host -v /sys/fs/cgroup:/sys/fs/cgroup:rw \
    --tmpfs /run --tmpfs /run/lock -v "$WORK/srv:/srv:ro" -v "$CACHE:/cache" "cicada-bt-$d:test" >/dev/null
  for _ in $(seq 1 30); do
    docker exec "cicada-bt-$d" systemctl is-system-running 2>/dev/null | grep -qE 'running|degraded' && break
    sleep 1
  done
  docker exec "cicada-bt-$d" loginctl enable-linger alice-example
  uid="$(docker exec "cicada-bt-$d" id -u alice-example)"
  for _ in $(seq 1 20); do docker exec "cicada-bt-$d" test -S "/run/user/$uid/bus" && break; sleep 1; done
  if docker exec -u alice-example -w /home/alice-example "cicada-bt-$d" /srv/checks.sh; then
    echo "=== $d: passed ==="
  else
    echo "=== $d: FAILED ==="
    docker exec "cicada-bt-$d" sh -c "systemctl is-system-running; loginctl list-users --no-legend; systemctl status user@$uid --no-pager 2>&1 | tail -15; ls -la /run/user/$uid 2>&1 | head" || true
    docker exec -u alice-example "cicada-bt-$d" bash -c 'tail -30 ~/.cicada/logs/backend.err.log 2>/dev/null; tail -30 ~/.local/share/cicada-headless/app/logs/backend.err.log 2>/dev/null' || true
    status=1
  fi
done
exit "$status"
