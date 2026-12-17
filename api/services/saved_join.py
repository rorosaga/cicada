"""A link the person wrote in their own words, joined to the saved post it names (G259, owner 2026-12-05).

The case that made it: a reel saved on Instagram came in with the 25 Nov export as "Instagram post", no caption, no
author. The same link sat in one of his notes days earlier, beside his own words on why it mattered. The two were never
joined, so a search in his words found neither, and the save's reason (ruling 80: a save always has one) was never read.
Two defects made that, and both are fixed for the class, not the case:

* **One post, many spellings.** A note holds ``/reel/<code>/?…``; the export saved ``/p/<code>/``. ``url_index`` is keyed
  by one spelling. :func:`link_keys` gives every key a post answers to (``saved_lists.canonical``'s aliases for X,
  Instagram, LinkedIn, Reddit, Pinterest and TikTok), so either side finds the other.
* **Only one direction in time.** ``saved_mentions`` names a save when a conversation that holds its link is READ, so a
  note written before the save existed never names it. :func:`pairs` joins both ways: every save against every link the
  person wrote, whenever each was written.

**What is kept: a span, never a copy.** A joined save's episode carries ``said_with`` (frontmatter only, through
``episode_staging.amend_frontmatter``): up to :data:`MAX_SAID` ``{episode, start, end, hash}`` spans into the person's own
episodes, newest conversation first. Episodes are never replaced (the capture rail), so a span stays exact; ``hash`` is the
quoted text's, so a reader that finds other words there drops it. Every reader resolves the words at read time
(:func:`said_text`): the save's reason (``saved_why.reason_of``), its search document, what Sleep reads with it.

**Whose words.** Only the person's own turns (``evidence.turns`` role ``user``, with the episode's declared authorship):
never an agent's reply, a page's words, another speaker in a meeting, or a save's own record. The line holding the link is
the reason; a bare link takes the line above it in the same turn.

**When.** The Sleep tail joins what is new since the bank's first join (:func:`join`, the cursor in
``$CICADA_HOME/saved_join.json``); an older pair is the one-time backfill's (``api.scripts.saved_join_backfill``), a write
to an existing bank the owner approves after a dry run. No model, no fetch. Nothing here logs a title, a link or a word.
"""

from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from api.services import private_store
from api.services import oslock
from api.services import bank_index, evidence, history_index

#: Spans kept per save: the newest conversations that hold its link (a note's revisions are one conversation).
MAX_SAID = 3
#: A reason line is at most this long when shown or indexed (the line, never the whole note).
MAX_REASON_CHARS = 240
#: A line with fewer words than this once its links are gone is a bare link: the line above it is the reason.
_BARE_WORDS = 3
#: A kept line says at least this many words once its links and placeholders are gone.
MIN_REASON_WORDS = 2
SAID_KEY = "said_with"
_URL_RE = re.compile(r"https?://[^\s<>()\[\]\"'`]+")
_TRAIL = ".,;:!?*_"
#: The derived per-episode record version (bump when ``_links_of`` changes what it returns).
_DIGEST_TAG = "saved-join-2"
_DIGEST_NAME = "saved_join_links"
_CURSOR_FILE = "saved_join.json"


@dataclass(frozen=True)
class Said:
    """One line of the person's own words holding a link: where it is, and when that conversation was."""

    episode: str
    start: int
    end: int
    hash: str
    conversation: str
    when: str

    def record(self) -> dict:
        return {"episode": self.episode, "start": self.start, "end": self.end, "hash": self.hash}


def link_keys(url: str) -> set[str]:
    """Every ``url_index`` key one link answers to: its own, and every spelling of the same post on a site whose post
    addresses Cicada knows (``/p/`` and ``/reel/``, ``x.com`` and ``twitter.com``, a tracking query dropped)."""
    from api.services import media_ingestor, saved_lists

    url = str(url or "").strip().rstrip(_TRAIL)
    if not url:
        return set()
    keys = {media_ingestor.url_hash(url)}
    for key in saved_lists.PLATFORMS:
        found = saved_lists.canonical(key, url)
        if found is None:
            continue
        canonical, aliases = found
        keys.update(media_ingestor.url_hash(u) for u in (canonical, *aliases))
        break
    return keys


def lookup(index: dict, url: str) -> dict | None:
    """The ``url_index`` entry for ``url`` under any of its spellings, or ``None``."""
    for key in sorted(link_keys(url)):
        entry = index.get(key)
        if isinstance(entry, dict) and entry.get("media_entity_id"):
            return entry
    return None


# --- the person's own lines that hold a link ----------------------------------------------------------------------


