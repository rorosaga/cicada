"""A deleted thing's tombstone, and the mask it puts on every conversation that names it (ruling 98 (4), (A)–(D)).

The owner, 2026-12-04: "a problem i think might happen when i ask an agent to delete something, that conversation will
be saved and stored in memory, doing a loop, so would be cool to catch this and at least ignore that part of the
conversation". So a delete leaves a **tombstone** outside every bank — keyed hashes of the deleted things' distinctive
names and of their ids, never a name in the clear — and every conversation that names one has that turn **masked**
before it is stored:

* **What is hashed.** A name is folded (case, accents and punctuation gone, words joined by one space) and hashed with
  BLAKE2b under a key kept beside the tombstones (``key``, 0600, outside every bank, never synced, never logged). Only a
  distinctive name is tombstoned (ruling 98 (C)): at least four characters and held by at most
  :data:`RARE_IN` other conversations of the bank — forgetting a page named after a common word must not mask every
  turn that uses the word. Ids (a conversation's, a removed page's) are always tombstoned.
* **What is masked** (ruling 98 (B)): the whole turn — the person's or an agent's — that names a tombstoned thing,
  replaced by :data:`MARK` under its speaker marker; where a capture has no turns, the paragraph. The rest of the
  conversation is kept. Masking only the word would leave "please delete the [removed] stuff", still something Sleep
  could learn.
* **Where.** At capture, on every path that builds a body: the Stop hook's transcript writer
  (``transcript_capture``), the per-turn door (``turn_capture``), every source-keyed writer (``episode_staging.stage``)
  and an agent's saved note (``mcp_tools.save_episode``). A recapture builds the body again from its source, so it is
  masked again by the same step. Before Sleep reads a batch, :func:`sweep` catches any other writer. When a delete is
  filed, :func:`sweep` masks the conversations still waiting to be read, so the request to delete — and an agent's
  session about it — never keeps the forgotten thing alive (``episode_forget``'s support test never sees it).
* **How long** (ruling 98 (A)): the tombstone outlives Recently Deleted's emptying, because a session can run for
  weeks and is recaptured whole on every turn. Someone holding the key and a guess can confirm a name: the tombstone
  stops reading, not a determined guesser. Restore and an agent request's Dismiss remove an entry's tombstone
  (:func:`remove`); a turn already masked stays masked.

Pure where it can be; no engine, no network. Never raises into a capture: a tombstone that cannot be read masks
nothing and logs its class.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import threading
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path

from loguru import logger

from api.services import private_store

#: What a masked turn says in place of its words.
MARK = "[a turn about something the person deleted]"
#: A name held by more than this many other conversations is too common to tombstone (ruling 98 (C); G235's bound).
RARE_IN = 3
#: Names shorter than this are never tombstoned.
MIN_CHARS = 4
#: A name of more words than this is tombstoned by its first words only.
MAX_WORDS = 6
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
#: A line that opens a turn: ``user:``, ``assistant:``, ``speaker:<label>:``, ``You:`` …
_TURN = re.compile(r"^(?:[A-Za-z][\w .'-]{0,40}|speaker:[^:\n]{1,60}):[ \t]")
_LOCK = threading.Lock()
_CACHE: dict[str, tuple[tuple[int, int], "Index"]] = {}


def root() -> Path:
    from api.services.auth import cicada_home

    return cicada_home() / "tombstones"


def _key() -> bytes:
    path = root() / "key"
    try:
        data = path.read_bytes()
        if len(data) == 32:
            return data
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    data = secrets.token_bytes(32)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    return data


def _file(memory_path: Path) -> Path:
    from api.services import sleep_local

    return root() / f"{sleep_local.bank_key(Path(memory_path))}.json"


def fold(text: str) -> tuple[str, ...]:
    """The words of ``text``, case and accents folded, punctuation dropped."""
    plain = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii")
    return tuple(_WORD.findall(plain.casefold()))


def _digest(key: bytes, words: tuple[str, ...]) -> str:
    return hashlib.blake2b(" ".join(words).encode("utf-8"), key=key, digest_size=12).hexdigest()


@dataclass(frozen=True)
class Index:
    hashes: frozenset[str]
    width: int
    key: bytes
    #: Key sets carried in from a second home's bring-in (G132, ruling 109): ``(key, hashes, width)`` each. Their
    #: hashes cannot be re-keyed (the words are gone), so the mask checks them under their own key.
    more: tuple = ()

    def names(self, text: str) -> bool:
        """Does ``text`` hold a tombstoned name or id, as whole words?"""
        if not text or not (self.hashes or self.more):
            return False
        words = fold(text)
        for key, hashes, width in ((self.key, self.hashes, self.width), *self.more):
            if not hashes:
                continue
            for i in range(len(words)):
                for n in range(1, min(width, len(words) - i) + 1):
                    if _digest(key, words[i:i + n]) in hashes:
                        return True
        return False


def _load(memory_path: Path) -> dict:
    try:
        data = json.loads(_file(memory_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"v": 1, "items": []}
    return data if isinstance(data, dict) and isinstance(data.get("items"), list) else {"v": 1, "items": []}


def _save(memory_path: Path, data: dict) -> None:
    path = _file(memory_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)
    with _LOCK:
        _CACHE.pop(str(path), None)


def _carried_file(memory_path: Path) -> Path:
    path = _file(memory_path)
    return path.with_name(f"{path.stem}.carried.json")


def _stamp(path: Path) -> tuple[int, int]:
    try:
        st = path.stat()
    except OSError:
        return (0, -1)
    return (st.st_mtime_ns, st.st_size)


def _load_carried(memory_path: Path) -> list[dict]:
    try:
        data = json.loads(_carried_file(memory_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    sets = data.get("sets") if isinstance(data, dict) else None
    return [x for x in sets or [] if isinstance(x, dict) and x.get("from") and x.get("key")]


def _more(memory_path: Path) -> tuple:
    out = []
    for kset in _load_carried(memory_path):
        items = [i for i in kset.get("items") or [] if isinstance(i, dict) and i.get("h")]
        try:
            key = base64.b64decode(str(kset["key"]))
        except (ValueError, TypeError):
            continue
        if items and len(key) == 32:
            out.append((key, frozenset(str(i["h"]) for i in items), max(int(i.get("n") or 1) for i in items)))
    return tuple(out)


def export_set(memory_path: Path) -> dict | None:
    """This bank's tombstone as a key set another home can carry (a bring-in's source side, G132): its key and its
    hashes, no word. The sets it carried itself travel too (a third home's deletes stay deleted). ``None``: none."""
    items = [i for i in _load(memory_path)["items"] if isinstance(i, dict) and i.get("h")]
    carried = _load_carried(memory_path)
    if not items and not carried:
        return None
    return {"key": base64.b64encode(_key()).decode("ascii"), "items": [{"h": i["h"], "n": int(i.get("n") or 1)}
                                                                       for i in items], "carried": carried}


def carry_in(memory_path: Path, from_id: str, exported: dict | None) -> int:
    """Keep a second home's tombstone (and the sets it carried) as further key sets of this bank's mask, under
    ``from_id`` (ruling 98 (4) after a bring-in: a thing deleted there stays masked here). Idempotent by ``from_id``.
    Returns how many hashes it holds."""
    if not exported:
        return 0
    sets = [x for x in _load_carried(memory_path)
            if not (x["from"] == from_id or str(x["from"]).startswith(f"{from_id}/"))]
    n = 0
    if exported.get("items"):
        sets.append({"from": from_id, "key": exported["key"], "items": exported["items"]})
        n += len(exported["items"])
    for kset in exported.get("carried") or []:
        sets.append({**kset, "from": f"{from_id}/{kset.get('from')}"})
        n += len(kset.get("items") or [])
    _save_carried(memory_path, sets)
    return n


def take_back(memory_path: Path, from_id: str) -> int:
    """A bring-in's undo: the key sets it carried in are dropped. Returns how many sets went."""
    sets = _load_carried(memory_path)
    kept = [x for x in sets if not (x["from"] == from_id or str(x["from"]).startswith(f"{from_id}/"))]
    if len(kept) != len(sets):
        _save_carried(memory_path, kept)
    return len(sets) - len(kept)


def _save_carried(memory_path: Path, sets: list[dict]) -> None:
    path = _carried_file(memory_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    if not sets:
        path.unlink(missing_ok=True)
    else:
        tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"v": 1, "sets": sets}, fh)
        os.replace(tmp, path)
    with _LOCK:
        _CACHE.pop(str(_file(memory_path)), None)


