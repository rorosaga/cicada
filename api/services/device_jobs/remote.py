"""A job the home asks another of the person's computers to run (G252 slice 3b; machine_sync's pattern, 2026-11-30).

**The home never pushes.** It keeps the request; the computer learns of it in the answer to its own announce
(``jobs: {waiting, cancel}``), pulls it with its own device token over its own route (``POST /sync/devices/me/jobs``),
downloads the code (``GET /sync/devices/me/jobs/{id}/archive``) and posts back only the result (``POST
/sync/devices/me/jobs/{id}/result``). Its own switch decides: off there, the result is a refusal and nothing ran.

**The code, never the token.** What travels is a ``tar.gz`` of the copy the home made of its clone (the agent's edits
included), at most :data:`MAX_ARCHIVE` bytes, its SHA-256 named in the job and checked before anything is unpacked. The
GitHub token never leaves the home; the computer never talks to GitHub for a job.

**Which computer.** The home uses itself when its own switch is on. Otherwise a computer of the group that said, in an
announce within :data:`FRESH_S`, that it allows the kind (``announce_body``'s ``jobs``). None: a refusal in words that
names the switch.

Requests and results live in this process's memory (a restart forgets them: the agent asks again); the archive sits in
``$CICADA_HOME/sync/jobs-out`` (0600) until the computer posted its result or the request lapsed (:data:`LAPSE_S`).
"""
from __future__ import annotations

import hashlib
import os
import tarfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from api.services import device_jobs, private_store

MAX_ARCHIVE = 200 * 1024 * 1024
FRESH_S = 120
LAPSE_S = 30 * 60
RESULT_KEYS = ("state", "exit", "seconds", "command", "step", "failed", "tail", "output_bytes", "why", "words",
               "outcome")
#: What only a ``read`` job's result carries (machine_sync): located quotes and the answer's own fields, never a file.
READ_RESULT_KEYS = ("findings", "answer", "stopped", "calls")
MAX_FINDINGS = 3
FINDING_TEXT = 1200
FINDING_QUOTE = 240


@dataclass
class Request:
    id: str
    device: str
    kind: str
    repo: str
    requester: dict
    archive: Path | None
    sha256: str
    size: int
    #: A ``read`` job's question (its brief, system prompt, model and deadline); a ``test`` job's is empty.
    payload: dict = field(default_factory=dict)
    created: float = field(default_factory=time.time)
    state: str = "waiting"          # waiting | taken | running | done | refused | lapsed
    result: dict = field(default_factory=dict)
    cancel: bool = False
    finished: threading.Event = field(default_factory=threading.Event)
    delivered: bool = False
    started: float = field(default_factory=time.time)

    @property
    def subject(self) -> str:
        return self.repo


_REQUESTS: dict[str, Request] = {}
_ALLOWS: dict[str, dict] = {}          # device id → {"kinds": {...}, "at": monotonic seconds}
_LOCK = threading.RLock()


# --- the home's side -----------------------------------------------------------------------------------------------


def record_allows(device_id: str, part) -> None:
    """A computer's announce said which kinds it allows (``{"test": true}``): kept in memory, fresh for FRESH_S."""
    if not isinstance(part, dict):
        return
    kinds = {k: bool(v) for k, v in part.items() if k in device_jobs.KINDS}
    with _LOCK:
        _ALLOWS[device_id] = {"kinds": kinds, "at": time.monotonic()}


def candidates(kind: str) -> list[str]:
    now = time.monotonic()
    stopped = stopped_here(kind)
    with _LOCK:
        return [d for d, v in _ALLOWS.items() if v["kinds"].get(kind) and now - v["at"] <= FRESH_S and d not in stopped]


def said_allows(device_id: str, kind: str) -> bool | None:
    """What a computer's last announce (within :data:`FRESH_S`) said about ``kind``; ``None`` when it has not said lately."""
    with _LOCK:
        v = _ALLOWS.get(device_id)
    if v is None or time.monotonic() - v["at"] > FRESH_S:
        return None
    return bool(v["kinds"].get(kind))


# --- the home's own stop (ruling 89: revocable from either side) ------------------------------------------------------
#
# The computer's own switch is authoritative for what runs there; this is the main machine's side of the revoke: a
# computer stopped here is never asked, whatever it allows. Kept in ``$CICADA_HOME/sync/jobs-stopped.json`` (0600).

STOPPED_FILE = "jobs-stopped.json"


def _stopped_path() -> Path:
    return private_store.home("sync", STOPPED_FILE)


def stopped_here(kind: str) -> set[str]:
    import json

    try:
        data = json.loads(private_store.read_text(_stopped_path()))
    except (OSError, ValueError):
        return set()
    rows = data.get(kind) if isinstance(data, dict) else None
    return {str(d) for d in rows} if isinstance(rows, list) else set()


