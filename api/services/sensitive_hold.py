"""The one door to every engine: what is on record as confident never goes through it (G235, ruling 60).

Every model call Cicada starts, for any job and on any engine, passes :func:`hold_back` inside
``providers.resolve_llm_fn``; every text for a hosted embedding model passes :func:`hold_texts`. A new caller gets it by
resolving a model the only way there is (`test_sensitive_hold` fails on any other way). So this is **by value, not by
offset or by caller**: a line built from a conversation can be a reply note, a question's evidence, a web query or a page's
prose, and a mask at one caller would miss the next one.

What is held: every confident hit (``Hit.sure``) in every conversation of the bank, minus what the person left
(`Keep it`), wherever the same value stands in a prompt. A value that could be an ordinary word or short number
(`sensitive_text.distinctive`) goes only on a line that speaks of a secret. A value cut in two by a line's length limit
is covered too. And the prompt is read once by itself, the way a coding session is read (a statement of one's own, or of
a named system), for words no conversation holds yet: a saved reason, a page's prose.

An unsure hit is still read and reported (ruling 60). **A token more than a few other conversations hold is a word of this
bank, not a password** (`sensitive_text.RARE_CONVERSATIONS`): one conversation calling ``gpt-4o`` a password never masks it
in every prompt. It is treated as a common word is: only on a line that speaks of a secret.

**Nothing stores a value.** This keeps per-file offsets, keyed on the file's stamp, and which conversations hold each value
by its digest, in memory, and re-reads the few files with a hit on each call. Reads files only. Failing to read the bank
costs the bank-wide half and logs its class, and a prompt is still read by itself: that one is open on purpose, since no
model call could run on a bank with one bad file otherwise. **A text that cannot be read is closed:** when masking raises,
a text with a value or a hit in it (or one that cannot be checked at all) goes as a mark alone. Never raises.

**Agents the person talks to read more.** recall, ``cicada_sources`` and Ask's cited sources hand the record as stored to
the person's own agent on the person's own ask, until they remove it. **Except what Sleep has not checked yet**
(2026-12-22): nobody has told the person about a value in there, so every door to an agent (:data:`AGENT_DOORS`) passes
its finished answer through :func:`for_agent`, which holds back the confident values of those conversations alone, by
value like the rest of this module. Ask's own model is an engine Cicada runs, so it goes through :func:`hold_back`."""
from __future__ import annotations

import hashlib
import re
import sys
import threading
from dataclasses import dataclass, is_dataclass, replace
from pathlib import Path

from loguru import logger

from api.services import private_store
from api.services import authorship, bank_index, evidence, sensitive_text
from api.services.fresh_flight import FreshFlight
from api.services.sensitive_text import HELD_MARK


@dataclass(frozen=True)
class _Entry:
    stamp: tuple[int, int]
    #: (kind, start, end) of each confident hit still waiting, and (start, end) of each the person left.
    held: tuple[tuple[str, int, int], ...] = ()
    left: tuple[tuple[int, int], ...] = ()


_lock = threading.Lock()
_banks: dict[str, dict[str, _Entry]] = {}
#: bank -> a value's digest -> the conversations holding it as an exact token. Kept up to date file by file.
_holding: dict[str, dict[bytes, set[str]]] = {}
_holding_lock = threading.Lock()
#: bank -> {file name: its entry}, for :func:`for_agent`: only the conversations Sleep has not checked.
_unchecked: dict[str, dict[str, _Entry]] = {}
#: Every door that hands an agent text, as ``file:function``. A new one goes through :func:`for_agent` and is named here
#: (`test_agent_hold` fails otherwise). The person's own app, phone and terminal are not doors.
AGENT_DOORS = ("mcp/server.py:_handle_local_tool", "mcp/server.py:_handshake_text", "api/services/tool_door.py:run",
               "api/remote/runtime.py:_run", "api/routers/capture.py:hook_context_answer",
               "api/routers/state.py:get_handshake", "api/cli.py:main")
