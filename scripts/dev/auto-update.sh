#!/usr/bin/env bash
# Keep this Mac on the latest `dev`: when origin/dev moves, fast-forward this
# checkout, refresh the Python env if its lock changed, restart the launchd
# backend, and rebuild + reinstall ~/Applications/Cicada.app (relaunched only
# if it was running). A developer convenience, run every few minutes by the
# launchd job `scripts/dev/install-auto-update.sh` installs — never by the app.
#
# On Linux (a headless server, G181) the same script runs from a systemd user
# timer the same installer writes: it restarts the systemd user unit
# `scripts/install-backend-service.sh` installs (`CICADA_BACKEND_UNIT`, default
# cicada-backend.service) instead of the launchd agent, keeps the venv's shape
# (a server env stays a server env: `scripts/sync-server-env.sh`), and has no
# app to build — the stamp moves once the backend side is done.
#
# The tailnet node (G132, ruling 51g): when `tailnet/` moved, or the program is missing, the update builds
# `cicada-tailnet` from the pulled commit with `make tailnet`'s tags and flags into `$CICADA_HOME/bin` (the place
# `api/services/tailnet_node.binary()` looks first on a dev install), as a temp file moved over the old one in one
# step, and restarts the backend when the node was running so it starts the new program. No Go is a log line, never
# a failure; a failed build keeps the program already there.
#
# The app build takes the team's machine-wide heavy lock (`bin/heavy`: a directory made with mkdir, owner file
# "<name> <pid>") when its parent folder exists, so an Xcode build never stacks on a worker's (2026-12-05: it did, and
# the Mac overloaded). A held lock defers ONLY the app install: the tick still pulls, syncs the Python env, builds the
# node and restarts the backend for api/mcp changes (workers hold the lock back to back for long suites, and a backend
# fix must not wait behind them), and the installed stamp stays, so the app installs on a later tick. What the backend
# side has already done is kept in logs/.auto-update-backend (the commit it was done for), so a deferred app does not
# restart the backend every tick. An app deferred for 2 hours logs one WARNING line per tick. A `priority`
# file beside the lock names the job whose turn is next: the app gives way to it for its first 2 hours. A lock whose
# holder is gone is cleared. A Mac without that folder is unaffected.
# CICADA_HEAVY_LOCK names another lock path.
#
# It never touches work in progress: it does nothing unless this checkout is ON
# `dev`, has no tracked changes, and can fast-forward. Untracked files are fine.
# It also waits out Sleep, but only what is in flight: while the backend reports a
# running cycle (a paused run's upkeep tail included), a write window or a drain still
# reading, it changes nothing and the next tick retries. A paused run waiting on
# Continue (a top-level `paused` block, its drain idle or null) is NOT in flight: its
# record is a sidecar outside the process (`sleep_paused`, `$CICADA_HOME/sleep/<bank>/
# run.json`) that a restart leaves as it is, an armed continue-after-reset re-arms
# from it, and Continue rebuilds the run from it. Deferring on it held every update
# for a whole day after one failed scheduled run (2026-10-17). CICADA_AUTOUPDATE_FORCE=1
# skips that wait.
#
# A run that is reading makes room (api/services/sleep_update.py): when what waits on dev changes something that runs
# (docs, tests and benchmarks alone never do), the tick asks the backend and defers; the run stops at its next committed
# step, a later tick finds it stopped, asks once more right before anything moves (which holds the run while this works)
# and goes in like any update. The new backend goes on with the run by itself. A tick that asked and restarted nothing
# says it is done, so the run goes on at once instead of when its wait is up. A backend that does not know the question,
# or says "wait" (its last step, an update this run already made room for, too soon after the last), is waited out as
# before.
#
# A backend that answers NOTHING is not a busy one (2026-11-26: the backend froze on an endless loop on its
# event loop, the process alive at 100% CPU, for about 100 minutes until it was restarted by hand; with its accept
# queue full it REFUSED connections at once, so those ticks read "nothing is listening", found nothing new on dev,
# and exited without a word).
#
# SILENCE is: the service's OWN process (launchd's `pid =` for com.cicada.backend, the systemd unit's MainPID;
# never a name match) is alive AND is the one listening on the port we asked, AND the ask got no HTTP response
# (curl exit 28 timeout, 7 refused, 52 empty reply, 55 send failed, 56 reset). An HTTP answer of any kind (a status, an
# unreadable body, "running") is an answer, but ONE answer does not end the stretch: two answered ticks in a row do
# (2026-12-07: the backend hung 7.5 h in an OpenBLAS deadlock with its accept queue full; most asks were reset, and the
# ones that ended in curl 55, "failed sending data", were read as busy and started the count over every few ticks, so
# the bound never came). A backend that answers only now and then while its run record does not move is still frozen;
# one that answers twice running is not. Any other curl failure (a TLS error) is neither: the stretch stays as it is. Who holds the port is read with `ss -ltnp` (Linux) or
# `lsof -a -p PID -iTCP:PORT -sTCP:LISTEN` (both; macOS has only lsof). If no tool can tell, a refusal is NOT read
# as silence: the older reading holds (a timeout is silence, a refusal is "nothing listening") and the log says so
# once. A pid that does not hold the port (down, still starting, or listening on another port than the one asked)
# is never silence, so a misread port can never restart a backend every 30 minutes.
#
# What each tick does:
#
#   case                                         | the tick
#   ---------------------------------------------+-----------------------------------------------------------
#   down (no pid, or the pid holds no listener   | nothing to protect: fetch, fast-forward, install as for any
#     on the port, AND the ask was refused)      | update, restart only if backend code moved; the stretch ends
#   something else holds the port (a timeout,    | defers, changes nothing, the stretch ends and nothing counts
#     empty reply or reset while the service's   | (`no backend process of ours holds port N`): something is
#     own pid does not hold it)                  | listening and not answering, and it is not our service
#   answering idle                               | the same; the stretch ends on the second answer in a row
#   answering busy (running, writing, a drain    | defers, changes nothing; the stretch ends on the second
#     reading, an inbox tidy; an HTTP error)     |   answered tick in a row (one answer between silences does not)
#   another curl failure (not an HTTP answer and | defers; the stretch is left as it is
#     not a silence code, e.g. a TLS error)      |
#   alive and silent, under the bound            | defers like a busy one (no fetch, no fast-forward): code is
#                                                | never moved under a possibly running process; the stretch grows
#   alive and silent, past the bound             | the checkout guards first; then SIGUSR1 to the pid (stacks to
#                                                | its error log), 2 s, restart even if no code moved, and the
#                                                | stretch is cleared: another full bound before a second restart
#   past the bound, but a run record moved       | defers, keeps counting: a `running` run.json written inside the
#                                                | last bound means a consolidation is making progress
#   past the bound, the run records unreadable   | defers, keeps counting (`the run records could not be read`):
#                                                | never a restart on a guess
#
# The stretch is kept in logs/.auto-update-silent as "<first> <last> <pid> <answers>" (epoch seconds of the first
# unanswered tick and of the latest tick that asked, the backend's pid, and how many ticks in a row have answered since
# the last silent one; a file without the fourth field reads as 0), because every tick is a fresh process; it is read as
# decimal, never octal. Silence is counted only across ticks that really asked: a gap of more than 15 minutes between two
# asking ticks (a closed lid, a timer that did not fire, a checkout that failed a guard and asked nothing), a
# clock that went backwards, or a different pid (the backend was restarted by someone) starts the stretch over.
# The bound is CICADA_AUTOUPDATE_SILENT_MINUTES (default 30, floor 10: a smaller number is raised to 10).
#
# The run record: the backend writes $CICADA_HOME/sleep/<bank>/run.json at the start of a run, after every batch
# commit and at each stop (api/services/sleep_paused.py). If any bank's says phase "running" and was written within
# the bound, the backend is working, not frozen, and is not restarted (the release app's BackendSilence reads the
# same file for the same purpose, ruling 66). If it is older, or says anything else, it does not protect; if the records cannot be read at all, that is not "none": the tick defers.
#
# The checkout guards still come first (a checkout that fails them restarts nothing); fetch, fast-forward,
# dependency sync and the app build then run as for any update. A "running" answer is never interrupted however long
# the run is, a single unanswered tick still defers, and CICADA_AUTOUPDATE_FORCE=1 skips the ask altogether. A run
# the restart cut comes back paused (reason restart) by the backend's own recovery; this script does nothing about
# it. This bound (30 minutes plus a stale run record) is deliberately shorter than the release app's (ruling 66:
# three looks over two hours); see docs/goals/TODO.md, ruling 66 amended 2026-11-26.
set -uo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
OS_NAME="$(uname -s)"
LOG_DIR="$REPO/logs"
mkdir -p "$LOG_DIR"
log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" >> "$LOG_DIR/auto-update.log"; }