def set_stopped_here(device_id: str, kind: str, stopped: bool) -> bool:
    """Stop (or let again) the main machine asking ``device_id`` for ``kind``. Stopping cancels what waits for it."""
    import json

    with _LOCK:
        current = stopped_here(kind)
        (current.add if stopped else current.discard)(str(device_id))
        path = _stopped_path()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            data = json.loads(private_store.read_text(path))
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        data[kind] = sorted(current)
        private_store.write_text(path, json.dumps(data))
        if stopped:
            for r in list(_REQUESTS.values()):
                if r.device == str(device_id) and r.kind == kind and not r.finished.is_set():
                    cancel(r.id)
    device_jobs.trace(kind="job", op="stopped_here" if stopped else "allowed_here", job_kind=kind,
                      reason=f"for {device_id}")
    return stopped


def out_dir() -> Path:
    path = private_store.home("sync", "jobs-out")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def pack(source: Path, dest: Path) -> tuple[str, int]:
    """``source`` as a ``tar.gz`` (links kept as links, never followed); refused past :data:`MAX_ARCHIVE`."""
    with private_store.open_write(dest) as out, tarfile.open(fileobj=out, mode="w:gz") as tar:
        with private_store.raw("a folder's bytes go into the archive as they are"):
            tar.add(str(source), arcname="src", recursive=True)
    size = dest.stat().st_size
    if size > MAX_ARCHIVE:
        private_store.unlink(dest, missing_ok=True)
        raise device_jobs.Refused(f"The repository's copy is {size // 1048576} MB packed, over the "
                                  f"{MAX_ARCHIVE // 1048576} MB sent to another computer.", "too_large")
    digest = hashlib.sha256()
    with private_store.open_bytes(dest) as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest(), size


def send(device_id: str, kind: str, repo: str, source: Path, requester: dict) -> Request:
    lapse()
    job_id = uuid.uuid4().hex[:12]
    archive = out_dir() / f"{job_id}.tar.gz"
    sha, size = pack(source, archive)
    req = Request(job_id, device_id, kind, repo, dict(requester), archive, sha, size)
    with _LOCK:
        _REQUESTS[job_id] = req
    device_jobs.trace(kind="job", op="send", job=job_id, job_kind=kind, path=repo, nbytes=size, outcome="allowed",
                      reason=f"to {device_id}")
    return req


def send_read(device_id: str, subject: str, payload: dict, requester: dict) -> Request:
    """The home asks another computer to read itself for one question (machine_sync's ``read`` kind): no code travels,
    only the question; the answer is located quotes (``read_kind``)."""
    lapse()
    job_id = uuid.uuid4().hex[:12]
    req = Request(job_id, device_id, "read", subject, dict(requester), None, "", 0, dict(payload))
    with _LOCK:
        _REQUESTS[job_id] = req
    device_jobs.trace(kind="job", op="send", job=job_id, job_kind="read", path=subject, outcome="allowed",
                      reason=f"to {device_id}")
    return req


def _drop_archive(r: Request) -> None:
    if r.archive is not None:
        private_store.unlink(r.archive, missing_ok=True)


def latest(kind: str, repo: str) -> Request | None:
    rows = [r for r in _REQUESTS.values() if r.kind == kind and r.repo == repo]
    return max(rows, key=lambda r: r.created) if rows else None


def announce_part(device_id: str) -> dict | None:
    """What a computer's announce answer carries: jobs waiting for it, and the ones the home cancelled."""
    lapse()
    with _LOCK:
        waiting = sum(1 for r in _REQUESTS.values() if r.device == device_id and r.state == "waiting")
        cancel = [r.id for r in _REQUESTS.values() if r.device == device_id and r.cancel and not r.finished.is_set()]
    if not waiting and not cancel:
        return None
    return {"waiting": waiting, "cancel": cancel}


def take(device_id: str) -> list[dict]:
    """The waiting jobs for this computer (its own token): what to run and how to check the code. Handed once."""
    out = []
    with _LOCK:
        for r in _REQUESTS.values():
            if r.device == device_id and r.state == "waiting":
                r.state = "taken"
                spec = {"id": r.id, "kind": r.kind, "repo": r.repo, "sha256": r.sha256, "size": r.size,
                        "script": str(r.requester.get("script") or "")}
                if r.kind == "read":
                    spec["payload"] = dict(r.payload)
                out.append(spec)
    return out


def archive(device_id: str, job_id: str) -> Path | None:
    r = _REQUESTS.get(job_id)
    if (r is None or r.device != device_id or r.state not in ("taken", "running") or r.archive is None
            or not r.archive.is_file()):
        return None                     # a read job has no archive: its code never travels
    r.state = "running"
    return r.archive


