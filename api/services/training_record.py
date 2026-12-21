"""The training record: what Cicada asked its models and what they answered, kept on this computer (ruling 115, G283).

The owner wants to train local models on Cicada's own work later, and nothing kept a prompt or a reply. With the person's
switch on, every model call Cicada makes is written here whole: the messages as the engine was sent them (after
``sensitive_hold``, so what was held back from the engine is not here either), the reply with its tool calls, and which
model, step, settings, run, tokens, cost and time. **Not the activity traces** (G218, ``trace_store``: what the person did
on their Mac), **not the judge log** (ruling 107: ids and bands), **not telemetry** (ids and enums, and it stays so).

**Where.** ``$CICADA_HOME/training-record/<bank>.db``: outside every bank and git, 0600 in a 0700 folder, Time Machine
asked to skip it. Every record is sealed by itself (``trace_seal``: AES-256-GCM, bound to its id) under a key of its own
(``training-record.key``, ``trace_keys``' custody). Beside a sealed record stand only a random id, a time and a size. No
route or tool serves a record, no backup, export of a memory, sync or bug report carries one.

**Off by default.** ``training-record-on`` in ``$CICADA_HOME`` is the switch, this computer's alone. Never a demo bank.

**It never costs a call anything.** The seam (``providers.resolve_llm_fn``) hands :func:`note` references and goes on;
one thread packs, seals and writes. Every failure is swallowed and counted, a queue that is full drops the record.

**Full.** At :data:`MAX_BYTES` it stops, keeps what it has and says so (:func:`status`); nothing old is dropped quietly,
since a record with a hole in it trains worse than a shorter one.

**A delete reaches it at once** (:func:`forget`), not after 30 days: the person's Delete of a conversation, a forget, a
hard delete, a sensitive value they remove, a bank put in the trash. A record goes whole when it names a removed
conversation or page, holds a removed value, or repeats :data:`RUN` words in a row of the removed text (words that are
Cicada's own source, a prompt pasted into a chat, do not count). It errs towards taking too much. The job is kept sealed
beside the records until it is done, so a restart cannot lose it, and :func:`records` finishes it before it reads.
"""
from __future__ import annotations

import atexit
import contextlib
import contextvars
import hashlib
import hmac
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import zlib
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator

from loguru import logger

from api.services import private_store, trace_keys, trace_seal

DIRNAME = "training-record"
SWITCH = "training-record-on"
KEY_NAME = "training-record"
VERSION = 1
#: What the whole folder may take. About a year of the owner's days (storage.md, measured on a synthetic bank).
MAX_BYTES = 2 * 1024 ** 3
#: Below this much free disk nothing is written.
MIN_FREE = 2 * 1024 ** 3
#: What may wait for the thread. A call past either bound is not recorded.
QUEUE_CALLS = 256
QUEUE_BYTES = 64 * 1024 ** 2
#: This many words in a row of a removed text take a record with them.
RUN = 6
#: A call that began before a delete and ended after it is checked against it for this long.
STILL_OPEN_S = 1800.0

_SCHEMA = """
PRAGMA secure_delete = ON;
CREATE TABLE IF NOT EXISTS calls (n INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, at TEXT, prompt TEXT, body BLOB);
CREATE TABLE IF NOT EXISTS prompts (id TEXT PRIMARY KEY, body BLOB);
CREATE TABLE IF NOT EXISTS forgets (id TEXT PRIMARY KEY, body BLOB);
"""

_lock = threading.RLock()                     # who adds to the files; short
_sweep = threading.RLock()                    # who does the waiting deletes; may take minutes, and nobody waits on it but a reader
_wake = threading.Condition()
_queue: deque[tuple[Path, dict, int]] = deque()
_queued_bytes = 0
_busy = False
_thread: threading.Thread | None = None
_missed = 0
_recent: list[tuple[float, "Forget"]] = []

#: What the call in flight is about, as its caller knows it: ids only.
_ABOUT: contextvars.ContextVar[dict[str, tuple[str, ...]]] = contextvars.ContextVar("training_record_about", default={})