def _skip(fm: dict) -> bool:
    """An episode whose words are never the person's reason for a save: a save's own record, a removed source, a locked
    note, a book scan."""
    return bool(
        history_index.save_shaped(fm) is not None
        or fm.get("source_deleted_at")
        or fm.get(evidence.LOCKED_NOTE_KEY)
        or str(fm.get("origin") or "") == "book-scan"
    )


def _reason_span(body: str, turn_start: int, turn_end: int, at: int) -> tuple[int, int]:
    """The line holding offset ``at``; a bare link takes the nearest non-empty line above it in the same turn."""
    lo = body.rfind("\n", turn_start, at) + 1
    lo = max(lo, turn_start)
    hi = body.find("\n", at, turn_end)
    hi = turn_end if hi == -1 else hi
    if len(_URL_RE.sub(" ", body[lo:hi]).split()) < _BARE_WORDS:
        cursor = lo - 1
        while cursor > turn_start:
            prev_lo = max(body.rfind("\n", turn_start, cursor) + 1, turn_start)
            if body[prev_lo:cursor].strip():
                return prev_lo, hi
            cursor = prev_lo - 1
    return lo, hi


def _links_of(f) -> list[tuple[list[str], int, int]]:
    """``[(link keys, start, end)]`` for each link in the person's own turns of one episode."""
    from api.services import authorship

    fm = f.frontmatter or {}
    if _skip(fm):
        return []
    try:
        raw = private_store.read_text(f.path, errors="replace")
    except OSError:
        return []
    if "http" not in raw:
        return []
    body = f.body()
    gaps = evidence.gap_ranges(fm, body)
    out: list[tuple[list[str], int, int]] = []
    seen: set[tuple[int, int]] = set()
    for turn in evidence.turns(body, override=authorship.of(fm), gaps=gaps):
        if turn.role != "user":
            continue
        for m in _URL_RE.finditer(body, turn.content_start, turn.end):
            start, end = _reason_span(body, turn.content_start, turn.end, m.start())
            keys = sorted(link_keys(m.group(0)))
            # A line that says nothing once its links and placeholders are gone is no reason.
            if len(_clean(body[start:end]).split()) < MIN_REASON_WORDS:
                continue
            if keys and (start, end) not in seen:
                seen.add((start, end))
                out.append((keys, start, end))
    return out


def _conversation(fm: dict, stem: str) -> str:
    return str(fm.get("session_id") or fm.get("note_id") or fm.get("source_id") or stem)


def said_links(memory_path: Path) -> dict[str, list[Said]]:
    """``{link key: [Said, …]}`` over every episode, each conversation's newest line first. Derived per episode under its
    ``(mtime, size)`` and kept outside the bank (``derived_store``), so only an episode that moved is read again."""
    from api.services import derived_store

    memory_path = Path(memory_path)
    stored = derived_store.load(memory_path, _DIGEST_NAME, _DIGEST_TAG) or {}
    records: dict[str, list] = {}
    fresh: dict[str, list] = {}
    for f in bank_index.files(memory_path, "episodes"):
        stamp = [f.mtime_ns, f.size]
        old = stored.get(f.stem) if isinstance(stored, dict) else None
        if isinstance(old, list) and len(old) == 2 and old[0] == stamp:
            links = old[1]
        else:
            links = [[keys, s, e] for keys, s, e in _links_of(f)]
        fresh[f.stem] = [stamp, links]
        if links:
            records[f.stem] = links
    if fresh != stored:
        derived_store.save(memory_path, _DIGEST_NAME, _DIGEST_TAG, fresh)
    out: dict[str, list[Said]] = {}
    for stem, links in records.items():
        f = bank_index.file(memory_path, "episodes", f"{stem}.md")
        if f is None:
            continue
        fm = f.frontmatter or {}
        body = None
        for keys, s, e in links:
            if body is None:
                body = f.body()
            said = Said(episode=stem, start=int(s), end=int(e), hash=evidence.body_hash(body[s:e]),
                        conversation=_conversation(fm, stem), when=str(fm.get("timestamp") or fm.get("date") or stem))
            for key in keys:
                out.setdefault(key, []).append(said)
    for key, rows in out.items():
        rows.sort(key=lambda r: r.when, reverse=True)
    return out


# --- saves and the pairs to join ------------------------------------------------------------------------------------


def _saves(memory_path: Path) -> list[tuple[str, dict]]:
    """``[(episode id, frontmatter)]`` of every save with a link and a page."""
    out = []
    for f in bank_index.files(memory_path, "episodes"):
        fm = f.frontmatter or {}
        if history_index.save_shaped(fm) is None or history_index.is_record(fm) or fm.get("source_deleted_at"):
            continue
        if str(fm.get("url") or "").strip() and fm.get("media_entity_id"):
            out.append((f.stem, fm))
    return out