def finish(device_id: str, job_id: str, result: dict) -> bool:
    """The computer's result: only the fields a result has, capped, scrubbed again here."""
    from api.services import episode_scrub

    r = _REQUESTS.get(job_id)
    if r is None or r.device != device_id or r.finished.is_set():
        return False
    clean = {k: result.get(k) for k in RESULT_KEYS if k in result}
    failed = clean.get("failed")
    clean["failed"] = [str(n)[:200] for n in failed[:50]] if isinstance(failed, list) else []
    for key in ("tail", "words"):
        if key in clean:
            clean[key], _ = episode_scrub.scrub(str(clean[key] or "")[-4000:])
    if r.kind == "read":                # only a read carries findings: a test result never does
        clean.update(clean_read(result))
    state = str(clean.get("state") or "")
    r.result = clean
    if r.kind == "read":
        r.state = "refused" if state == "refused" else "done"
    else:
        r.state = "refused" if state == "refused" or clean.get("words") and not clean.get("command") else "done"
    _drop_archive(r)
    r.finished.set()
    device_jobs.trace(kind="job", op="result", job=job_id, job_kind=r.kind, path=r.repo,
                      outcome=state or r.state, reason=f"from {device_id}")
    return True


def cancel(job_id: str) -> bool:
    r = _REQUESTS.get(job_id)
    if r is None or r.finished.is_set():
        return False
    r.cancel = True
    if r.state == "waiting":
        r.state, r.result = "refused", {"words": "The run was cancelled before the other computer took it.",
                                         "outcome": "killed"}
        _drop_archive(r)
        r.finished.set()
    return True


def lapse(now: float | None = None) -> None:
    now = time.time() if now is None else now
    with _LOCK:
        for r in list(_REQUESTS.values()):
            if not r.finished.is_set() and now - r.created > LAPSE_S:
                r.state, r.result = "refused", {"words": "The other computer did not run it in time; ask again.",
                                                 "outcome": "lapsed"}
                _drop_archive(r)
                r.finished.set()
            if r.finished.is_set() and now - r.created > 24 * 3600:
                _REQUESTS.pop(r.id, None)


def clean_read(result: dict) -> dict:
    """A read job's result as the home keeps it: at most :data:`MAX_FINDINGS` located quotes with the path and the text
    around each (scrubbed again here, key-shaped ones dropped), and the answer's own fields. Nothing else."""
    from api.services import episode_scrub
    from api.services import harness_files as hf

    findings = []
    for f in (result.get("findings") or [])[:MAX_FINDINGS] if isinstance(result.get("findings"), list) else []:
        if not isinstance(f, dict):
            continue
        where, quote = str(f.get("where") or "")[:500], " ".join(str(f.get("quote") or "").split())
        if not where.startswith("/") or not quote or len(quote) > FINDING_QUOTE:
            continue
        if hf.looks_like_key(quote) or hf.looks_like_key(where):
            continue
        text, _ = episode_scrub.scrub(str(f.get("text") or "")[:FINDING_TEXT])
        side = f.get("side") if f.get("side") in ("a", "b") else ""
        findings.append({"where": where, "quote": quote, "text": text, "side": side})
    answer = result.get("answer") if isinstance(result.get("answer"), dict) else {}
    kept: dict = {}
    if answer.get("status") in ("answered", "not_found", "needs_login", "cannot_tell"):
        kept["status"] = answer["status"]
    if isinstance(answer.get("option"), str):
        kept["option"] = answer["option"][:64]
    if isinstance(answer.get("answer"), str):
        kept["answer"] = episode_scrub.scrub(answer["answer"][:300])[0]
    try:
        kept["confidence"] = float(answer.get("confidence"))
    except (TypeError, ValueError):
        kept["confidence"] = 0.0
    kept["evidence"] = [{"where": f["where"], "quote": f["quote"], **({"side": f["side"]} if f["side"] else {})}
                        for f in findings]
    calls = result.get("calls")
    return {"findings": findings, "answer": kept, "stopped": str(result.get("stopped") or "")[:40],
            "calls": calls if isinstance(calls, int) and not isinstance(calls, bool) else 0}


# --- the computer's side -------------------------------------------------------------------------------------------