# --------------------------------------------------------------------------- the switch


def folder() -> Path:
    return private_store.home(DIRNAME)


def keys() -> trace_keys.KeyProvider:
    return trace_keys.provider(KEY_NAME)


def on() -> bool:
    try:
        return private_store.home(SWITCH).is_file()
    except OSError:
        return False


def turn_on() -> dict:
    """The person's switch. Makes the folder and the key once; what was kept before stays readable."""
    root = folder()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.chmod(0o700)
    if keys().load() is None:
        keys().create()
    trace_keys.exclude_from_backup(root)
    private_store.touch(private_store.home(SWITCH))
    return status()


def turn_off() -> dict:
    """Records nothing more. What is kept stays until :func:`wipe`."""
    private_store.home(SWITCH).unlink(missing_ok=True)
    return status()


def wipe() -> dict:
    """Off, and everything kept is gone: the key first, so any copy left anywhere is noise."""
    global _queued_bytes
    turn_off()
    with _wake:
        _queue.clear()
        _queued_bytes = 0
    with _sweep, _lock:
        keys().destroy()
        with private_store.raw("removes the whole training record, never reading it"):
            shutil.rmtree(folder(), ignore_errors=True)
    return status()


def _files() -> list[Path]:
    return private_store.paths(folder(), "*.db") if folder().is_dir() else []


def size() -> int:
    if not folder().is_dir():
        return 0
    with private_store.raw("sizes only"):
        return sum(p.stat().st_size for p in folder().iterdir() if p.is_file())


def status() -> dict:
    """What Settings shows: counts and sizes, never a word of a record. ``stopped``: ``full``, ``disk``, ``key`` or None."""
    count, first = 0, None
    for path in _files():
        with contextlib.suppress(Exception), _db(path) as db:
            n, at = db.execute("SELECT COUNT(*), MIN(at) FROM calls").fetchone()
            count += n
            first = min(filter(None, (first, at)), default=None)
    used, stopped = size(), None
    if on():
        stopped = "key" if _key() is None else "full" if used >= MAX_BYTES else "disk" if _disk_low() else None
    return {"on": on(), "records": count, "since": first, "bytes": used, "max_bytes": MAX_BYTES, "stopped": stopped,
            "missed": _missed}


def _disk_low() -> bool:
    try:
        return shutil.disk_usage(folder()).free < MIN_FREE
    except OSError:
        return False


def _key() -> bytes | None:
    try:
        return keys().load()
    except trace_keys.KeyRefused:
        return None


# --------------------------------------------------------------------------- what a call is about


@contextlib.contextmanager
def about(**ids: Iterable[str]) -> Iterator[None]:
    """Name what the calls made inside this block are about: ``episodes=``, ``pages=``, ``questions=``, ``mention=``.
    Ids only; nested blocks add up. Costs a small dict whether or not the switch is on."""
    now = dict(_ABOUT.get())
    for kind, values in ids.items():
        now[kind] = tuple(dict.fromkeys((*now.get(kind, ()), *(str(v) for v in values if v))))
    token = _ABOUT.set(now)
    try:
        yield
    finally:
        _ABOUT.reset(token)


# --------------------------------------------------------------------------- the seam's side