def _chosen(rows: list[Said], save_episode: str) -> list[Said]:
    """The newest line of each conversation, at most :data:`MAX_SAID`, never the save's own episode."""
    picked: list[Said] = []
    convs: set[str] = set()
    for said in rows:
        if said.episode == save_episode or said.conversation in convs:
            continue
        convs.add(said.conversation)
        picked.append(said)
        if len(picked) == MAX_SAID:
            break
    return picked


def pairs(memory_path: Path, *, since: str | None = None) -> list[tuple[str, dict, list[Said]]]:
    """``[(save episode, its frontmatter, the spans to keep)]`` for each save the person's own words hold a link to,
    whose kept spans would change. With ``since`` (an ISO time), only a pair where the save or one of its lines is that
    new or newer: the live pass; without it, every pair (the backfill)."""
    memory_path = Path(memory_path)
    said = said_links(memory_path)
    if not said:
        return []
    out = []
    for stem, fm in _saves(memory_path):
        rows: list[Said] = []
        for key in sorted(link_keys(str(fm.get("url") or ""))):
            rows.extend(said.get(key, ()))
        if not rows:
            continue
        rows = sorted({r: None for r in rows}, key=lambda r: r.when, reverse=True)
        chosen = _chosen(rows, stem)
        if not chosen:
            continue
        if since is not None:
            saved = str(fm.get("added_at") or fm.get("timestamp") or fm.get("saved_at") or "")
            if saved < since and all(r.when < since for r in chosen):
                continue
        want = [r.record() for r in chosen]
        if fm.get(SAID_KEY) == want:
            continue
        out.append((stem, fm, chosen))
    return out


def _apply(memory_path: Path, stem: str, chosen: list[Said], at: str) -> str | None:
    """Keep the spans on the save's episode, and mark it named by the person's words (Track M) when it was not."""
    from api.services import episode_staging

    path = private_store.path(memory_path, stem)
    want = [r.record() for r in chosen]

    def edit(fm: dict) -> bool:
        if history_index.save_shaped(fm) is None or fm.get("source_deleted_at"):
            return False
        changed = False
        if fm.get(SAID_KEY) != want:
            fm[SAID_KEY] = want
            changed = True
        if not fm.get(history_index.NAMED_KEY):
            fm[history_index.NAMED_KEY] = {"why": "link", "at": at}
            changed = True
        return changed

    try:
        return private_store.rel(stem) if episode_staging.amend_frontmatter(path, edit) else None
    except Exception:  # noqa: BLE001 — a missing or malformed file is joined by nobody
        return None


# --- the cursor: what the live pass may join without the backfill -----------------------------------------------------


@contextmanager
def _cursor_lock():
    from api.services import runtime_layout

    home = runtime_layout.cicada_home()
    home.mkdir(parents=True, exist_ok=True)
    lock = home / (_CURSOR_FILE + ".lock")
    with open(lock, "a+") as fh:
        oslock.flock(fh, oslock.LOCK_EX)
        try:
            yield home / _CURSOR_FILE
        finally:
            oslock.flock(fh, oslock.LOCK_UN)


def since_for(memory_path: Path, now: str) -> str:
    """The bank's first-join time, recorded the first time it is asked (``now``). Ids and times only."""
    from api.services import derived_store

    key = derived_store.bank_key(Path(memory_path))
    with _cursor_lock() as path:
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        if not isinstance(data.get(key), str):
            data[key] = now
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        return data[key]


def ask_deeper(memory_path: Path) -> list[str]:
    """Depth on mention (G245) for every save joined to the person's own words: the ask ``mention_asks.offer`` leaves
    for the person's agent (a provider video to the video queue, a walled post to the reading queue), newest join
    first. Run on each Sleep, so a backfill's joins are asked about over the days the queue's bounds allow; a link
    offered once is never offered again, and nothing is asked while agent reading or the save's list is off. The url
    hashes asked. Never raises."""
    try:
        from api.services import mention_asks

        rows = []
        for stem, fm in _saves(Path(memory_path)):
            if not fm.get(SAID_KEY) or mention_asks.list_key(fm.get("origin") or "", fm.get("folder") or "") is None:
                continue
            named = fm.get("named") if isinstance(fm.get("named"), dict) else {}
            rows.append((str(named.get("at") or ""), stem, fm))
        rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
        saves = {stem: {"url": str(fm.get("url") or "").strip(), "origin": str(fm.get("origin") or ""),
                        "folder": str(fm.get("folder") or "")} for _, stem, fm in rows}
        return mention_asks.offer(Path(memory_path), saves) if saves else []
    except Exception as exc:  # noqa: BLE001 - a later run asks
        logger.warning(f"Joined saves not asked about: {type(exc).__name__}")
        return []