#: What an engine reads in place of a text this could not read.
WITHHELD = "[held back: this text could not be checked]"


def forget() -> None:
    with _lock:
        _banks.clear()
        _unchecked.clear()
    with _holding_lock:
        _holding.clear()


def _entries_of(bank: str) -> dict[str, tuple]:
    """For `header_snapshot`: each conversation's stamp and the offsets and kinds of its hits, never a value."""
    listed = bank_index.listing(Path(bank), "episodes")   # only a conversation the bank still holds
    with _lock:
        return {name: (e.stamp, e.held, e.left) for name, e in (_banks.get(bank) or {}).items() if name in listed}


def _seed_entries(bank: str, data: dict) -> None:
    """Back after a restart. Safe as it stands: `on_record` reads a conversation again when its stamp moved."""
    with _lock:
        entries = _banks.setdefault(bank, {})
        for name, row in data.items():
            if isinstance(name, str) and isinstance(row, tuple) and len(row) == 3:
                stamp, held, left = row
                entries.setdefault(name, _Entry(tuple(stamp), tuple(held), tuple(left)))


def _read(f) -> _Entry:
    from api.services import sensitive_flags

    stamp = (f.mtime_ns, f.size)
    fm = f.frontmatter or {}
    if authorship.of(fm) == evidence.SAVE_KIND:
        return _Entry(stamp)
    hits = sensitive_flags.hits_of(fm, f.body() or "")
    if not hits:
        return _Entry(stamp)
    live = sensitive_flags.not_left(fm, hits)
    held = tuple((h.kind, h.start, h.end) for h in live if h.sure)
    left = tuple((h.start, h.end) for h in hits if h not in live)
    return _Entry(stamp, held, left)


def on_record(memory_path) -> tuple[dict[str, str], frozenset[str]]:
    """``(value -> its mark, values the person left)`` as the bank's files say now. In memory, for this one call."""
    key = str(memory_path)
    files = {f.path.name: f for f in bank_index.files(Path(memory_path), "episodes")}
    changed: set[str] = set()
    with _lock:
        entries = _banks.setdefault(key, {})
        for name in set(entries) - set(files):
            del entries[name]
            changed.add(name)
        for name, f in files.items():
            entry = entries.get(name)
            if entry is None or entry.stamp != (f.mtime_ns, f.size):
                changed.add(name)
                try:
                    entries[name] = _read(f)
                except Exception as exc:  # noqa: BLE001 - one unreadable conversation is no value
                    logger.debug(f"sensitive hold skipped one: {type(exc).__name__}")
                    entries[name] = _Entry((f.mtime_ns, f.size))
        flagged = [(name, e) for name, e in entries.items() if e.held or e.left]
    marks: dict[str, str] = {}
    left: set[str] = set()
    for name, entry in flagged:
        try:
            body = files[name].body() or ""
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"sensitive hold skipped one: {type(exc).__name__}")
            continue
        for kind, start, end in entry.held:
            marks[body[start:end]] = HELD_MARK.format(kind=kind)
        left.update(body[start:end] for start, end in entry.left)
    try:
        common = _common(key, files, changed, [v for v in marks if sensitive_text.distinctive(v)])
    except Exception as exc:  # noqa: BLE001 - not knowing a value is common masks it: the safe way to be wrong
        logger.warning(f"Sensitive hold could not count a value: {type(exc).__name__}")
        common = set()
    return ({(sensitive_text.Guarded(v) if v in common else v): m for v, m in marks.items()},
            frozenset(left - set(marks)))