def unpack(archive_path: Path, dest: Path, sha256: str, size: int) -> Path:
    """Check the archive is the one named, then unpack only regular files and folders inside ``dest``: no absolute
    path, no ``..``, no link, no device. Returns the source folder."""
    real = archive_path.stat().st_size
    if real != size or real > MAX_ARCHIVE:
        raise device_jobs.Refused("The code that arrived is not the size the home named.", "bad_archive")
    digest = hashlib.sha256()
    with private_store.open_bytes(archive_path) as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    if digest.hexdigest() != sha256:
        raise device_jobs.Refused("The code that arrived is not the code the home sent.", "bad_archive")
    dest.mkdir(parents=True, exist_ok=True, mode=0o700)
    base = dest.resolve()
    with private_store.open_bytes(archive_path) as packed, tarfile.open(fileobj=packed, mode="r:gz") as tar:
        for member in tar.getmembers():
            name = member.name
            target = (base / name).resolve()
            if name.startswith("/") or ".." in Path(name).parts or (target != base and base not in target.parents):
                raise device_jobs.Refused("The code that arrived names a path outside its folder.", "bad_archive")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                src = tar.extractfile(member)
                if src is None:
                    continue
                with private_store.open_write(target) as out:
                    while chunk := src.read(1 << 20):
                        out.write(chunk)
                os.chmod(target, (member.mode & 0o755) | 0o600)
            # links, devices and fifos are skipped: a test's code never needs them from another computer
    source = base / "src"
    if not source.is_dir():
        raise device_jobs.Refused("The code that arrived is empty.", "bad_archive")
    return source


def run_taken(spec: dict, fetch_archive, post_result) -> None:
    """Run one job the home handed this computer. ``fetch_archive(job_id, dest_path) -> bool`` downloads the code with
    this computer's own token; ``post_result(job_id, result)`` sends the result. Its own switch, caps and sandbox
    decide, exactly as for a job of its own."""
    import shutil

    from api.services.device_jobs import test_kind

    job_id = str(spec.get("id") or "")
    kind = str(spec.get("kind") or "")
    repo = str(spec.get("repo") or "")
    if kind == "read" and job_id:
        _run_read(job_id, repo, spec.get("payload"), post_result)
        return
    if kind != "test" or not job_id or not repo:
        post_result(job_id, {"state": "refused", "words": "This computer does not run that kind of job.",
                             "outcome": "bad_request"})
        return
    try:
        device_jobs.admit(kind)
    except device_jobs.Refused as exc:
        post_result(job_id, {"state": "refused", "words": exc.words, "outcome": exc.outcome})
        return
    work = device_jobs.jobs_root() / f"in-{job_id}"
    archive_path = work.with_suffix(".tar.gz")
    try:
        work.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not fetch_archive(job_id, archive_path):
            post_result(job_id, {"state": "refused", "words": "The code could not be fetched from the home.",
                                 "outcome": "unreachable"})
            return
        source = unpack(archive_path, work, str(spec.get("sha256") or ""), int(spec.get("size") or -1))
        script = str(spec.get("script") or "") or None
        job = device_jobs.launch(kind, repo, {"home_job": job_id},
                                 lambda j: test_kind.run(j, repo=repo, source=source, script=script))
        REMOTE_LOCAL[job_id] = job.id
        job.finished.wait()
        result = dict(job.result or {})
        result.setdefault("state", job.state)
        post_result(job_id, result)
    except device_jobs.Refused as exc:
        post_result(job_id, {"state": "refused", "words": exc.words, "outcome": exc.outcome})
    finally:
        private_store.unlink(archive_path, missing_ok=True)
        with private_store.raw("the job's sandbox goes"):
            shutil.rmtree(work, ignore_errors=True)
        REMOTE_LOCAL.pop(job_id, None)


def _run_read(job_id: str, subject: str, payload, post_result) -> None:
    """A read the home asked of this computer: its own switch, caps and sandbox decide (``read_kind``)."""
    from api.services.device_jobs import read_kind

    if not isinstance(payload, dict):
        post_result(job_id, {"state": "refused", "words": "The question did not arrive whole.", "outcome": "bad_request"})
        return
    try:
        job = device_jobs.launch("read", subject or "question", {"home_job": job_id},
                                 lambda j: read_kind.run(j, payload))
    except device_jobs.Refused as exc:
        post_result(job_id, {"state": "refused", "words": exc.words, "outcome": exc.outcome})
        return
    REMOTE_LOCAL[job_id] = job.id
    try:
        job.finished.wait()
        result = dict(job.result or {})
        result.setdefault("state", job.state)
        if job.state == "refused":
            result["state"] = "refused"
        post_result(job_id, result)
    finally:
        REMOTE_LOCAL.pop(job_id, None)


#: The home's job id → this computer's own job id, for a cancel from the home.
REMOTE_LOCAL: dict[str, str] = {}


def cancel_from_home(job_ids) -> None:
    for jid in job_ids or []:
        local = REMOTE_LOCAL.get(str(jid))
        if local:
            device_jobs.cancel(local, "cancelled by the home")


def allows_part() -> dict:
    """What this computer's announce says it allows (``{"test": bool}``)."""
    return {name: device_jobs.allowed(name) for name in device_jobs.KINDS}

