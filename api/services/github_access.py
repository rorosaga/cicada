"""Agents read the person's GitHub through their connection, and every read is logged (G252, owner 2026-11-30: "if i
have my github connected with my account, agents should be able to clone repos, test things, look at things etc.").

**What an agent may read.** The repositories the last sync found (the person's own and their stars), and, for one
repository: a folder's listing, a file, its issues and one issue with its comments, its pull requests and one pull
request with its changed files. Every request is a ``GET`` to ``api.github.com`` through the connector's own guarded
transport (``github.TRANSPORT``: that host only, ``net_guard``'s address rule, no redirect, no cookie, 4 s, ≤ 512 KB),
with the person's token when connected (renewed first when due) and none otherwise, so a public repository reads either
way. **Nothing here writes to GitHub**: the app's token is read-only by its permissions, and no ``POST``, ``PATCH`` or
``DELETE`` is built. What GitHub returns is a third party's words: the reply carries it as data, fenced by the door.

**Permissions.** Cicada's GitHub App holds *Metadata* and *Contents* read (the list, a folder, a file) and *Starring*.
Issues and pull requests need *Issues* and *Pull requests* read on the app; until the app's owner adds them (and the
person accepts them on their installation), a private repository's issues answer 403 "Resource not accessible by
integration", which reads as that, in words, never as a refused sign-in. A public repository's issues read regardless.

**The access log.** Every call, answered or refused, appends one line to ``$CICADA_HOME/github/access.jsonl`` (0600,
outside every bank and git; kept :data:`KEEP_DAYS` days): when, which door and harness, the session id, the repository,
the operation, its target (a path inside the repository or a number), the outcome and how many bytes GitHub sent. Never
a byte of what was read. ``GET /sources/github/access`` and ``cicada github access`` show it; Disconnect leaves it (it
is the person's record of what agents read, not the connection's state).
"""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from loguru import logger

from api.services.connectors import github, github_auth, tier2

OPS = ("repos", "tree", "file", "issues", "issue", "pulls", "pull", "clone", "test")
STATES = ("open", "closed", "all")
LOG_DIR = "github"
LOG_FILE = "access.jsonl"
KEEP_DAYS = 30
#: Rows of a list a reply shows (one GitHub page of it); ``page`` reads the next.
PER_PAGE = 30
#: The most of one file a reply carries; past it the reply says how much is left (a clone reads the rest).
FILE_CHARS = 60_000
BODY_CHARS = 4_000
COMMENT_CHARS = 1_500
PATCH_CHARS = 24_000
MAX_LIST = 300
_REF_RE = re.compile(r"[A-Za-z0-9._/-]{1,200}")
_LOCK = threading.Lock()


class AccessError(Exception):
    """A read GitHub or Cicada refused, in the person's words; ``outcome`` is the log's enum."""

    def __init__(self, words: str, outcome: str):
        super().__init__(words)
        self.words = words
        self.outcome = outcome


@dataclass
class Read:
    """One answered read: Cicada's own line, the third party's text, and what the log keeps."""

    head: str
    body: str
    nbytes: int = 0


# --- the log -------------------------------------------------------------------------------------------------------


def log_path() -> Path:
    from api.services import runtime_layout

    return runtime_layout.cicada_home() / LOG_DIR / LOG_FILE


def _now() -> datetime:
    return datetime.now(timezone.utc)


def log_access(*, op: str, repo: str = "", target: str = "", outcome: str, nbytes: int = 0, door: str = "",
               harness: str = "", session: str = "") -> None:
    """Append one line; past :data:`KEEP_DAYS` the oldest lines go. Never raises: a log that cannot be written is
    logged as that, and the read it records still answers."""
    entry = {"at": _now().isoformat(timespec="seconds"), "door": door[:32], "harness": harness[:64],
             "session": session[:80], "repo": repo[:200], "op": op, "target": target[:300], "outcome": outcome,
             "bytes": int(nbytes)}
    path = log_path()
    try:
        with _LOCK:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            _prune(path)
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as exc:
        logger.warning("github access log not written ({})", type(exc).__name__)