def _held(value):
    """``value`` with its own containers: the caller may go on changing its list. Strings are shared, never copied."""
    if isinstance(value, dict):
        return {str(k): _held(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_held(v) for v in value]
    return value


def _length(value) -> int:
    if isinstance(value, str):
        return len(value)
    if isinstance(value, dict):
        return sum(_length(v) for v in value.values())
    if isinstance(value, list):
        return sum(_length(v) for v in value)
    return 8


def _get(obj, name):
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def _reply(resp) -> dict | None:
    """The answer's own parts, off any engine's response shape."""
    if resp is None:
        return None
    choices = _get(resp, "choices") or []
    choice = choices[0] if choices else None
    message = _get(choice, "message")
    out = {"content": _get(message, "content")}
    for name in ("reasoning_content", "tool_calls"):
        value = _get(message, name)
        if value:
            out[name] = [v.model_dump() if hasattr(v, "model_dump") else _held(v) for v in value] \
                if isinstance(value, list) else str(value)
    if _get(choice, "finish_reason"):
        out["finish_reason"] = str(_get(choice, "finish_reason"))
    for name in ("tool_uses", "tool_results", "search_results"):   # a plan's or a key's own web search
        value = _get(resp, name)
        if value:
            out[name] = _held(value)
    return out


def note(memory_path, *, sent: dict, resp=None, error: str | None = None, **facts) -> None:
    """One call that was made: ``sent`` holds ``messages`` and ``options`` as the engine got them, ``facts`` the rest
    (stage, models, tokens, cost, time). A call with no answer keeps no messages. Never raises, never waits."""
    global _queued_bytes, _missed
    try:
        if memory_path is None or not on():
            return
        reply = _reply(resp)
        record = {"v": VERSION, "id": uuid.uuid4().hex, "at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                  "input": _held(sent.get("messages")) if reply is not None else None, "output": reply,
                  "options": _held(sent.get("options") or {}), "about": {k: list(v) for k, v in _ABOUT.get().items()},
                  **{k: v for k, v in facts.items() if v is not None}, **({"error": error} if error else {})}
        weight = _length(record)
        with _wake:
            if len(_queue) >= QUEUE_CALLS or _queued_bytes + weight > QUEUE_BYTES:
                _missed += 1
                return
            _queue.append((Path(memory_path), record, weight))
            _queued_bytes += weight
            _start()
            _wake.notify_all()
    except Exception as exc:  # noqa: BLE001 - the record never costs a call anything
        _missed += 1
        logger.info(f"training record: a call was not kept ({type(exc).__name__})")


# --------------------------------------------------------------------------- the thread


def _start() -> None:
    global _thread
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_run, name="training-record", daemon=True)
        _thread.start()


def _run() -> None:
    global _queued_bytes, _busy
    while True:
        with _wake:
            _busy = False
            _wake.notify_all()
            while not _queue and not _forgets_waiting.is_set():
                _wake.wait()
            batch = list(_queue)
            _queue.clear()
            _queued_bytes = 0
            _forgets_waiting.clear()
            _busy = True
        try:
            _write(batch)
            finish_forgets()
        except Exception as exc:  # noqa: BLE001
            logger.info(f"training record: {type(exc).__name__}")


_forgets_waiting = threading.Event()


def flush(timeout: float = 5.0) -> bool:
    """Wait until everything handed over is written (a test, an export, the process ending)."""
    until = time.monotonic() + timeout
    with _wake:
        while _queue or _busy or _forgets_waiting.is_set():
            left = until - time.monotonic()
            if left <= 0 or _thread is None or not _thread.is_alive():
                return not _queue and not _busy
            _wake.wait(left)
    return True


atexit.register(flush)


def bank_file(memory_path) -> Path:
    from api.services import source_edits

    return folder() / f"{source_edits.bank_key(Path(memory_path))}.db"


@contextlib.contextmanager
def _db(path: Path):
    if not path.is_file():
        private_store.touch(path)     # 0600 from the first byte; SQLite gives its journal the same mode
    db = private_store.connect(str(path), timeout=30)
    try:
        db.executescript(_SCHEMA)
        yield db
    finally:
        db.close()


def _seal(key: bytes, value, place: str) -> bytes:
    return trace_seal.seal(key, zlib.compress(json.dumps(value, ensure_ascii=False, default=str).encode("utf-8", "replace"), 6),
                           f"{DIRNAME}/{place}")


def _open(key: bytes, blob: bytes, place: str):
    return json.loads(zlib.decompress(trace_seal.open_sealed(key, blob, f"{DIRNAME}/{place}")))


_PICTURE = re.compile(r"^data:[\w/+.-]+;base64,")