def join(memory_path: Path, *, at: str, backfill: bool = False, skip: frozenset[str] = frozenset()) -> list[str]:
    """Join each save to the person's own lines that hold its link: the live pass (new since the bank's first join) or,
    with ``backfill``, every pair. A path in ``skip`` (changed and not yet committed) is left for the next run. The
    paths written, to commit together. Never raises."""
    paths: list[str] = []
    try:
        since = None if backfill else since_for(memory_path, at)
        for stem, _fm, chosen in pairs(memory_path, since=since):
            if private_store.rel(stem) in skip:
                continue
            written = _apply(memory_path, stem, chosen, at)
            if written:
                paths.append(written)
    except Exception as exc:  # noqa: BLE001 — never the reason a Sleep tail fails
        logger.warning(f"Saved join skipped: {type(exc).__name__}")
    return paths


# --- reading the words back -------------------------------------------------------------------------------------------


#: An export's stand-in for a picture (``[image: unnamed]``, ``![alt](…)``) and a link's empty brackets: no one's words.
_PLACEHOLDER_RE = re.compile(r"!?\[(?:image|video|file|attachment)[^\]]*\](?:\([^)]*\))?|!\[[^\]]*\]\([^)]*\)", re.I)
_MD_LINK_RE = re.compile(r"\[([^\]]*)\]\(\s*\)")


def _clean(text: str) -> str:
    text = _URL_RE.sub(" ", text or "")
    text = _PLACEHOLDER_RE.sub(" ", text)
    text = _MD_LINK_RE.sub(r"\1", text)
    text = re.sub(r"\(\s*\)|\[\s*\]", " ", text)
    text = re.sub(r"^[\s#>*\-•]+", "", text)
    text = " ".join(text.split()).strip(" :\u2014-")
    return text[:MAX_REASON_CHARS].rstrip()


def said_text(memory_path: Path, fm: dict | None) -> list[tuple[str, dict]]:
    """``[(the person's words, the span)]`` a save's episode keeps, newest first; a span whose text no longer hashes the
    same is dropped. Reads the quoted episodes; never writes."""
    out: list[tuple[str, dict]] = []
    rows = (fm or {}).get(SAID_KEY) if isinstance(fm, dict) else None
    if not isinstance(rows, list):
        return out
    for row in rows[:MAX_SAID]:
        if not isinstance(row, dict):
            continue
        ep = str(row.get("episode") or "")
        try:
            s, e = int(row.get("start")), int(row.get("end"))
        except (TypeError, ValueError):
            continue
        f = bank_index.file(Path(memory_path), "episodes", f"{ep}.md") if ep.startswith("ep_") else None
        if f is None:
            continue
        body = f.body()
        if not (0 <= s < e <= len(body)) or evidence.body_hash(body[s:e]) != row.get("hash"):
            continue
        words = _clean(body[s:e])
        if words:
            out.append((words, row))
    return out


def reason_words(memory_path: Path, episode_ids) -> str:
    """The person's words kept on any of a page's save episodes, joined, newest first ("" when none)."""
    seen: list[str] = []
    for raw in episode_ids or ():
        ep = str(raw or "")
        f = bank_index.file(Path(memory_path), "episodes", f"{ep}.md") if ep.startswith("ep_") else None
        if f is None:
            continue
        for words, _row in said_text(memory_path, f.frontmatter or {}):
            if words not in seen:
                seen.append(words)
    return " · ".join(seen)


def page_reason(memory_path: Path, fm: dict | None) -> str:
    """Why the person saved the thing a ``media`` page holds, in their words: the reason they gave (``saved_why``) and
    the lines of their own that hold its link, newest first. What search indexes and embeds beside the page."""
    if not isinstance(fm, dict) or str(fm.get("type") or "") != "media":
        return ""
    from api.services import saved_why

    episodes = fm.get("source_episodes") or []
    parts: list[str] = []
    try:
        given = saved_why.reason_of(memory_path, episodes, said=False)
    except Exception:  # noqa: BLE001 — a reason that cannot be read is no reason, never a failed index
        given = None
    if given is not None and given.text:
        parts.append(given.text)
    said = reason_words(memory_path, episodes)
    if said and said not in parts:
        parts.append(said)
    return " · ".join(parts)[: MAX_REASON_CHARS * 2]