def index(memory_path: Path) -> Index | None:
    """The bank's tombstone (with any key sets a bring-in carried in), read once per change of its files; ``None``
    when it has none."""
    path = _file(memory_path)
    stamp = (_stamp(path), _stamp(_carried_file(memory_path)))
    if stamp == ((0, -1), (0, -1)):
        return None
    with _LOCK:
        hit = _CACHE.get(str(path))
    if hit is not None and hit[0] == stamp:
        return hit[1]
    data = _load(memory_path)
    items = [i for i in data["items"] if isinstance(i, dict) and i.get("h")]
    more = _more(memory_path)
    if not items and not more:
        return None
    try:
        found = Index(frozenset(str(i["h"]) for i in items), max([int(i.get("n") or 1) for i in items] or [1]),
                      _key(), more)
    except OSError as exc:
        logger.warning(f"Tombstone unreadable: {type(exc).__name__}")
        return None
    with _LOCK:
        _CACHE[str(path)] = (stamp, found)
    return found


def settled_index(memory_path: Path, waiting) -> Index | None:
    """The tombstone of every deletion the person confirmed: an agent's request still ``waiting`` for their OK never
    rewrites history (its Dismiss must leave everything as it was)."""
    skip = set(waiting or ())
    items = [i for i in _load(memory_path)["items"] if isinstance(i, dict) and i.get("h") and i.get("entry") not in skip]
    # A second home's deletions were confirmed there, and its history is kept here (`refs/cicada/merged/*`): a hard
    # delete's rewrite of every ref masks by its key sets too.
    more = _more(memory_path)
    if not items and not more:
        return None
    return Index(frozenset(str(i["h"]) for i in items), max([int(i.get("n") or 1) for i in items] or [1]), _key(), more)