def _without_pictures(value, name: str = ""):
    """A picture is kept as its size and hash: its bytes teach a text model nothing."""
    if isinstance(value, dict):
        return {k: _without_pictures(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_without_pictures(v) for v in value]
    if isinstance(value, str) and (_PICTURE.match(value) or (name == "data" and len(value) > 1000 and " " not in value[:1000])):
        return f"[picture, {len(value)} characters, {hashlib.sha256(value.encode()).hexdigest()[:16]}]"
    return value


def _write(batch: list[tuple[Path, dict, int]]) -> None:
    """Seal and store. The system text, the same on thousands of calls, is stored once; its id is the prompt's version."""
    global _missed
    if not batch:
        return
    from api.services import build_info, demo_guard

    with _lock:
        key = _key()
        if key is None or not on() or _disk_low():
            _missed += len(batch)
            return
        used, code = size(), build_info.own()
        now = time.time()
        _recent[:] = [(at, job) for at, job in _recent if now - at < STILL_OPEN_S]
        by_bank: dict[Path, list[dict]] = {}
        for memory_path, record, _w in batch:
            by_bank.setdefault(bank_file(memory_path), []).append(record)
        demos = {bank_file(m) for m in {m for m, _r, _w in batch} if demo_guard.is_demo(m)}
        for path, records in by_bank.items():
            if path in demos:
                continue
            with _db(path) as db:
                for record in records:
                    if used >= MAX_BYTES:
                        _missed += 1
                        continue
                    record = _without_pictures(record)
                    began = datetime.fromisoformat(record["at"]).timestamp() - (record.get("duration_ms") or 0) / 1000
                    if any(began <= at and job.takes(record) for at, job in _recent):
                        continue
                    record["cicada"] = {"version": code["version"], "commit": code["commit"]}
                    prompt = None
                    first = (record["input"] or [None])[0]
                    if isinstance(first, dict) and first.get("role") == "system" and first.get("content"):
                        text = json.dumps(first["content"], ensure_ascii=False)
                        prompt = hmac.new(key, text.encode("utf-8", "replace"), hashlib.sha256).hexdigest()[:24]
                        if db.execute("SELECT 1 FROM prompts WHERE id = ?", (prompt,)).fetchone() is None:
                            sealed = _seal(key, first["content"], f"prompt/{prompt}")
                            db.execute("INSERT INTO prompts VALUES (?, ?)", (prompt, sealed))
                            used += len(sealed)
                        record["input"] = record["input"][1:]
                    sealed = _seal(key, record, f"call/{record['id']}")
                    db.execute("INSERT INTO calls (id, at, prompt, body) VALUES (?, ?, ?, ?)",
                               (record["id"], record["at"], prompt, sealed))
                    used += len(sealed)
                db.commit()


# --------------------------------------------------------------------------- reading


def records(memory_path) -> Iterator[dict]:
    """Every record of a bank, oldest first, whole again (``prompt`` is its system text's version). Only the export and
    the tests read them. A record that does not open is skipped."""
    flush()
    finish_forgets()
    path, key = bank_file(memory_path), _key()
    if key is None or not path.is_file():
        return
    with _db(path) as db:
        prompts = {pid: _open(key, body, f"prompt/{pid}") for pid, body in db.execute("SELECT id, body FROM prompts")}
        for (n,) in db.execute("SELECT n FROM calls ORDER BY n").fetchall():
            row = db.execute("SELECT id, prompt, body FROM calls WHERE n = ?", (n,)).fetchone()
            if row is None:
                continue
            rid, prompt, body = row
            try:
                record = _open(key, body, f"call/{rid}")
            except (trace_seal.Tampered, ValueError, zlib.error):
                continue
            if prompt:
                record["input"] = [{"role": "system", "content": prompts.get(prompt)}, *(record["input"] or [])]
                record["prompt"] = prompt
            yield record


# --------------------------------------------------------------------------- a delete

_WORD = re.compile(r"\w+")
_ESCAPED = re.compile(r"\\u([0-9a-fA-F]{4})")


def _strings(value) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def _plain(text: str) -> str:
    """JSON inside a string (a reply, a prompt built from a page) reads as the words it holds."""
    if "\\" in text:
        text = _ESCAPED.sub(lambda m: chr(int(m.group(1), 16)), text)
        text = text.replace("\\n", "\n").replace("\\t", "\t").replace('\\"', '"')
    return text


def _words(text: str) -> list[str]:
    return _WORD.findall(_plain(text).casefold())


def _runs(words: list[str], n: int = RUN) -> set[tuple[str, ...]]:
    return set(zip(*(words[i:] for i in range(n))))


@dataclass
class Forget:
    """One delete, as the records are matched against it."""
    ids: list[str] = field(default_factory=list)       # conversations, pages, facts
    names: list[str] = field(default_factory=list)     # a removed page's names
    values: list[str] = field(default_factory=list)    # sensitive values taken out
    texts: list[str] = field(default_factory=list)     # words that left the bank

    def __bool__(self) -> bool:
        return bool(self.ids or self.names or self.values or self.texts)

    def _ready(self) -> dict:
        made = self.__dict__.get("_made")
        if made is None:
            named = sorted({w.strip() for w in (*self.ids, *self.names) if w and len(w.strip()) >= 3}, key=len, reverse=True)
            runs: dict[int, set[tuple[str, ...]]] = {}        # how many words -> the phrases of that length
            for text in self.texts:
                runs.setdefault(RUN, set()).update(_runs(_words(text)))
                for line in _plain(text).splitlines():      # a line too short for a run, with a number in it
                    words = _words(line)
                    if 3 <= len(words) < RUN and any(c.isdigit() for c in line):
                        runs.setdefault(len(words), set()).add(tuple(words))
            made = self.__dict__["_made"] = {
                "named": re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, named)) + r")(?![\w-])", re.IGNORECASE)
                if named else None, "runs": runs, "own": {}}
        return made

    def takes(self, value) -> bool:
        """``value`` (a record, a prompt) holds something this delete removed."""
        made = self._ready()
        text = "\n".join(_strings(value))
        plain = _plain(text)
        if made["named"] is not None and made["named"].search(plain):
            return True
        if any(v and (v in text or v in plain) for v in self.values):
            return True
        words = _words(text) if made["runs"] else []
        for n, phrases in made["runs"].items():
            hit = phrases.intersection(zip(*(words[i:] for i in range(n))))
            if hit and n not in made["own"]:
                made["own"][n] = _cicadas_own(phrases, n)
            if hit and hit - made["own"][n]:
                return True
        return False


