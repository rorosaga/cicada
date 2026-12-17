#!/bin/sh
# Can Cicada's headless set run on a BSD? (G181) Run inside a FreeBSD or OpenBSD VM by
# .github/workflows/downloads.yml (job bsd-probe), as root, from the synced checkout:
#
#   sh scripts/dev/probe-bsd.sh <requirements.txt> <report.md>
#
# requirements.txt is the server set (`uv export ... --prune sentence-transformers --no-hashes`, made on the host:
# uv has no BSD build). PyPI publishes no BSD wheels, so every package with native code builds from source here, or
# comes from the system's own packages (the venv sees them). The probe installs each package alone, so one failure
# names itself and the rest still run, then tries to import the backend and start it on 127.0.0.1 with a scratch
# memory. It writes what built, what didn't and whether /healthz answered. A probe, never a release.
set -u
REQ="$1"
REPORT="$2"
OS="$(uname -s) $(uname -r) $(uname -m)"
PY="$(command -v python3.12 || command -v python3.11 || command -v python3)"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/cicada-probe.XXXXXX")"
command -v timeout >/dev/null 2>&1 || timeout() { shift; "$@"; }
"$PY" -m venv --system-site-packages "$WORK/venv" 2>/dev/null \
  || "$PY" -m venv --system-site-packages --without-pip "$WORK/venv" || { echo "no venv on $OS" > "$REPORT"; exit 1; }
VPY="$WORK/venv/bin/python"
"$VPY" -m pip install -q --upgrade pip setuptools wheel >/dev/null 2>&1 || true

ok_list=""; fail_list=""; skip_list=""
# One requirement per line: "name==version ; marker". pip evaluates the marker itself.
grep -E '^[A-Za-z0-9]' "$REQ" > "$WORK/reqs"
while IFS= read -r line; do
  name="$(printf '%s' "$line" | sed 's/[=;<> ].*//')"
  if "$VPY" - "$line" <<'PY' 2>/dev/null
import sys
try:
    from packaging.requirements import Requirement
except ImportError:
    from pip._vendor.packaging.requirements import Requirement
r = Requirement(sys.argv[1])
sys.exit(0 if (r.marker is None or r.marker.evaluate()) else 1)
PY
  then :; else skip_list="$skip_list $name"; continue; fi
  if "$VPY" -c "import importlib.metadata as m, sys; sys.exit(0 if m.version('$name') else 1)" 2>/dev/null; then
    ok_list="$ok_list $name(system)"; continue
  fi
  if timeout 1200 "$VPY" -m pip install -q --no-cache-dir --no-deps "$line" > "$WORK/$name.log" 2>&1; then
    ok_list="$ok_list $name"
  else
    fail_list="$fail_list $name"
    echo "--- $name"; tail -5 "$WORK/$name.log"
  fi
done < "$WORK/reqs"

# The backend itself, on what did install.
import_result="$(cd "$(dirname "$0")/../.." && PYTHONPATH=. "$VPY" -B -c 'import api.main; print("imports")' 2>&1 | tail -3)"
health="not tried"
if [ "$import_result" = "imports" ]; then
  mkdir -p "$WORK/home" "$WORK/memory"
  (cd "$(dirname "$0")/../.." && HOME="$WORK/home" CICADA_HOME="$WORK/home/.cicada" CICADA_MEMORY_PATH="$WORK/memory" \
    CICADA_TAILNET=off PYTHONPATH=. "$VPY" -m uvicorn api.main:app --host 127.0.0.1 --port 18000 \
    > "$WORK/backend.log" 2>&1 &)
  health="no answer in 120 s"
  i=0
  while [ $i -lt 120 ]; do
    if out="$(curl -fsS http://127.0.0.1:18000/healthz 2>/dev/null)"; then health="answers: $out"; break; fi
    i=$((i + 1)); sleep 1
  done
  [ "$health" = "no answer in 120 s" ] && tail -15 "$WORK/backend.log"
fi

{
  echo "## $OS, Python $("$VPY" -c 'import platform; print(platform.python_version())')"
  echo
  echo "- built or found: $(echo $ok_list | wc -w | tr -d ' ')"
  echo "- failed: $(echo $fail_list | wc -w | tr -d ' ') —${fail_list:- none}"
  echo "- not for this OS (marker): ${skip_list:- none}"
  echo "- import api.main: $import_result"
  echo "- /healthz on 127.0.0.1: $health"
} > "$REPORT"
cat "$REPORT"
