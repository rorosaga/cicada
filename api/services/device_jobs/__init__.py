"""Jobs a computer runs for Cicada's agents, sandboxed, on its own person's yes (G252 slice 3; owner 2026-11-30, through
the coordinator: yes to a per-device "may run tests here" switch, off by default, turned on only on that device, with
nightly caps).

**One module for every kind** (agreed with machine_sync, 2026-11-30): a kind is a name in :data:`KINDS` with its own
switch, caps and runner. ``test`` (G252) runs a repository's own tests; ``read`` (machine_sync's remote read) plugs in
the same way. What every kind shares lives here and in :mod:`.sandbox` and :mod:`.proxy`:

* **The switch** — per kind, on THIS computer only, in ``$CICADA_HOME/sync/jobs.json`` (0600). Off by default; a newly
  paired computer never has it. Turning it off kills every running job of that kind at once (the process group) and is
  authoritative. Only this computer's own token turns it on (``PUT /sync/jobs-allowed``, ``auth.MASTER_ONLY_WRITE_PREFIXES``).
* **The caps** — per kind, per rolling 24 hours: a number of jobs and minutes in all; each job its own time limit. Past
  a cap the answer is a refusal in words.
* **The never-list** (:data:`NEVER_HOME`, :data:`NEVER_ABS`, :data:`NEVER_NAMES`) — the paths every kind masks, one
  constant so ``read`` and ``test`` hide the same things.
* **The sandbox** — sandbox-exec on a Mac, bubblewrap on Linux (:mod:`.sandbox`). When it cannot start, nothing runs:
  the answer is a refusal, never an unsandboxed fallback.
* **The trace** — ``$CICADA_HOME/sync/agent_access.jsonl`` (0600, append-only, 30 days, outside every bank and git),
  machine_sync's file: one line per job and per command or network request a job made — when, this computer's device id,
  the run id, the job id, ``kind: job``, the operation, a path or host, bytes, allowed or refused and why. Never content,
  never the environment.
"""
from __future__ import annotations

import json
import os
import signal
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from loguru import logger

from api.services import osproc

# --- the never-list (machine_sync's design §4, one constant for every kind) ---------------------------------------

#: Paths under the person's home that no job ever sees.
NEVER_HOME = (
    ".ssh", ".gnupg", ".password-store", ".local/share/keyrings", ".aws", ".config/gcloud", ".azure", ".kube",
    ".docker", ".netrc", ".git-credentials", ".config/gh", ".npmrc", ".pypirc", ".claude", ".claude.json", ".cicada",
    ".codex", ".bash_history", ".zsh_history", ".python_history", ".node_repl_history", ".config/op",
    "Library/Keychains", "Library/Application Support/Google/Chrome", "Library/Application Support/Firefox",
    "Library/Safari", "Library/Cookies", "Library/Application Support/1Password", "Library/Messages", "Library/Mail",
    ".mozilla", ".config/google-chrome", ".config/chromium",
)
#: Absolute paths no job ever sees.
NEVER_ABS = ("/var/lib/tailscale", "/etc/ssh", "/etc/shadow", "/etc/gshadow", "/etc/sudoers", "/etc/sudoers.d",
             "/root")
#: File names refused wherever they sit, for a kind that reads the person's own folders (``read``). A ``test`` job
#: sees only its own copy of a repository and the toolchains, so a repository's own `.env.example` stays readable.
NEVER_NAMES = (".env*", "*.pem", "*.key", "id_*", "*.p12", "*.kdbx", "*credentials*")

TRACE_FILE = "agent_access.jsonl"
SETTINGS_FILE = "jobs.json"
KEEP_DAYS = 30


@dataclass(frozen=True)
class Kind:
    name: str
    label: str
    max_jobs_per_day: int
    max_minutes_per_day: int
    job_seconds: int


#: The kinds this computer knows. ``read`` (machine_sync) adds its row here.
KINDS: dict[str, Kind] = {
    "test": Kind("test", "run tests", max_jobs_per_day=12, max_minutes_per_day=60, job_seconds=600),
    # machine_sync's remote read (owner 2026-11-30, v2): Cicada's own agent reads this whole computer read-only, one
    # question a job, in a Claude Code session on this computer's own plan sign-in (``read_kind``).
    "read": Kind("read", "read this computer's files for Cicada's agent", max_jobs_per_day=8, max_minutes_per_day=80,
                 job_seconds=300),
}


def home() -> Path:
    from api.services import runtime_layout

    return runtime_layout.cicada_home()


def jobs_root() -> Path:
    return home() / "jobs"


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- the switch and the caps ---------------------------------------------------------------------------------------

_LOCK = threading.RLock()


def _settings_path() -> Path:
    return home() / "sync" / SETTINGS_FILE