# One run at a time: a release build can outlast the interval.
LOCK="$LOG_DIR/.auto-update.lock"
find "$LOCK" -maxdepth 0 -mmin +90 -exec rmdir {} \; 2>/dev/null   # a run killed hard leaves it behind
if ! mkdir "$LOCK" 2>/dev/null; then
  exit 0
fi
room=0          # 1: a run stopped for this update and nothing has restarted the backend yet
finish_tick() {
  [ "$room" = 1 ] && room_done
  rmdir "$LOCK"
  [ "${HEAVY_HELD:-0}" = 1 ] && rm -rf "$HEAVY_LOCK"
  return 0
}
trap finish_tick EXIT

branch="$(git rev-parse --abbrev-ref HEAD 2>/dev/null)"
[ "$branch" = "dev" ] || exit 0
git diff --quiet && git diff --cached --quiet || { log "skip: tracked changes on dev"; exit 0; }

# On Linux the backend's port and home are the unit's own (install-backend-service.sh writes
# `--port N` and CICADA_HOME into it): ask that backend, not a default, so a server on
# another port is never restarted under a running Sleep. The job's environment still wins.
if [ "$OS_NAME" = "Linux" ]; then
  unit="${CICADA_BACKEND_UNIT:-cicada-backend.service}"
  unit_text="$(systemctl --user cat "$unit" 2>/dev/null || true)"
  if [ -z "${CICADA_PORT:-}" ]; then
    unit_port="$(printf '%s\n' "$unit_text" | sed -n 's/^ExecStart=.* --port \([0-9][0-9]*\).*/\1/p' | head -n1)"
    [ -n "$unit_port" ] && CICADA_PORT="$unit_port"
  fi
  if [ -z "${CICADA_HOME:-}" ]; then
    unit_home="$(printf '%s\n' "$unit_text" | sed -n 's/^Environment="\{0,1\}CICADA_HOME=\([^"]*\)"\{0,1\}$/\1/p' | head -n1)"
    [ -n "$unit_home" ] && CICADA_HOME="$unit_home"
  fi
fi

# Ask the backend before anything moves: the running process lazily imports modules
# from this checkout, so a fast-forward under it mixes versions, and a restart kills
# the batch in progress. No token, or nothing listening (a refusal from a process that is
# not the service's own, or from no process), means nothing to protect. A slow backend, any
# other failure, an HTTP error or an unreadable answer is a busy one: defer and retry next
# tick. Return codes: 0 busy, 1 nothing to protect, 2 alive and silent (`silent_secs` says
# for how long; see the header for what that means).
SILENT_FILE="$LOG_DIR/.auto-update-silent"
NO_TOOL_FILE="$LOG_DIR/.auto-update-no-port-tool"
SILENT_MINUTES="${CICADA_AUTOUPDATE_SILENT_MINUTES:-30}"
case "$SILENT_MINUTES" in ''|*[!0-9]*) SILENT_MINUTES=30 ;; esac
[ "${#SILENT_MINUTES}" -le 6 ] || SILENT_MINUTES=30
SILENT_MINUTES=$((10#$SILENT_MINUTES))   # "030" is thirty, never octal
[ "$SILENT_MINUTES" -ne 0 ] || SILENT_MINUTES=30
[ "$SILENT_MINUTES" -ge 10 ] || SILENT_MINUTES=10   # the floor: a tick is 5 minutes, and a backend needs time to start
SILENT_LIMIT=$((SILENT_MINUTES * 60))
SILENT_MAX_GAP=900   # three ticks: a longer gap between two unanswered asks is not silence we saw
silent_secs=0
frozen=0
svc_pid=""           # the service's own pid, looked up once a tick (the stack signal goes to this same one)
defer_why=""
silence_clear() { rm -f "$SILENT_FILE" "$SILENT_FILE.tmp"; }
# The backend gave an HTTP answer this tick. The second answer in a row ends the stretch; the first only notes it, so a
# backend that answers now and then between silences keeps counting (2026-12-07). No stretch, nothing to note.
silence_answered() {
  local now first="" last="" spid="" answers=""
  [ -r "$SILENT_FILE" ] || return 0
  read -r first last spid answers < "$SILENT_FILE" || true
  now="$(date +%s)"
  [[ "$answers" =~ ^[0-9]{1,6}$ ]] && answers=$((10#$answers)) || answers=0
  if ! [[ "$first" =~ ^[0-9]{1,12}$ && "$last" =~ ^[0-9]{1,12}$ ]] || [ "$answers" -ge 1 ] \
     || [ $((10#$last)) -gt "$now" ] || [ $((now - 10#$last)) -gt "$SILENT_MAX_GAP" ]; then
    silence_clear; return 0
  fi
  printf '%s %s %s %s\n' "$((10#$first))" "$now" "$spid" 1 > "$SILENT_FILE.tmp" && mv "$SILENT_FILE.tmp" "$SILENT_FILE"
}
# One more unanswered tick of the backend with this pid; sets silent_secs.
silence_note() {
  local now first="" last="" spid="" answers=""
  now="$(date +%s)"
  if [ -r "$SILENT_FILE" ]; then read -r first last spid answers < "$SILENT_FILE" || true; fi
  if [[ "$first" =~ ^[0-9]{1,12}$ && "$last" =~ ^[0-9]{1,12}$ ]]; then
    first=$((10#$first)); last=$((10#$last))   # a file edited by hand with leading zeros is still decimal
    if [ "$first" -gt "$last" ] || [ "$last" -gt "$now" ] || [ $((now - last)) -gt "$SILENT_MAX_GAP" ] \
       || [ "$spid" != "${svc_pid:-0}" ]; then
      first="$now"
    fi
  else
    first="$now"
  fi
  printf '%s %s %s 0\n' "$first" "$now" "${svc_pid:-0}" > "$SILENT_FILE.tmp" && mv "$SILENT_FILE.tmp" "$SILENT_FILE"
  silent_secs=$((now - first))
}
# Does this pid hold a listening socket on this port? 0 yes, 1 no, 2 no tool could tell.
# Assumed output shapes (not run for real here for ss): `ss -H -ltnp 'sport = :PORT'` prints one line per listener
# ending in users:(("name",pid=N,fd=M)); `lsof -nP -a -p PID -iTCP:PORT -sTCP:LISTEN -t` prints the pid when there is
# a match and nothing (exit 1) when there is none. A tool that is not installed answers 127.
holds_port() {
  local pid="$1" port="$2" out rc
  [ -n "$pid" ] || return 1
  if [ "$OS_NAME" = "Linux" ]; then
    out="$(ss -H -ltnp "sport = :$port" 2>/dev/null)"; rc=$?
    if [ "$rc" = 0 ]; then
      [ -n "$out" ] || return 1                                     # nobody listens on that port at all
      if printf '%s\n' "$out" | grep -q 'pid='; then
        printf '%s\n' "$out" | grep -Eq "pid=$pid[,)]" && return 0
        return 1
      fi
    fi                                                              # no process column (not ours to see): ask lsof
  fi
  out="$(lsof -nP -a -p "$pid" -iTCP:"$port" -sTCP:LISTEN -t 2>/dev/null)"; rc=$?
  [ "$rc" = 127 ] && return 2
  [ -n "$out" ] && return 0
  return 1
}
sleep_busy() {
  local token body port="${CICADA_PORT:-8000}" held
  token="$(tr -d '[:space:]' < "${CICADA_HOME:-$HOME/.cicada}/api_token" 2>/dev/null)" || { silence_clear; return 1; }
  [ -n "$token" ] || { silence_clear; return 1; }
  local rc=0
  body="$(curl -sf -m 10 -H "Authorization: Bearer $token" "http://127.0.0.1:$port/sleep/status" 2>/dev/null)" || rc=$?
  case "$rc" in
    7|28|52|55|56)   # refused, timed out, empty reply, send failed, reset: no HTTP response. Who holds the port decides what that means.
      svc_pid="$(backend_pid)"
      held=0; holds_port "$svc_pid" "$port" || held=$?
      if [ "$held" = 2 ]; then
        if [ ! -e "$NO_TOOL_FILE" ]; then
          log "no ss or lsof: cannot tell which process holds port $port; a refusal is read as nothing listening and a timeout as silence, as before"
          : > "$NO_TOOL_FILE"
        fi
        if [ "$rc" = 28 ]; then silence_note; return 2; fi
        silence_clear
        [ "$rc" = 7 ] && return 1
        return 0
      fi
      rm -f "$NO_TOOL_FILE"
      if [ "$held" = 0 ]; then silence_note; return 2; fi
      silence_clear   # the service's own process does not hold the port: down, still starting, or another listener
      if [ "$rc" = 7 ]; then return 1; fi
      defer_why="an ask failed (curl $rc), but no backend process of ours holds port $port"
      return 0 ;;
  esac
  case "$rc" in
    0|22) silence_answered ;;   # an HTTP answer (an error too): the second in a row ends the stretch
    *) ;;                       # another failure (a TLS error): neither an answer nor silence; the stretch stays
  esac
  if [ "$rc" = 22 ]; then
    # An HTTP error. On a copy of the memory, `/sleep/status` is the HOME's answer, and while the home is away (asleep,
    # off the network) the copy answers 503 `home_away` with its own `replica` state: that is this computer's answer.
    # Anything else (a 500, a body that is not that) stays busy.
    rc=0
    body="$(curl -s -m 10 -H "Authorization: Bearer $token" "http://127.0.0.1:$port/sleep/status" 2>/dev/null)" || rc=$?
    [ "$rc" = 0 ] || return 0
    printf '%s' "$body" | /usr/bin/python3 -c "$STATUS_PY" copy-only 2>/dev/null
    return $?
  fi
  [ "$rc" = 0 ] || return 0
  status_body="$body"
  printf '%s' "$body" | /usr/bin/python3 -c "$STATUS_PY" 2>/dev/null
}
# What the answer says about making room: `reading` (a run this computer can ask to stop), `stopped` (one that did and
# goes on by itself), or nothing. Never on a copy: the run in its answer is the home's.
status_body=""
room_state() {
  printf '%s' "$status_body" | /usr/bin/python3 -c '
import json, sys
b = json.load(sys.stdin)
d, p = b.get("drain") or {}, b.get("paused") or {}
if not isinstance(b.get("replica"), dict):
    if b.get("status") == "running":
        print("reading" if d.get("active") is True and d.get("finished") is not True else "")
    elif p.get("reason") == "update" and (p.get("update") or {}).get("goesOn") is True:
        print("stopped")' 2>/dev/null
}
# One POST to the backend's update door; prints the answer's state (and why), nothing when it could not be had.
room_post() {
  local token
  token="$(tr -d '[:space:]' < "${CICADA_HOME:-$HOME/.cicada}/api_token" 2>/dev/null)" || return 0
  curl -sf -m 10 -X POST -H "Authorization: Bearer $token" -H "Content-Type: application/json" -d "$2" \
    "http://127.0.0.1:${CICADA_PORT:-8000}/sleep/update/$1" 2>/dev/null | /usr/bin/python3 -c '
import json, sys
a = json.load(sys.stdin)
print(a["state"], a.get("why") or "")' 2>/dev/null
}
room_ask() { room_post ask "{\"version\": \"$1\"}"; }
room_done() { room=0; room_post done '{}' >/dev/null; log "nothing was restarted: Sleep goes on now"; }
# Is the backend busy? Exit 0 busy, 1 not. On a copy (the answer carries its own `replica` state, 2026-11-30) the Sleep,
# writes and drain in the answer are the HOME's: a copy runs none of them, so they never hold its update (a long Sleep on
# the home kept saga-01 at an old commit for hours). Only the copy's own first copy (`copying`) does. With `copy-only`,
# an answer that is not a copy's is busy.
STATUS_PY='
import json, sys
try:
    b = json.load(sys.stdin)
    r = b.get("replica")
    if isinstance(r, dict):
        busy = r.get("status") == "copying"
    elif sys.argv[1:] == ["copy-only"]:
        busy = True
    else:
        d = b.get("drain") if isinstance(b.get("drain"), dict) else {}
        busy = (b.get("status") == "running" or b.get("writing") is True or b.get("inboxTidy") is True
                or (d.get("active") is True and d.get("finished") is not True))
except Exception:
    busy = True
sys.exit(0 if busy else 1)'

# Age in seconds of the newest run record, in any bank, that says phase "running". Prints one word or number:
#   <seconds>   the age of the newest `running` record (the file's mtime, as the release app's
#               BackendSilence.newestRunningRecord reads it, not a field inside)
#   none        the records were read and none says running (no sleep folder, no run.json, another phase, a file
#               that is not JSON: the backend writes them whole)
#   unreadable  the reader could not run or a record could not be opened (a missing interpreter, a folder the job
#               cannot read): that is NOT "no record protects". The caller defers, as sleep_busy does when it
#               cannot parse the answer.
newest_running_record_age() {
  local home="${CICADA_HOME:-$HOME/.cicada}" newest now
  newest="$(/usr/bin/python3 -c '
import json, os, sys
root = os.path.join(sys.argv[1], "sleep")
try:
    banks = os.listdir(root)
except FileNotFoundError:
    print("none"); sys.exit(0)
best = None
for bank in banks:
    f = os.path.join(root, bank, "run.json")
    try:
        with open(f) as fh:
            raw = fh.read()
        t = int(os.path.getmtime(f))
    except (FileNotFoundError, NotADirectoryError):
        continue
    try:
        rec = json.loads(raw)
    except ValueError:
        continue
    if isinstance(rec, dict) and rec.get("phase") == "running":
        best = t if best is None or t > best else best
print("none" if best is None else best)' "$home" 2>/dev/null)" || { printf 'unreadable'; return 0; }
  if [ "$newest" = none ]; then printf 'none'; return 0; fi
  [[ "$newest" =~ ^[0-9]{1,12}$ ]] || { printf 'unreadable'; return 0; }
  now="$(date +%s)"
  printf '%s' "$((now - 10#$newest))"
}

# The backend's own pid, from the service manager (never a process-name match: a scratch or test
# backend must not be signalled). Empty when it cannot be found.
backend_pid() {
  local out pid=""
  if [ "$OS_NAME" = "Linux" ]; then
    out="$(systemctl --user show -p MainPID "$unit" 2>/dev/null)" || out=""
    pid="$(printf '%s\n' "$out" | sed -n 's/^MainPID=\([0-9][0-9]*\)$/\1/p' | head -n1)"
  else
    out="$(launchctl print "gui/$(id -u)/com.cicada.backend" 2>/dev/null)" || out=""
    pid="$(printf '%s\n' "$out" | sed -n 's/^[[:space:]]*pid = \([0-9][0-9]*\)[[:space:]]*$/\1/p' | head -n1)"
  fi
  [ -n "$pid" ] && [ "$pid" -gt 1 ] 2>/dev/null && printf '%s' "$pid"
  return 0
}
# SIGUSR1: the backend writes every thread's Python stack to its error log. Never fails the tick.
ask_for_stacks() {
  local pid="$svc_pid"
  [ -n "$pid" ] || pid="$(backend_pid)"
  if [ -n "$pid" ] && kill -USR1 "$pid" 2>/dev/null; then
    log "asked the silent backend (pid $pid) for its stacks (SIGUSR1; they land in its error log)"
    sleep 2
  else
    log "no stack dump: the silent backend's pid was not found"
  fi
  return 0
}
# Restart the backend through the door it is run from. 0 restarted, 1 the restart failed, 2 no such service.
restart_backend() {
  local what="backend restarted"
  [ "$frozen" = 1 ] && what="backend restarted: it had been silent for $((silent_secs / 60)) minutes"
  if [ "$OS_NAME" = "Linux" ]; then
    if [ -z "$unit_text" ]; then
      [ "$frozen" = 1 ] && log "fail: the backend is silent but $unit is not loaded; nothing restarted"
      return 2
    fi
    [ "$frozen" = 1 ] && ask_for_stacks
    if systemctl --user restart "$unit"; then
      room=0
      log "$what"; [ "$frozen" = 1 ] && silence_clear
      return 0
    fi
    log "fail: restart $unit"
    return 1
  fi
  if ! launchctl print "gui/$(id -u)/com.cicada.backend" >/dev/null 2>&1; then
    [ "$frozen" = 1 ] && log "fail: the backend is silent but com.cicada.backend is not loaded; nothing restarted"
    return 2
  fi
  [ "$frozen" = 1 ] && ask_for_stacks
  if launchctl kickstart -k "gui/$(id -u)/com.cicada.backend"; then
    room=0
    log "$what"; [ "$frozen" = 1 ] && silence_clear
    return 0
  fi
  log "fail: restart com.cicada.backend"
  return 1
}

# A fetch has no bound of its own. On 2026-11-28 its ssh hung across a network change and never returned: launchd
# starts no second run of a job while one is alive, so every update stopped for 40 hours with nothing in the log.
# So the fetch gets a bound, and one that passes it is ended (its transport first) and logged like any failed fetch.
FETCH_BOUND="${CICADA_AUTOUPDATE_FETCH_BOUND_S:-120}"
bounded_fetch() {
  git fetch -q origin dev &
  local pid=$! waited=0
  while kill -0 "$pid" 2>/dev/null; do
    if [ "$waited" -ge "$FETCH_BOUND" ]; then
      pkill -P "$pid" 2>/dev/null
      kill "$pid" 2>/dev/null
      wait "$pid" 2>/dev/null
      return 124
    fi
    sleep 1
    waited=$((waited + 1))
  done
  wait "$pid"
}
# Is what waits on dev worth stopping a run for? Sets target. Only something that runs, and only a fast-forward: nothing
# is moved here, a fetch only learns what there is.
RUNS=(api ":(exclude)api/tests" mcp app tailnet enclave)
target=""
worth_a_stop() {
  local head from
  bounded_fetch || return 1
  head="$(git rev-parse HEAD)"; target="$(git rev-parse origin/dev)"
  git merge-base --is-ancestor "$head" "$target" || return 1
  from="$(cat "$LOG_DIR/.auto-update-installed" 2>/dev/null)"
  { [ -n "$from" ] && git cat-file -e "$from^{commit}" 2>/dev/null; } || from="$head"
  ! git diff --quiet "$from" "$target" -- "${RUNS[@]}"
}

if [ "${CICADA_AUTOUPDATE_FORCE:-}" != "1" ]; then
  sleep_busy; busy_rc=$?
  if [ "$busy_rc" = 0 ]; then
    if [ "$(room_state)" = reading ] && worth_a_stop; then
      case "$(room_ask "$target")" in
        soon*) defer_why="it makes room for ${target:0:7} at its next step" ;;
        wait*) defer_why="it does not stop for ${target:0:7} now" ;;
      esac
    fi
    log "deferred: Sleep is running${defer_why:+ ($defer_why)}"
    exit 0
  elif [ "$busy_rc" = 2 ]; then
    if [ "$silent_secs" -lt "$SILENT_LIMIT" ]; then
      log "deferred: Sleep is running (the backend has not answered for $((silent_secs / 60)) of $SILENT_MINUTES minutes)"
      exit 0
    fi
    run_age="$(newest_running_record_age)"
    case "$run_age" in
      none) ;;
      unreadable)   # cannot tell whether a consolidation is progressing: never restart on a guess
        log "deferred: Sleep is running (the backend has not answered for $((silent_secs / 60)) minutes, but the run records could not be read: not restarted)"
        exit 0 ;;
      *)
        if [ "$run_age" -lt "$SILENT_LIMIT" ]; then
          log "deferred: Sleep is running (the backend has not answered for $((silent_secs / 60)) minutes, but a run record was written $((run_age / 60)) minutes ago: not restarted)"
          exit 0
        fi ;;
    esac
    frozen=1   # the stacks are asked for, and the restart done, only once the checkout guards have passed
  fi
fi

bounded_fetch
fetched=$?
if [ "$fetched" -ne 0 ]; then
  if [ "$fetched" -eq 124 ]; then log "skip: fetch did not answer in $FETCH_BOUND seconds (ended; the next run tries again)"
  else log "skip: fetch failed"; fi
  [ "$frozen" = 1 ] && restart_backend   # nothing to update, but a frozen backend is restarted all the same
  exit 0
fi
head="$(git rev-parse HEAD)"
target="$(git rev-parse origin/dev)"
if [ "$head" != "$target" ]; then
  git merge-base --is-ancestor "$head" "$target" || { log "skip: dev has diverged from origin/dev"; exit 0; }
fi
if [ "$(room_state)" = stopped ] && { [ "$head" != "$target" ] ||
    [ "$(cat "$LOG_DIR/.auto-update-installed" 2>/dev/null)" != "$target" ]; }; then
  # A run stopped for an update: held while this works, and never moved under if it has gone on in the meantime.
  # With nothing to put in it is left alone: another updater on this computer may be the one it waits for.
  case "$(room_ask "$target")" in
    go*) room=1 ;;
    *) log "deferred: Sleep went on before the update could go in"; exit 0 ;;
  esac