def _prune(path: Path) -> None:
    """Drop lines older than :data:`KEEP_DAYS`, only when the first line is (one line read on the common path)."""
    try:
        with path.open(encoding="utf-8") as fh:
            first = fh.readline()
    except FileNotFoundError:
        return
    cut = _now() - timedelta(days=KEEP_DAYS)
    if not first or _when(first) >= cut:
        return
    kept = [line for line in path.read_text(encoding="utf-8").splitlines(keepends=True) if _when(line) >= cut]
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.writelines(kept)
    os.replace(tmp, path)


def _when(line: str) -> datetime:
    try:
        when = datetime.fromisoformat(json.loads(line)["at"])
    except (ValueError, KeyError, TypeError):
        return datetime.min.replace(tzinfo=timezone.utc)
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def read_log(limit: int = 200) -> list[dict]:
    """The newest ``limit`` lines, newest first; lines past :data:`KEEP_DAYS` are left out even before a prune."""
    try:
        lines = log_path().read_text(encoding="utf-8").splitlines()
    except (FileNotFoundError, OSError):
        return []
    cut = _now() - timedelta(days=KEEP_DAYS)
    rows = []
    for line in reversed(lines):
        if len(rows) >= max(1, min(int(limit), 2000)):
            break
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and _when(line) >= cut:
            rows.append(row)
    return rows


# --- requests ------------------------------------------------------------------------------------------------------


def _headers(token: str, accept: str | None = None) -> dict:
    headers = github.auth_headers(token)
    if accept:
        headers["Accept"] = accept
    return headers


async def _get(token: str, path: str, params: dict | None = None, *, what: str = "") -> tuple[object, int]:
    """One ``GET``; (body, bytes). Every status GitHub can answer becomes an :class:`AccessError` in words."""
    try:
        resp = await github.TRANSPORT("GET", github.API_BASE + path, headers=_headers(token),
                                      params={k: v for k, v in (params or {}).items() if v is not None} or None)
    except tier2.Refused as exc:
        raise AccessError(exc.words, "too_large" if "more than" in exc.words else "failed") from None
    except Exception as exc:  # a network error, a guard's refusal: the class only, never its message
        raise AccessError(f"GitHub could not be reached ({type(exc).__name__}). Try again in a moment.",
                          "unreachable") from None
    body = resp.body
    nbytes = len(json.dumps(body)) if body is not None else 0
    if resp.status == 200:
        return body, nbytes
    message = str(body.get("message") or "") if isinstance(body, dict) else ""
    if resp.status == 429:
        raise AccessError("GitHub asked Cicada to slow down. Try again in a few minutes.", "rate_limited")
    if resp.status == 401:
        raise AccessError("GitHub refused Cicada's sign-in. The person connects GitHub again in Sources → GitHub.",
                          "signed_out")
    if resp.status == 403 and "not accessible by integration" in message.lower():
        raise AccessError(
            f"Cicada's GitHub app may not read {what or 'this'} on this repository. Issues and pull requests need the "
            "app's Issues and Pull requests read permission, which its owner adds on GitHub and the person accepts "
            "on their installation.", "no_permission")
    if resp.status in (403, 404):
        raise AccessError(
            f"GitHub has no {what or 'such thing'} there that Cicada can see. A private repository is visible only "
            "when the person connected GitHub and installed Cicada's app on it (Sources → GitHub).", "not_found")
    raise AccessError(f"GitHub had a problem answering (HTTP {resp.status}).", "failed")


def _repo(value: str) -> str:
    full = github.parse_repo(value or "")
    if not full:
        raise AccessError("Give the repository as owner/name or its github.com link.", "bad_request")
    return full