def _read() -> dict:
    try:
        data = json.loads(_settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(data: dict) -> None:
    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)


#: Kinds on by default on a paired computer that keeps a copy of the memory, until its person turns them off there
#: (ruling 89, owner 2026-11-30: "cicada jobs on read" on by default for paired computers). Every other kind is off
#: until its person turns it on.
DEFAULT_ON_PAIRED = frozenset({"read"})


def _paired() -> bool:
    """This computer is a paired computer of a memory whose home is another (it keeps a copy)."""
    try:
        from api.services import runtime_layout

        return runtime_layout.is_replica()
    except Exception:  # noqa: BLE001 — unknown is not paired
        return False


def allowed(kind: str) -> bool:
    """Whether ``kind`` may run here: the person's own choice on this computer when they made one; else on only for a
    kind in :data:`DEFAULT_ON_PAIRED` on a paired computer (ruling 89)."""
    row = (_read().get("allowed") or {}).get(kind)
    if isinstance(row, dict) and "on" in row:
        return bool(row["on"])
    return kind in DEFAULT_ON_PAIRED and _paired()


def set_allowed(kind: str, on: bool) -> dict:
    """This computer's own switch. Off kills every running job of the kind at once."""
    if kind not in KINDS:
        raise ValueError(kind)
    with _LOCK:
        data = _read()
        data.setdefault("allowed", {})[kind] = {"on": bool(on), "at": _now().isoformat(timespec="seconds")}
        _write(data)
    trace(kind="job", op="switch", job_kind=kind, outcome="on" if on else "off")
    if not on:
        for job in running(kind):
            cancel(job.id, "turned off on this computer")
    return status()


def _usage(kind: str, data: dict, now: datetime) -> list[dict]:
    cut = now - timedelta(hours=24)
    rows = [u for u in (data.get("usage") or {}).get(kind) or [] if isinstance(u, dict)]
    return [u for u in rows if _parse(u.get("at")) >= cut]


def _parse(value) -> datetime:
    try:
        when = datetime.fromisoformat(str(value))
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def used(kind: str) -> tuple[int, float]:
    """Jobs started and minutes used in the last 24 hours."""
    rows = _usage(kind, _read(), _now())
    return len(rows), sum(float(u.get("seconds") or 0) for u in rows) / 60


def _record_use(kind: str, job_id: str, seconds: float) -> None:
    with _LOCK:
        data = _read()
        rows = _usage(kind, data, _now())
        for u in rows:
            if u.get("job") == job_id:
                u["seconds"] = round(seconds, 1)
                break
        else:
            rows.append({"job": job_id, "at": _now().isoformat(timespec="seconds"), "seconds": round(seconds, 1)})
        data.setdefault("usage", {})[kind] = rows
        _write(data)