def _cicadas_own(runs: set[tuple[str, ...]], n: int) -> set[tuple[str, ...]]:
    """The runs that stand in Cicada's own source: a prompt pasted into a conversation is no reason to lose every call
    made with it. With no source beside the code, none: then more goes, never less."""
    own: set[tuple[str, ...]] = set()
    for path in Path(__file__).resolve().parent.glob("*.py"):
        with contextlib.suppress(OSError):
            source = re.sub(r"""\b[rf]{1,2}(?=["'])""", "", path.read_text(encoding="utf-8"))
            own |= runs & _runs(_words(source), n)
    for name, module in list(sys.modules.items()):      # a prompt put together from parts, as it is sent
        if name.startswith("api.services."):
            for constant, value in list(vars(module).items()):
                if constant.isupper() and isinstance(value, str):
                    own |= runs & _runs(_words(value), n)
    return own


def forget(*, episodes=(), pages=(), facts=(), names=(), values=(), texts=()) -> bool:
    """A delete, from whoever made it. Stored sealed in every bank's file (a copy of a bank has its own) and done by the
    thread. ``False``: nothing is kept here, or nothing was asked. Raises nothing."""
    job = Forget(ids=sorted({str(i) for i in (*episodes, *pages, *facts) if i}), names=sorted({str(n) for n in names if n}),
                 values=sorted({str(v) for v in values if v}), texts=[str(t) for t in texts if t])
    if not job or not folder().is_dir():
        return False
    try:
        with _lock:
            _recent.append((time.time(), job))
            key = _key()
            for path in _files():
                if key is None:            # sealed bytes nobody can open cannot be shown to be clean
                    private_store.unlink(path, missing_ok=True)
                    continue
                with _db(path) as db:
                    jid = uuid.uuid4().hex
                    db.execute("INSERT INTO forgets VALUES (?, ?)", (jid, _seal(key, asdict(job), f"forget/{jid}")))
                    db.commit()
        with _wake:
            _forgets_waiting.set()
            _start()
            _wake.notify_all()
        return True
    except Exception as exc:  # noqa: BLE001 - told to nobody else: the whole record goes instead
        logger.warning(f"training record: a delete could not be queued ({type(exc).__name__}); the record was removed")
        with _lock, private_store.raw("removes the training record, never reading it"):
            for path in folder().glob("*.db"):
                path.unlink(missing_ok=True)
        return False