def _path(value: str | None) -> str:
    parts = [p for p in str(value or "").strip().strip("/").split("/") if p]
    if any(p in (".", "..") or len(p) > 255 for p in parts) or len("/".join(parts)) > 1000:
        raise AccessError("That path is not one inside the repository.", "bad_request")
    return "/".join(quote(p, safe="") for p in parts)


def _ref(value: str | None) -> str | None:
    ref = str(value or "").strip()
    if not ref:
        return None
    if not _REF_RE.fullmatch(ref) or ".." in ref:
        raise AccessError("That ref is not a branch, tag or commit name.", "bad_request")
    return ref


def _number(value) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = 0
    if number <= 0:
        raise AccessError("Give the issue or pull request's number.", "bad_request")
    return number


def _page(value) -> int:
    try:
        return max(1, min(int(value or 1), 100))
    except (TypeError, ValueError):
        return 1


def _cut(text, cap: int) -> str:
    text = str(text or "").replace("\r\n", "\n").strip()
    return text if len(text) <= cap else text[:cap].rstrip() + f"\n… ({len(text) - cap:,} more characters)"


def _who(row) -> str:
    user = row.get("user") if isinstance(row, dict) else None
    return str(user.get("login") or "") if isinstance(user, dict) else ""


def _day(value) -> str:
    return str(value or "")[:10]


# --- the reads -----------------------------------------------------------------------------------------------------


def _repos(memory_path: Path) -> Read:
    from api.services import github_repos

    own = github_repos.owned(memory_path)
    stars = [r for r in github_repos.starred(memory_path) if r.get("starred")]
    lines = [f"Your repositories ({len(own)}):"]
    lines += [f"- {r['full_name']}" + (" (private)" if r.get("private") else "") for r in own[:MAX_LIST]]
    lines += ["", f"Starred ({len(stars)}):"]
    lines += [f"- {r['full_name']}" for r in stars[:MAX_LIST]]
    if len(own) > MAX_LIST or len(stars) > MAX_LIST:
        lines.append(f"(the first {MAX_LIST} of each)")
    head = ("From the last GitHub sync." if github.is_connected() else
            "GitHub is not connected, so only repositories already in memory are listed.")
    return Read(head, "\n".join(lines))


async def _tree(token: str, repo: str, path: str, ref: str | None) -> Read:
    body, n = await _get(token, f"repos/{repo}/contents/{path}".rstrip("/"), {"ref": ref}, what="folder")
    if isinstance(body, dict):
        raise AccessError("That path is a file; read it with op=file.", "bad_request")
    rows = [r for r in body if isinstance(r, dict)] if isinstance(body, list) else []
    rows.sort(key=lambda r: (r.get("type") != "dir", str(r.get("name") or "").lower()))
    lines = [f"{r.get('name')}/" if r.get("type") == "dir" else f"{r.get('name')}  ({int(r.get('size') or 0):,} bytes)"
             for r in rows[:MAX_LIST]]
    if len(rows) > MAX_LIST:
        lines.append(f"… and {len(rows) - MAX_LIST} more")
    return Read(f"{repo}/{path or ''} at {ref or 'the default branch'}: {len(rows)} entries.", "\n".join(lines), n)


async def _file(token: str, repo: str, path: str, ref: str | None) -> Read:
    if not path:
        raise AccessError("Give the file's path inside the repository.", "bad_request")
    body, n = await _get(token, f"repos/{repo}/contents/{path}", {"ref": ref}, what="file")
    if isinstance(body, list):
        raise AccessError("That path is a folder; list it with op=tree.", "bad_request")
    if not isinstance(body, dict) or body.get("type") != "file":
        raise AccessError("That path is not a file Cicada can read (a link or a submodule).", "bad_request")
    if body.get("encoding") != "base64" or not body.get("content"):
        raise AccessError("GitHub sends this file only through a clone (it is over 1 MB).", "too_large")
    raw = base64.b64decode(str(body["content"]), validate=False)
    if b"\x00" in raw[:8192]:
        raise AccessError("That file is binary, not text.", "binary")
    text = raw.decode("utf-8", errors="replace")
    more = len(text) - FILE_CHARS
    head = f"{repo}/{path} at {ref or 'the default branch'} ({len(raw):,} bytes)"
    if more > 0:
        text = text[:FILE_CHARS]
        head += f"; the first {FILE_CHARS:,} characters, {more:,} more not shown"
    return Read(head + ".", text, n)