fi
if [ "$head" != "$target" ]; then
  git merge -q --ff-only "$target" || { log "fail: fast-forward refused"; exit 1; }
fi

# What was last INSTALLED, not what was checked out: a hand `git pull` on dev
# must still end in a rebuild.
STAMP="$LOG_DIR/.auto-update-installed"
installed="$(cat "$STAMP" 2>/dev/null || true)"
if [ "$installed" = "$target" ]; then
  # Nothing to install, but a frozen backend is restarted all the same.
  if [ "$frozen" = 1 ]; then restart_backend; [ "$?" = 1 ] && exit 1; fi
  exit 0
fi
log "update ${installed:0:7} -> ${target:0:7}"

# Rebuild only what moved: a docs-only merge must not cost a release build.
# No usable stamp (first run, or history rewritten) means everything moved.
known=1
{ [ -n "$installed" ] && git cat-file -e "$installed^{commit}" 2>/dev/null; } || known=0
moved() { [ "$known" = 0 ] || ! git diff --quiet "$installed" "$target" -- "$@"; }
# The backend side (Python env, the node, the restart) is measured from what it was last done for, which on the Mac can
# be newer than the app's stamp while the app waits for the heavy lock. No usable record: the app's stamp, as ever.
BACKEND_STAMP="$LOG_DIR/.auto-update-backend"
bbase="$installed"; bknown="$known"
bs="$(cat "$BACKEND_STAMP" 2>/dev/null || true)"
if [ "$OS_NAME" != "Linux" ] && [ -n "$bs" ] && git cat-file -e "$bs^{commit}" 2>/dev/null; then bbase="$bs"; bknown=1; fi
bmoved() { [ "$bknown" = 0 ] || ! git diff --quiet "$bbase" "$target" -- "$@"; }