def distinctive(memory_path: Path, name: str, *, exclude: set[str] = frozenset()) -> bool:
    """Ruling 98 (C): long enough, and rare in the bank (the lexical index, words only; no model)."""
    words = fold(name)
    if not words or len(" ".join(words)) < MIN_CHARS:
        return False
    from api.services import revision_cascade

    try:
        others = revision_cascade.naming_conversations(Path(memory_path), [name], set(exclude), waiting_only=False)
    except Exception:  # noqa: BLE001 - when the index cannot say, the name is treated as common
        return False
    if others is None:
        return False
    # Only what Sleep has read counts: a conversation still waiting that names it is what the tombstone masks.
    read = [e for e in others if revision_cascade._processed(Path(memory_path), e)]  # noqa: SLF001
    return len(read) <= RARE_IN


def add(memory_path: Path, entry: str, *, names=(), ids=()) -> int:
    """Tombstone these names (already judged distinctive) and ids under ``entry``; returns how many were new."""
    key = _key()
    data = _load(memory_path)
    have = {(i.get("h"), i.get("entry")) for i in data["items"] if isinstance(i, dict)}
    from api.services import episode_ids

    at = episode_ids.utc_now_iso()
    added = 0
    for value in (*names, *ids):
        words = fold(value)[:MAX_WORDS]
        if not words:
            continue
        h = _digest(key, words)
        if (h, entry) in have:
            continue
        have.add((h, entry))
        data["items"].append({"h": h, "n": len(words), "entry": entry, "at": at})
        added += 1
    if added:
        _save(memory_path, data)
    return added


def remove(memory_path: Path, entry: str) -> int:
    """Withdraw one entry's tombstone (a Restore, a dismissed request). A hash another entry also holds stays."""
    data = _load(memory_path)
    kept = [i for i in data["items"] if not (isinstance(i, dict) and i.get("entry") == entry)]
    gone = len(data["items"]) - len(kept)
    if gone:
        data["items"] = kept
        _save(memory_path, data)
    return gone