def _common(key: str, files: dict, changed: set[str], values: list[str]) -> set[str]:
    """Which of ``values`` more than a few OTHER conversations hold. A new value reads the bank once; after that, only the
    files that changed are read again."""
    wanted = {hashlib.sha256(v.encode("utf-8")).digest(): v for v in values}
    with _holding_lock:
        holding = _holding.setdefault(key, {})
        for digest in set(holding) - set(wanted):
            del holding[digest]
        new = {d: v for d, v in wanted.items() if d not in holding}
        for digest in new:
            holding[digest] = set()
        if new or changed:
            for names in holding.values():
                names.intersection_update(files)
            for name, f in files.items():
                check = wanted if name in changed else new
                if not check:
                    continue
                try:
                    body = f.body() or ""
                except Exception as exc:  # noqa: BLE001 - one unreadable conversation holds nothing
                    logger.debug(f"sensitive hold skipped one: {type(exc).__name__}")
                    continue
                for digest, value in check.items():
                    if value in body and sensitive_text.holds(body, value):
                        holding[digest].add(name)
                    else:
                        holding[digest].discard(name)
        return {v for d, v in wanted.items() if len(holding[d]) - 1 > sensitive_text.RARE_CONVERSATIONS}


def _cut_in_two(text: str, marks: dict[str, str]) -> str:
    """A value a length limit cut: at least half of it right before an ellipsis, or at a line's end; or its second half
    right after an ellipsis (an excerpt that starts inside it)."""
    for value, mark in marks.items():
        if not sensitive_text.distinctive(value) or not 6 <= len(value) <= 128:
            continue
        heads = [re.escape(value[:n]) for n in range(len(value) - 1, max(3, len(value) // 2 - 1), -1)]
        rx = re.compile(rf"(?<![\w])(?:{'|'.join(heads)})(?=…|\.\.\.|[\"'”’»)\]]*\s*$)", re.M)
        text = rx.sub(lambda _m: mark, text)
        if "…" in text or "..." in text:
            tails = [re.escape(value[-n:]) for n in range(len(value) - 1, max(3, len(value) // 2 - 1), -1)]
            text = re.sub(rf"(?<=…)\s*(?:{'|'.join(tails)})(?!\w)|(?<=\.\.\.)\s*(?:{'|'.join(tails)})(?!\w)",
                          lambda _m: mark, text)
    return text


def _view(text: str, marks: dict[str, str], left: frozenset[str], *, by_itself: bool) -> str:
    if not text:
        return text
    text, _n = sensitive_text.take_out(text, marks)
    if marks:
        text = _cut_in_two(text, marks)
    if by_itself:
        hits = [h for h in sensitive_text.find(text, harness=True) if h.sure and text[h.start:h.end] not in left]
        text = sensitive_text.replace_hits(text, hits, HELD_MARK)
    return text


def _known(memory_path) -> tuple[dict[str, str], frozenset[str]]:
    try:
        if isinstance(memory_path, (str, Path)) and private_store.exists(private_store.folder(Path(memory_path))):
            return on_record(memory_path)
    except Exception as exc:  # noqa: BLE001 - never the reason a read fails; a prompt is still read by itself below
        logger.warning(f"Sensitive hold could not read the bank: {type(exc).__name__}")
    return {}, frozenset()


def warm(memory_path) -> None:
    """The first look at a bank reads every conversation once (about 7 ms for 25 KB of talk about logins, worst case);
    after that one ``os.scandir`` says what changed. Called off the loop at launch. Never raises."""
    _known(memory_path)


def _read_or_close(text: str, marks: dict[str, str], left: frozenset[str], *, by_itself: bool) -> str:
    """:func:`_view`, closed: when masking raises, a text that holds anything goes as a mark alone."""
    try:
        return _view(text, marks, left, by_itself=by_itself)
    except Exception as exc:  # noqa: BLE001 - the one place failing open would send the value
        logger.warning(f"Sensitive hold could not read a text: {type(exc).__name__}")
    try:
        clean = not any(v in text for v in marks) and not sensitive_text.find(text, harness=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Sensitive hold could not check a text: {type(exc).__name__}")
        clean = False
    return text if clean else WITHHELD


def hold_back(messages, memory_path):
    """``messages`` as an engine may read them. The same list when nothing changed; the caller's list is never touched,
    so a retry starts from what it built. System text is the caller's own: only a value on record is looked for there."""
    if not isinstance(messages, list):
        return messages
    marks, left = _known(memory_path)
    out = []
    changed = False
    for message in messages:
        content = message.get("content") if isinstance(message, dict) else None
        by_itself = isinstance(message, dict) and message.get("role") != "system"
        new = content
        if isinstance(content, str):
            new = _read_or_close(content, marks, left, by_itself=by_itself)
        elif isinstance(content, list):
            new = [{**part, "text": _read_or_close(part["text"], marks, left, by_itself=by_itself)}
                   if isinstance(part, dict) and isinstance(part.get("text"), str) else part for part in content]
        if new != content:
            changed = True
            message = {**message, "content": new}
        out.append(message)
    return out if changed else messages


def hold_texts(texts, memory_path):
    """Passages on their way to a hosted embedding model. Values on record only: a passage is not read by itself, so what
    an index finds does not change with how a line happens to read. A text this cannot read goes as a mark alone."""
    marks, left = _known(memory_path)
    return [_read_or_close(t, marks, left, by_itself=False) for t in texts] if marks else texts


# ---- what an agent reads --------------------------------------------------------------------------------------------


def unchecked(fm: dict | None) -> bool:
    """Has Sleep not looked at this conversation as it is now? One an agent or a parser retired was never checked."""
    fm = fm or {}
    return fm.get("processed") is not True or fm.get("processed_by") not in (None, "", "sleep")


def _unchecked_rows(bank: str, files) -> list[tuple]:
    """``[(file, entry)]`` of the unchecked conversations that hold a confident value. Reads only what moved since."""
    with _lock:
        known, whole = dict(_unchecked.get(bank) or {}), dict(_banks.get(bank) or {})
    now: dict[str, _Entry] = {}
    rows = []
    for f in files:
        if not unchecked(f.frontmatter):
            continue
        name, stamp = f.path.name, (f.mtime_ns, f.size)
        entry = next((e for e in (known.get(name), whole.get(name)) if e is not None and e.stamp == stamp), None)
        if entry is None:
            try:
                entry = _read(f)
            except Exception as exc:  # noqa: BLE001 - one unreadable conversation is no value
                logger.debug(f"sensitive hold skipped one: {type(exc).__name__}")
                entry = _Entry(stamp)
        now[name] = entry
        if entry.held:
            rows.append((f, entry))
    with _lock:
        _unchecked[bank] = now
    return rows


#: One look at the unchecked conversations at a time, shared by every answer that was finished before it started
#: (`fresh_flight`: as exact as looking alone). Eight notes finished together listed 16,000 files eight times over.
_LOOKS: FreshFlight = FreshFlight()


def _unchecked_marks(memory_path: Path) -> dict[str, str]:
    """``value -> its mark`` for the unchecked conversations, read from their files after this call was made."""
    return dict(_LOOKS.run(str(memory_path), lambda: _look(memory_path))[0])


def _look(memory_path: Path) -> dict[str, str]:
    bank = str(memory_path)
    rows = bank_index.derived(memory_path, "episodes", "sensitive_hold.unchecked", lambda fs: _unchecked_rows(bank, fs))
    marks: dict[str, str] = {}
    for f, entry in rows:
        body = f.body() or ""
        for kind, start, end in entry.held:
            if value := body[start:end]:
                marks[value] = HELD_MARK.format(kind=kind)
    return marks


def _is_common(memory_path: Path, value: str) -> bool:
    """:func:`_common` for one value that stands in an answer, asked of the word index instead of every file, so an
    answer never waits for the bank to be read. Not known: not common, and it is held."""
    from api.services import search_index, text_fold

    tokens = text_fold.query_tokens(value)
    if not tokens:
        return False
    try:
        with search_index.Reader(memory_path) as reader:
            match = search_index.match_expression(tokens)
            if reader.count_episodes(match) <= sensitive_text.RARE_CONVERSATIONS + 1:
                return False
            ids = list(dict.fromkeys(d for d, _r in reader.ranked("pas", match, 200)))[:40]
            refs = [d.ref for d in reader.docs(ids).values()]
        holding = 0
        for ref in refs:
            f = bank_index.file(memory_path, "episodes", f"{ref}.md")
            holding += bool(f is not None and sensitive_text.holds(f.body() or "", value))
            if holding > sensitive_text.RARE_CONVERSATIONS + 1:
                return True
    except Exception as exc:  # noqa: BLE001 - not knowing a value is common masks it: the safe way to be wrong
        logger.debug(f"sensitive hold could not count a value: {type(exc).__name__}")
    return False


def _agent_text(text: str, marks: dict[str, str] | None) -> str:
    if marks is None:       # the bank could not be read: the text is read by itself instead, never handed over unread
        return _read_or_close(text, {}, frozenset(), by_itself=True)
    return _read_or_close(text, marks, frozenset(), by_itself=False) if marks else text


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


def _deep(value, marks):
    if isinstance(value, str):
        return _agent_text(value, marks)
    if isinstance(value, dict):
        return {k: _deep(v, marks) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(_deep(v, marks) for v in value)
    return value


def for_agent(answer, memory_path):
    """``answer`` as an agent the person talks to may read it: what is confident in a conversation Sleep has not checked
    is a typed mark, wherever its value stands. A plain string, a tool body's ``Reply`` (its text, segments and data) or
    any dataclass with those fields (``tool_door.Answer``, the command line's ``Result``); the same object when nothing
    changed. Once Sleep has read the conversation and the person has been told, the record reads as stored (ruling 60).
    Never raises."""
    if answer is None:
        return answer
    memory_path = Path(memory_path)
    rich = is_dataclass(answer)
    text = (answer.text or "") if rich else str(answer)
    data, segments = getattr(answer, "data", None), getattr(answer, "segments", None)
    try:
        marks = _unchecked_marks(memory_path)
        if marks:
            said = [text, *_strings(data)]
            marks = {(sensitive_text.Guarded(v) if sensitive_text.distinctive(v)
                      and any(sensitive_text.holds(t, v) for t in said) and _is_common(memory_path, v) else v): m
                     for v, m in marks.items()}
        if not marks:
            return answer
    except Exception as exc:  # noqa: BLE001 - closed: see `_agent_text`
        logger.warning(f"Sensitive hold could not read the bank: {type(exc).__name__}")
        marks = None
    new_text, new_data = _agent_text(text, marks), _deep(data, marks)
    if new_text == text and new_data == data:
        return answer
    if segments:            # a split is kept only while it still rebuilds the text
        segments = [(kind, _agent_text(part, marks)) for kind, part in segments]
        if "".join(part for _k, part in segments) != new_text:
            segments = None
    if rich:
        changed = {"text": new_text, "data": new_data}
        return replace(answer, **changed, **({"segments": segments} if hasattr(answer, "segments") else {}))
    if type(answer) is str:
        return new_text
    return type(answer)(new_text, code=getattr(answer, "code", None), data=new_data, segments=segments)


def warm_for_agent(memory_path) -> None:
    """The first look at the unchecked conversations, off any answer's budget. Never raises."""
    try:
        _unchecked_marks(Path(memory_path))
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"sensitive hold not warmed: {type(exc).__name__}")


def _keep_across_restarts() -> None:
    """Speed 2026-12-04: a restart read every conversation again before the first engine call. Kept in
    `header_snapshot`, only while this module and the finders it uses are the code that made it."""
    from api.services import header_snapshot, sensitive_flags, sensitive_text, typed_login

    header_snapshot.keep("sensitive_hold.entries", _entries_of, _seed_entries,
                         header_snapshot.code_mark(sys.modules[__name__], sensitive_flags, sensitive_text, typed_login,
                                                   authorship))


_keep_across_restarts()