def status() -> dict:
    """The switch, the caps and today's use, per kind (the app's and the CLI's view)."""
    out = {}
    for name, kind in KINDS.items():
        jobs, minutes = used(name)
        out[name] = {"on": allowed(name), "label": kind.label, "jobsToday": jobs, "minutesToday": round(minutes, 1),
                     "maxJobs": kind.max_jobs_per_day, "maxMinutes": kind.max_minutes_per_day,
                     "jobMinutes": kind.job_seconds // 60, "running": len(running(name))}
    return out


# --- the trace -----------------------------------------------------------------------------------------------------

_TRACE_LOCK = threading.Lock()


def trace_path() -> Path:
    return home() / "sync" / TRACE_FILE


def _device_id() -> str:
    try:
        from api.services import home_move

        return home_move.my_device_id() or ""
    except Exception:  # noqa: BLE001 — a trace line never fails a job
        return ""


def trace(*, kind: str, op: str, job: str = "", job_kind: str = "", run: str = "", path: str = "", nbytes: int = 0,
          outcome: str = "", reason: str = "") -> None:
    """One line in the shared trace. Never content, never the environment. Never raises."""
    line = {"t": _now().isoformat(timespec="seconds"), "device": _device_id(), "run": run[:80], "job": job,
            "kind": kind, "job_kind": job_kind, "op": op, "path": path[:300], "bytes": int(nbytes),
            "outcome": outcome, "reason": reason[:200]}
    path_ = trace_path()
    try:
        with _TRACE_LOCK:
            path_.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            _prune(path_)
            fd = os.open(path_, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError as exc:
        logger.warning("device_jobs trace not written ({})", type(exc).__name__)


def _prune(path: Path) -> None:
    try:
        with path.open(encoding="utf-8") as fh:
            first = fh.readline()
    except FileNotFoundError:
        return
    cut = _now() - timedelta(days=KEEP_DAYS)

    def when(line: str) -> datetime:
        try:
            return _parse(json.loads(line).get("t"))
        except ValueError:
            return datetime.min.replace(tzinfo=timezone.utc)

    if not first or when(first) >= cut:
        return
    kept = [ln for ln in path.read_text(encoding="utf-8").splitlines(keepends=True) if when(ln) >= cut]
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.writelines(kept)
    os.replace(tmp, path)


def read_trace(limit: int = 200, *, kind: str | None = None) -> list[dict]:
    try:
        lines = trace_path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    rows = []
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and (kind is None or row.get("kind") == kind):
            rows.append(row)
            if len(rows) >= limit:
                break
    return rows


# --- jobs ----------------------------------------------------------------------------------------------------------


class Refused(Exception):
    def __init__(self, words: str, outcome: str):
        super().__init__(words)
        self.words = words
        self.outcome = outcome


@dataclass
class Job:
    id: str
    kind: str
    subject: str
    requester: dict
    started: float = field(default_factory=time.time)
    state: str = "running"            # running | done | failed | killed | timeout | refused
    result: dict = field(default_factory=dict)
    pgid: int | None = None
    cancel_reason: str = ""
    finished: threading.Event = field(default_factory=threading.Event)
    delivered: bool = False


_JOBS: dict[str, Job] = {}


def running(kind: str | None = None) -> list[Job]:
    return [j for j in list(_JOBS.values()) if j.state == "running" and (kind is None or j.kind == kind)]


def get(job_id: str) -> Job | None:
    return _JOBS.get(job_id)


def latest(kind: str, subject: str) -> Job | None:
    rows = [j for j in _JOBS.values() if j.kind == kind and j.subject == subject]
    return max(rows, key=lambda j: j.started) if rows else None


def admit(kind: str) -> None:
    """The gates every job passes before anything runs: the kind, the switch, the caps, one at a time per kind."""
    spec = KINDS.get(kind)
    if spec is None:
        raise Refused("No such kind of job.", "bad_request")
    if not allowed(kind):
        raise Refused(f"This computer does not let agents {spec.label}. Only its person turns it on, on this "
                      f"computer: the Sleep page → Devices → this computer, or `cicada jobs on {kind}`.", "switched_off")
    jobs, minutes = used(kind)
    if jobs >= spec.max_jobs_per_day:
        raise Refused(f"This computer already ran {jobs} jobs to {spec.label} in the last 24 hours, its limit. Try "
                      "again later.", "cap_jobs")
    if minutes >= spec.max_minutes_per_day:
        raise Refused(f"This computer already spent {spec.max_minutes_per_day} minutes on jobs to {spec.label} in the "
                      "last 24 hours, its limit. Try again later.", "cap_minutes")
    if running(kind):
        raise Refused(f"Another job to {spec.label} is running here; one runs at a time. Ask again when it ends.",
                      "busy")


def launch(kind: str, subject: str, requester: dict, body: Callable[[Job], dict]) -> Job:
    """Admit, then run ``body`` in its own thread; ``body`` returns the result and must honour ``job.cancel_reason``."""
    with _LOCK:
        admit(kind)
        job = Job(id=uuid.uuid4().hex[:12], kind=kind, subject=subject, requester=dict(requester))
        _JOBS[job.id] = job
        _record_use(kind, job.id, 0)
    trace(kind="job", op="start", job=job.id, job_kind=kind, run=str(requester.get("session") or ""), path=subject,
          outcome="allowed", reason=str(requester.get("harness") or ""))

    def run() -> None:
        try:
            job.result = body(job) or {}
            if job.state == "running":
                job.state = job.result.get("state") or "done"
        except Refused as exc:
            job.state, job.result = "refused", {"words": exc.words, "outcome": exc.outcome}
        except Exception as exc:  # noqa: BLE001 — the class only, never its message
            logger.warning("device job {} failed ({})", job.id, type(exc).__name__)
            job.state, job.result = "failed", {"words": f"The job stopped on an error ({type(exc).__name__})."}
        finally:
            seconds = time.time() - job.started
            _record_use(kind, job.id, seconds)
            trace(kind="job", op="end", job=job.id, job_kind=kind, path=subject, outcome=job.state,
                  reason=job.cancel_reason, nbytes=int(job.result.get("output_bytes") or 0))
            job.finished.set()

    threading.Thread(target=run, name=f"device-job-{job.id}", daemon=True).start()
    return job


def cancel(job_id: str, reason: str) -> bool:
    """Kill a running job's whole process group now (this computer's switch, the home's cancel, a time limit)."""
    job = _JOBS.get(job_id)
    if job is None or job.state != "running":
        return False
    job.cancel_reason = reason
    kill_group(job)
    return True


def kill_group(job: Job) -> None:
    if job.pgid:
        for sig in (signal.SIGTERM, None):
            try:
                osproc.kill_tree(job.pgid, sig)
            except (ProcessLookupError, PermissionError):
                return
            time.sleep(0.5)