# --------------------------------------------------------------------------- masking


def _segments(text: str) -> list[tuple[int, int, int]]:
    """``(start, text start, end)`` of each turn of ``text`` (a line opening ``speaker: ``, to the next such line), or of
    each paragraph when no line opens a turn. ``text start`` is past the speaker marker."""
    lines = text.splitlines(keepends=True)
    starts, pos = [], 0
    for line in lines:
        m = _TURN.match(line)
        if m:
            starts.append((pos, pos + m.end()))
        pos += len(line)
    if starts:
        out = []
        if starts[0][0] > 0:
            out.append((0, 0, starts[0][0]))
        for i, (s, t) in enumerate(starts):
            e = starts[i + 1][0] if i + 1 < len(starts) else len(text)
            out.append((s, t, e))
        return out
    out = []
    for m in re.finditer(r"(?:[^\n]|\n(?!\s*\n))+", text):
        out.append((m.start(), m.start(), m.end()))
    return out


def mask_text(text: str, idx: Index | None) -> tuple[str, list[tuple[int, int, int]]]:
    """``text`` with every turn (or paragraph) naming a tombstoned thing replaced by :data:`MARK`; and the replaced
    ``(start, end, new length)`` spans, for moving the offsets a sidecar holds."""
    if idx is None or not text:
        return text, []
    spans = []
    for _s, t, e in _segments(text):
        body = text[t:e]
        if idx.names(body):
            trail = body[len(body.rstrip()):]
            spans.append((t, e, len(MARK) + len(trail), trail))
    if not spans:
        return text, []
    out, last = [], 0
    for s, e, _n, trail in spans:
        out.append(text[last:s])
        out.append(MARK + trail)
        last = e
    out.append(text[last:])
    return "".join(out), [(s, e, n) for s, e, n, _t in spans]


def mask_turns(turns, memory_path: Path) -> int:
    """In place: each turn object (``.text``) that names a tombstoned thing says :data:`MARK` instead."""
    try:
        idx = index(memory_path)
    except Exception as exc:  # noqa: BLE001 - a capture never fails for this
        logger.warning(f"Tombstone mask skipped: {type(exc).__name__}")
        return 0
    if idx is None:
        return 0
    n = 0
    for turn in turns:
        if idx.names(getattr(turn, "text", "") or ""):
            turn.text = MARK
            n += 1
    return n


def mask_draft(draft, memory_path: Path):
    """A source-keyed writer's draft with its naming turns, paragraphs and title masked, before it is rendered and
    hashed — so a source sending the same words again hashes as unchanged and never brings them back."""
    try:
        idx = index(memory_path)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Tombstone mask skipped: {type(exc).__name__}")
        return draft
    if idx is None:
        return draft
    # The draft's own fields (``EpisodeDraft``), by keyword: never the episode's turn sidecar.
    if any(idx.names(t.text or "") for t in draft.turns or ()):
        draft = replace(draft, turns=[replace(t, text=MARK) if idx.names(t.text or "") else t for t in draft.turns])
    if getattr(draft, "body", None):
        body, spans = mask_text(draft.body, idx)
        if spans:
            draft = replace(draft, body=body)
    if draft.title and idx.names(draft.title):
        draft = replace(draft, title=MARK)
    return draft


def _shift(spans: list[tuple[int, int, int]]):
    def at(offset: int) -> int:
        delta = 0
        for s, e, n in spans:
            if offset <= s:
                break
            if offset < e:
                return s + delta
            delta += n - (e - s)
        return offset + delta
    return at