async def _list(token: str, repo: str, kind: str, state: str, page: int) -> Read:
    path = f"repos/{repo}/{'issues' if kind == 'issues' else 'pulls'}"
    params = {"state": state, "per_page": PER_PAGE, "page": page}
    if kind == "issues":
        params["sort"] = "updated"
    body, n = await _get(token, path, params, what="issues" if kind == "issues" else "pull requests")
    rows = [r for r in body if isinstance(r, dict)] if isinstance(body, list) else []
    if kind == "issues":
        rows = [r for r in rows if "pull_request" not in r]       # GitHub lists pull requests among issues
    lines = []
    for r in rows:
        extra = f", {int(r.get('comments') or 0)} comments" if kind == "issues" else ""
        draft = " (draft)" if r.get("draft") else ""
        lines.append(f"#{r.get('number')} [{r.get('state')}]{draft} {_cut(r.get('title'), 200)} — by {_who(r)}, "
                     f"updated {_day(r.get('updated_at'))}{extra}")
    noun = "issues" if kind == "issues" else "pull requests"
    tail = f" More may be on page {page + 1}." if len(body or []) >= PER_PAGE else ""
    return Read(f"{repo}: {state} {noun}, page {page} ({len(lines)} shown).{tail}", "\n".join(lines) or "(none)", n)


async def _comments(token: str, repo: str, number: int) -> tuple[list[str], int]:
    body, n = await _get(token, f"repos/{repo}/issues/{number}/comments", {"per_page": PER_PAGE}, what="comments")
    rows = [r for r in body if isinstance(r, dict)] if isinstance(body, list) else []
    return [f"— {_who(r)}, {_day(r.get('created_at'))}:\n{_cut(r.get('body'), COMMENT_CHARS)}" for r in rows], n


async def _issue(token: str, repo: str, number: int) -> Read:
    body, n = await _get(token, f"repos/{repo}/issues/{number}", what="issue")
    if not isinstance(body, dict):
        raise AccessError("GitHub sent no issue.", "failed")
    if "pull_request" in body:
        return await _pull(token, repo, number)
    comments, m = await _comments(token, repo, number) if body.get("comments") else ([], 0)
    labels = ", ".join(str(lab.get("name")) for lab in body.get("labels") or [] if isinstance(lab, dict))
    text = "\n".join([f"#{number} {body.get('title')}", f"state: {body.get('state')}, by {_who(body)}, opened "
                      f"{_day(body.get('created_at'))}" + (f", labels: {labels}" if labels else ""), "",
                      _cut(body.get("body"), BODY_CHARS), "", *comments])
    return Read(f"{repo} issue #{number}, {len(comments)} comments shown.", text, n + m)