def finish_forgets() -> int:
    """Do every delete still waiting, in every bank's file. Returns how many records went. Called by the thread, before
    any read, and once when the backend starts."""
    gone = 0
    with _sweep:
        key = _key()
        for path in _files():
            if key is None:
                continue
            with _db(path) as db:
                jobs = []
                for jid, body in db.execute("SELECT id, body FROM forgets").fetchall():
                    try:
                        jobs.append((jid, Forget(**_open(key, body, f"forget/{jid}"))))
                    except (trace_seal.Tampered, ValueError, TypeError, zlib.error):
                        jobs.append((jid, None))
                if jobs:
                    gone += _forget_in(db, key, jobs)
    return gone


def finish_if_present() -> None:
    """The backend's start: whatever a restart interrupted. Makes nothing, never raises."""
    try:
        finish_forgets()
    except Exception as exc:  # noqa: BLE001
        logger.info(f"training record: a waiting delete was not finished ({type(exc).__name__})")


def _forget_in(db, key: bytes, jobs: list[tuple[str, Forget | None]]) -> int:
    def leaves(place: str, body: bytes) -> bool:
        try:
            value = _open(key, body, place)
        except (trace_seal.Tampered, ValueError, zlib.error):
            return True                    # what cannot be read cannot be shown to be clean
        return any(job is None or job.takes(value) for _, job in jobs)

    prompts = {pid for pid, body in db.execute("SELECT id, body FROM prompts").fetchall() if leaves(f"prompt/{pid}", body)}
    gone, last = [], 0        # what is added meanwhile is read too: rows only grow, and `_write` checks open calls itself
    while True:
        row = db.execute("SELECT n, id, prompt, body FROM calls WHERE n > ? ORDER BY n LIMIT 1", (last,)).fetchone()
        if row is None:
            break
        last, rid, prompt, body = row
        if prompt in prompts or leaves(f"call/{rid}", body):
            gone.append((last,))
    db.executemany("DELETE FROM calls WHERE n = ?", gone)
    db.execute("DELETE FROM prompts WHERE id NOT IN (SELECT prompt FROM calls WHERE prompt IS NOT NULL)")
    db.executemany("DELETE FROM forgets WHERE id = ?", [(jid,) for jid, _ in jobs])
    db.commit()
    if gone:
        db.execute("VACUUM")
    return len(gone)


def forget_bank(memory_path) -> None:
    """A bank put in the trash, or a copy thrown away because its home emptied Recently Deleted: its file goes."""
    flush()
    with _lock:
        path = bank_file(memory_path)
        if path.is_file():
            private_store.unlink(path, missing_ok=True)


def removed_lines(memory_path, shas: Iterable[str]) -> list[str]:
    """The lines these commits took out of the bank and did not put back changed: what a forget removed, in its words."""
    out: list[str] = []
    for sha in shas:
        diff = subprocess.run(["git", "show", "--format=", "--no-ext-diff", "--no-color", "-U0", sha], cwd=str(memory_path),
                              capture_output=True, timeout=120).stdout.decode("utf-8", "replace")
        kept: set[tuple[str, ...]] = set()
        gone: list[str] = []
        for line in diff.splitlines():
            if line.startswith("+") and not line.startswith("+++"):
                kept |= _runs(_words(line[1:]))
            elif line.startswith("-") and not line.startswith("---"):
                gone.append(line[1:])
        for line in gone:
            words = _words(line)
            left = _runs(words) - kept
            if left:
                out.extend(" ".join(run) for run in left)
            elif len(words) < RUN:
                out.append(line)
    return out