# The team's heavy lock, for the app build only (see the header). 0 held by us (or no such lock here), 1 someone holds it.
HEAVY_LOCK="${CICADA_HEAVY_LOCK:-$HOME/code/cicada-work/bench/locks/heavy.lock}"
HEAVY_HELD=0
DEFERRED_FILE="$LOG_DIR/.auto-update-app-deferred"   # when the app first had to wait, in seconds
take_heavy_lock() {
  [ -d "$(dirname "$HEAVY_LOCK")" ] || return 0
  local holder pid next first=""
  # `priority` beside the lock names whose turn is next. The app gives way to it until it has waited 2 hours itself.
  next="$(cat "$(dirname "$HEAVY_LOCK")/priority" 2>/dev/null)"
  if [ -n "$next" ] && [ "$next" != "auto-update" ]; then
    [ -r "$DEFERRED_FILE" ] && read -r first < "$DEFERRED_FILE"
    if ! [[ "$first" =~ ^[0-9]{1,12}$ ]] || [ $(($(date +%s) - 10#$first)) -lt 7200 ]; then
      log "deferred: the heavy lock's next turn is $next's; only the app install waits for a later tick"
      return 1
    fi
  fi
  mkdir "$HEAVY_LOCK" 2>/dev/null || {
    holder="$(cat "$HEAVY_LOCK/owner" 2>/dev/null)"; pid="${holder##* }"
    if [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; then   # its holder is gone: stale, as bin/heavy reads it
      rm -rf "$HEAVY_LOCK"
      mkdir "$HEAVY_LOCK" 2>/dev/null || { log "deferred: the heavy lock is held (${holder:-unknown}); only the app install waits for a later tick"; return 1; }
    else
      log "deferred: the heavy lock is held (${holder:-unknown}); only the app install waits for a later tick"
      return 1
    fi
  }
  echo "auto-update $$" > "$HEAVY_LOCK/owner"
  HEAVY_HELD=1
  return 0
}

# The tailnet node, built from the pulled commit. Sets tailnet_restart=1 when a running node needs the backend
# restarted (the node is its child) to pick up the new program. Never fails the tick.
tailnet_restart=0
build_tailnet() {
  local bin_dir="${CICADA_HOME:-$HOME/.cicada}/bin" dest tmp go_bin tags
  dest="$bin_dir/cicada-tailnet"
  [ -d tailnet ] || return 0
  if [ -x "$dest" ] && ! bmoved tailnet; then return 0; fi
  go_bin="$(command -v go 2>/dev/null || true)"   # launchd's PATH is bare: Homebrew's and the installer's prefixes too
  if [ -z "$go_bin" ]; then
    for c in ${CICADA_AUTOUPDATE_GO_DIRS:-/opt/homebrew/bin /usr/local/go/bin /usr/local/bin}; do [ -x "$c/go" ] && { go_bin="$c/go"; break; }; done
  fi
  if [ -z "$go_bin" ]; then
    log "tailnet node: Go is not installed, so cicada-tailnet was not built (make tailnet, or install Go)"
    return 0
  fi
  tags="$(tr -d '[:space:]' < tailnet/build-tags 2>/dev/null)"
  mkdir -p "$bin_dir" || { log "fail: tailnet node: cannot create $bin_dir"; return 0; }
  tmp="$bin_dir/.cicada-tailnet.new.$$"
  if (cd tailnet && PATH="$(dirname "$go_bin"):$PATH" CGO_ENABLED=0 "$go_bin" build -tags "$tags" -trimpath -ldflags="-s -w" -o "$tmp" .) >> "$LOG_DIR/auto-update.log" 2>&1 \
     && chmod 755 "$tmp" && mv -f "$tmp" "$dest"; then
    log "tailnet node built (${target:0:7}) into $bin_dir"
    pgrep -f "$dest --dir" >/dev/null 2>&1 && tailnet_restart=1
  else
    rm -f "$tmp"
    log "fail: tailnet node build — the previous program (if any) is kept"
  fi
  return 0
}

# The Secure Enclave helper (G281, `enclave/`): one Swift file, built where a Mac has the compiler, moved over the old
# one in one step. The backend runs it per call, so nothing restarts. Never fails the tick.
build_enclave() {
  local bin_dir="${CICADA_HOME:-$HOME/.cicada}/bin" dest tmp
  dest="$bin_dir/cicada-enclave"
  [ -f enclave/main.swift ] || return 0
  if [ -x "$dest" ] && ! bmoved enclave; then return 0; fi
  command -v swiftc >/dev/null 2>&1 || return 0
  mkdir -p "$bin_dir" || return 0
  tmp="$bin_dir/.cicada-enclave.new.$$"
  if swiftc -O -target arm64-apple-macos14 -o "$tmp" enclave/main.swift >> "$LOG_DIR/auto-update.log" 2>&1 \
     && chmod 755 "$tmp" && mv -f "$tmp" "$dest"; then
    log "Enclave helper built (${target:0:7}) into $bin_dir"
  else
    rm -f "$tmp"
    log "fail: Enclave helper build — the previous program (if any) is kept"
  fi
  return 0
}

if [ "$OS_NAME" = "Linux" ]; then
  # A venv without the larger search model's runtime was made by sync-server-env.sh
  # (install-server.sh, Homebrew); a full `uv sync` would pull torch and CUDA into it.
  # The stamp moves only when the sync and the restart both worked: a failure keeps it, so
  # the next tick (the code already fast-forwarded) tries both again.
  ok=1
  if moved api/pyproject.toml api/uv.lock; then
    if compgen -G "api/.venv/lib/python*/site-packages/sentence_transformers" >/dev/null; then
      log "python deps may have changed: uv sync"
      (cd api && uv sync -q) >> "$LOG_DIR/auto-update.log" 2>&1 || { log "fail: uv sync"; ok=0; }
    else
      log "python deps may have changed: sync-server-env.sh"
      bash scripts/sync-server-env.sh -q >> "$LOG_DIR/auto-update.log" 2>&1 || { log "fail: sync-server-env.sh"; ok=0; }
    fi
  fi
  build_tailnet
  if [ "$ok" = 1 ] && { [ "$frozen" = 1 ] || { { moved api ":(exclude)api/tests" mcp || [ "$tailnet_restart" = 1 ]; } && [ -n "$unit_text" ]; }; }; then
    restart_backend; [ "$?" = 1 ] && ok=0
  fi
  if [ "$ok" = 0 ]; then
    log "installed stamp kept at ${installed:0:7}; the next tick retries"
    exit 1
  fi
  echo "$target" > "$STAMP"
  log "no app on Linux; installed stamp moved to ${target:0:7}"
  exit 0
fi

# An app change is a full Xcode build: it takes the team's heavy lock, and when that is held only the install waits
# (below); everything else goes on.
app_deferred=0
if moved app && ! take_heavy_lock; then app_deferred=1; fi

if bmoved api/pyproject.toml api/uv.lock; then
  log "python deps may have changed: uv sync"
  (cd api && uv sync -q) >> "$LOG_DIR/auto-update.log" 2>&1 || log "fail: uv sync"
fi

# Only runtime code restarts the backend: a test-only or benchmark-only merge does not (a frozen one always is).
build_tailnet
build_enclave

if [ "$frozen" = 1 ] || [ "$tailnet_restart" = 1 ] || bmoved api ":(exclude)api/tests" mcp; then
  restart_backend
fi
echo "$target" > "$BACKEND_STAMP"
[ "$room" = 1 ] && room_done   # nothing the backend runs moved: Sleep does not wait for the app's build

if ! moved app; then
  echo "$target" > "$STAMP"
  rm -f "$DEFERRED_FILE"
  log "no app changes; installed stamp moved to ${target:0:7}"
  exit 0
fi
if [ "$app_deferred" = 1 ]; then
  now="$(date +%s)"; first=""
  [ -r "$DEFERRED_FILE" ] && read -r first < "$DEFERRED_FILE"
  { [[ "$first" =~ ^[0-9]{1,12}$ ]] && [ "$((10#$first))" -le "$now" ]; } || first="$now"
  first=$((10#$first))
  echo "$first" > "$DEFERRED_FILE"
  if [ $((now - first)) -ge 7200 ]; then
    log "WARNING: the app update has waited $(((now - first) / 60)) minutes for the heavy lock; the installed app is still ${installed:0:7} and dev is ${target:0:7}"
  fi
  exit 0
fi
flags=(--release)
pgrep -x CicadaApp >/dev/null 2>&1 && flags+=(--relaunch)
# Unattended: install_app.sh bounds codesign, so a key prompt nobody answers skips this update instead of hanging.
if CICADA_UNATTENDED=1 app/CicadaApp/install_app.sh "${flags[@]}" >> "$LOG_DIR/auto-update.log" 2>&1; then
  echo "$target" > "$STAMP"
  rm -f "$DEFERRED_FILE"
  log "app installed (${target:0:7})"
else
  log "fail: app build/install — the previous app is still installed"
fi