async def _pull(token: str, repo: str, number: int) -> Read:
    body, n = await _get(token, f"repos/{repo}/pulls/{number}", what="pull request")
    if not isinstance(body, dict):
        raise AccessError("GitHub sent no pull request.", "failed")
    files, m = await _get(token, f"repos/{repo}/pulls/{number}/files", {"per_page": 100}, what="pull request")
    rows = [r for r in files if isinstance(r, dict)] if isinstance(files, list) else []
    comments, k = await _comments(token, repo, number) if body.get("comments") else ([], 0)
    base_ref = (body.get("base") or {}).get("ref") if isinstance(body.get("base"), dict) else ""
    head_ref = (body.get("head") or {}).get("ref") if isinstance(body.get("head"), dict) else ""
    state = "merged" if body.get("merged_at") else str(body.get("state"))
    lines = [f"#{number} {body.get('title')}",
             f"state: {state}{' (draft)' if body.get('draft') else ''}, by {_who(body)}, {head_ref} → {base_ref}, "
             f"+{body.get('additions', 0)} −{body.get('deletions', 0)} in {body.get('changed_files', len(rows))} files",
             "", _cut(body.get("body"), BODY_CHARS), "", "Files:"]
    budget = PATCH_CHARS
    for r in rows:
        lines.append(f"{r.get('status')} {r.get('filename')} (+{r.get('additions', 0)} −{r.get('deletions', 0)})")
        patch = str(r.get("patch") or "")
        if patch and budget > 0:
            lines.append(_cut(patch, budget))
            budget -= len(patch)
    if budget <= 0:
        lines.append("(diffs past this point not shown; clone the repository to read them)")
    lines += ["", *comments]
    return Read(f"{repo} pull request #{number}, {len(rows)} files.", "\n".join(lines), n + m + k)


async def _clone(token: str, repo: str, ref: str | None) -> Read:
    """A clone in Cicada's own folder (`github_clones`); the repository's record first, for its size and to say in
    words when it is out of sight."""
    import asyncio

    from api.services import github_clones

    record, n = await _get(token, f"repos/{repo}", what="repository")
    size = record.get("size") if isinstance(record, dict) else None
    try:
        made = await asyncio.to_thread(github_clones.clone, repo, ref=ref, token=token,
                                       reported_kb=size if isinstance(size, int) else None)
    except github_clones.CloneError as exc:
        raise AccessError(exc.words, exc.outcome) from None
    head = (f"{'Cloned' if made.fresh else 'Updated the clone of'} {repo} at {made.commit[:12]}"
            f"{' (' + made.ref + ')' if made.ref else ''} into {made.path} ({made.size_bytes / 1048576:.1f} MB). It is "
            f"Cicada's shallow copy, made with the person's read-only connection: read and run things there, never push "
            f"from it. A clone unused for {github_clones.IDLE_DAYS} days is removed.")
    return Read(head, "", n)


#: How long a ``test`` call waits for its job before it answers "still running" (under the client's 200 s).
TEST_WAIT_S = 150


def _test_words(job) -> Read:
    r = job.result or {}
    if not job.finished.is_set():
        where = f" on {job.device}" if getattr(job, "device", "") else ""
        return Read(f"The tests of {job.subject} are still running{where} (job {job.id}, "
                    f"{int(time.time() - job.started)} s so far). Ask again with op=test for this repository to get "
                    "the result; nothing new starts while it runs.", "")
    if (job.state in ("refused", "failed") or r.get("state") == "refused") and r.get("words"):
        raise AccessError(str(r["words"]), str(r.get("outcome") or job.state))
    failed = r.get("failed") or []
    state = {"passed": "passed", "failed": "failed", "timeout": "stopped at its time limit",
             "killed": f"was stopped ({r.get('why') or 'cancelled'})"}.get(str(r.get("state")), str(r.get("state")))
    where = f" on {job.device}" if getattr(job, "device", "") else ""
    head = (f"`{r.get('command')}` on {job.subject}{where} {state}: exit {r.get('exit')}, {r.get('seconds')} s"
            + (f", in the {r.get('step')} step" if r.get("step") == "dependencies" else "")
            + (f", {len(failed)} failing" if failed else "") + ". It ran sandboxed on a copy of Cicada's clone (no "
            "secrets, network to package registries only); the clone itself is unchanged.")
    body = ("Failing:\n" + "\n".join(f"- {n}" for n in failed) + "\n\n" if failed else "") + \
        "Last of the output:\n" + str(r.get("tail") or "")
    return Read(head, body, int(r.get("output_bytes") or 0))