def mask_document(text: str, idx: Index | None) -> str | None:
    """A whole episode file (an older version, from git) with every turn naming a tombstoned thing masked, as
    :func:`sweep` masks the file on disk: the body, the title, the turn offsets, the content hash. ``None`` when
    nothing in it names one."""
    from api.services import episode_staging, markdown_parser, sensitive_flags

    if idx is None:
        return None
    split = markdown_parser.split_frontmatter(text)
    if split is None:
        body, spans = mask_text(text, idx)
        return body if spans else None
    try:
        fm = markdown_parser.load_yaml(split[0].strip()) or {}
    except Exception:  # noqa: BLE001 - an unreadable header: the body alone, the header as it was
        fm = None
    body = split[1].strip()
    new_body, spans = mask_text(body, idx)
    if not isinstance(fm, dict):
        return f"---{split[0]}---\n\n{new_body}\n" if spans else None
    title_hit = bool(fm.get("title")) and idx.names(str(fm.get("title")))
    if not spans and not title_hit:
        return None
    if spans:
        shift = _shift(spans)
        fm = {k: sensitive_flags._shift_offsets(v, shift) for k, v in fm.items()}  # noqa: SLF001
        fm["content_hash"] = episode_staging.content_hash(new_body)
    if title_hit:
        fm["title"] = MARK
    return markdown_parser._render(fm, new_body).decode("utf-8")  # noqa: SLF001 - the one page encoder


def mask_loaded(memory_path: Path, episodes: list[dict]) -> int:
    """Just before a batch reads: each loaded episode (``filepath``, ``content``) that names a tombstoned thing is
    masked on disk and in the batch's own copy. Returns how many. Never raises."""
    if not episodes or index(memory_path) is None:
        return 0
    stems = [Path(str(ep.get("filepath") or "")).stem for ep in episodes if ep.get("filepath")]
    written = {Path(r).stem for r in sweep(memory_path, episodes=stems)}
    if not written:
        return 0
    from api.services import episode_ids, evidence, markdown_parser

    for ep in episodes:
        path = Path(str(ep.get("filepath") or ""))
        if path.stem in written:
            parsed = markdown_parser.parse(path)
            ep["content"] = parsed.body
            ep["revision"] = episode_ids.body_revision(parsed.body)
            ep["gaps"] = evidence.gap_ranges(parsed.frontmatter, parsed.body)
            if "title" in ep:
                ep["title"] = parsed.frontmatter.get("title")
    return len(written)


def sweep(memory_path: Path, *, exclude=(), episodes: list[str] | None = None) -> list[str]:
    """Mask the conversations still waiting to be read (or the ``episodes`` named) that name a tombstoned thing, in
    place, before any engine sees them: the body, the title, the offsets the turns sidecar holds, the content hash.
    Returns the bank-relative paths it wrote (the caller commits them). Never raises."""
    from api.services import bank_index, episode_delete, episode_ids, episode_staging, markdown_parser, sensitive_flags

    memory_path = Path(memory_path)
    try:
        idx = index(memory_path)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Tombstone sweep skipped: {type(exc).__name__}")
        return []
    if idx is None:
        return []
    skip = set(exclude)
    if episodes is None:
        targets = [e.stem for e in bank_index.files(memory_path, "episodes")
                   if not (e.frontmatter or {}).get("processed") and e.stem not in skip]
    else:
        targets = [e for e in episodes if e not in skip]
    done: list[str] = []
    for stem in targets:
        path = private_store.path(memory_path, stem)
        try:
            with episode_ids.episode_lock(path.parent):
                if not private_store.exists(path):
                    continue
                parsed = markdown_parser.parse(path)
                fm = dict(parsed.frontmatter)
                if episode_delete.is_deleted(fm):
                    continue
                body, spans = mask_text(parsed.body, idx)
                title_hit = bool(fm.get("title")) and idx.names(str(fm.get("title")))
                if not spans and not title_hit:
                    continue
                if spans:
                    shift = _shift(spans)
                    fm = {k: sensitive_flags._shift_offsets(v, shift) for k, v in fm.items()}  # noqa: SLF001
                    fm["content_hash"] = episode_staging.content_hash(body)
                if title_hit:
                    fm["title"] = MARK
                markdown_parser.write(path, fm, body)
            done.append(private_store.rel(stem))
        except Exception as exc:  # noqa: BLE001 - one conversation never stops the rest
            logger.warning(f"Tombstone sweep skipped a conversation: {type(exc).__name__}")
    if done:
        bank_index.invalidate(memory_path)
    return done