async def _test(token: str, repo: str, script: str, requester: dict) -> Read:
    """Run the repository's own tests, sandboxed, on this computer (`device_jobs`, kind ``test``), on its person's yes."""
    import asyncio

    from api.services import device_jobs, github_clones
    from api.services.device_jobs import test_kind

    from api.services.device_jobs import remote

    open_jobs = [j for j in (device_jobs.latest("test", repo), remote.latest("test", repo))
                 if j is not None and (not j.finished.is_set() or not j.delivered)]
    if open_jobs:
        job = max(open_jobs, key=lambda j: j.started)
        await asyncio.to_thread(job.finished.wait, TEST_WAIT_S)
        return _deliver(job)
    # Where: this computer when its person allows it; else a computer of the group whose person does (G252 3b).
    elsewhere = None if device_jobs.allowed("test") else next(iter(remote.candidates("test")), None)
    if elsewhere is None:
        try:
            device_jobs.admit("test")          # refuse before a clone is made for nothing
        except device_jobs.Refused as exc:
            raise AccessError(exc.words, exc.outcome) from None
    if not github_clones.exists(repo):
        await _clone(token, repo, None)
    source = github_clones.folder(repo)
    try:
        if elsewhere is not None:
            job = await asyncio.to_thread(remote.send, elsewhere, "test", repo, source,
                                          {**requester, "script": script or ""})
        else:
            job = device_jobs.launch("test", repo, requester,
                                     lambda j: test_kind.run(j, repo=repo, source=source, script=script or None))
    except device_jobs.Refused as exc:
        raise AccessError(exc.words, exc.outcome) from None
    await asyncio.to_thread(job.finished.wait, TEST_WAIT_S)
    return _deliver(job)


def _deliver(job) -> Read:
    """A finished job's answer is given once (a refusal included), so the next call starts a fresh run."""
    job.delivered = job.finished.is_set()
    return _test_words(job)


def _target(op: str, path: str, number, ref: str = "") -> str:
    if op in ("tree", "file"):
        return path
    if op == "clone":
        return ref
    if op == "test":
        return path
    if op in ("issue", "pull"):
        return str(number or "")
    return ""


async def read(memory_path: Path, op: str, *, repo: str = "", path: str = "", ref: str = "", number=None,
               state: str = "open", page=None, door: str = "", harness: str = "", session: str = "") -> Read:
    """One agent read, logged whatever it answers. Raises :class:`AccessError` with the words to show."""
    full = ""
    nbytes = 0
    try:
        if op not in OPS:
            raise AccessError(f"op is one of {', '.join(OPS)}.", "bad_request")
        if op == "repos":
            result = _repos(memory_path)
        else:
            full = _repo(repo)
            await github_auth.fresh_token()
            token = tier2.token(github) if github.is_connected() else ""
            state = state if state in STATES else "open"
            if op == "tree":
                result = await _tree(token, full, _path(path), _ref(ref))
            elif op == "file":
                result = await _file(token, full, _path(path), _ref(ref))
            elif op in ("issues", "pulls"):
                result = await _list(token, full, op, state, _page(page))
            elif op == "issue":
                result = await _issue(token, full, _number(number))
            elif op == "clone":
                result = await _clone(token, full, _ref(ref))
            elif op == "test":
                result = await _test(token, full, str(path or "").strip()[:20],
                                     {"door": door, "harness": harness, "session": session})
            else:
                result = await _pull(token, full, _number(number))
        nbytes = result.nbytes
    except AccessError as exc:
        log_access(op=op if op in OPS else "unknown", repo=full, target=_target(op, path, number, ref),
                   outcome=exc.outcome, door=door, harness=harness, session=session)
        raise
    log_access(op=op, repo=full, target=_target(op, path, number, ref), outcome="read", nbytes=nbytes, door=door,
               harness=harness, session=session)
    return result
