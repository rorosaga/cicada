"""What a deletion does with every file that can hold a conversation's words or ids (rulings 97 and 98; G255).

The class of bug this ends (21 Dec 2026): a new file is added to the bank or to ``$CICADA_HOME``, and the forget and the
hard delete never hear of it. ``pending_skills.jsonl`` was one: a held skill kept its description, in the memory and in
every git version, after the only conversation behind it was deleted for good. A file missed at the tip also kept its
names out of the history scrub, which leaves alone any name the memory still holds.

So every file is in one of two tables, each with its reason, and ``test_forget_reach`` fails on one that is not:

* :data:`BANK`: files in a memory. Its git history follows the same rule, since the hard delete passes every older version
  through ``episode_forget.transform``.
* :data:`HOME`: the names ``home_areas`` lists as able to hold words (``PRIVATE``) or written by another program
  (``OUTSIDE``), all outside git.

A plain Delete keeps what Sleep taught (ruling 97), so only :data:`STUB` acts on it at once. "Delete and forget" applies
:data:`FORGET` at once. Emptying Recently Deleted, by hand or after 30 days, does both on every version, and everything
in :data:`HOME`. **An undeclared bank file is still cleaned**, by the exact-id rule (:func:`ids_text`): declaring says it
was thought about, and never is what makes it safe.

This module also holds the two generic cleaners: :func:`ids_text` (a bank file of ids) and :func:`sweep` (Cicada's own
stores). Both remove the smallest record that names a deleted thing. Counts only reach a log.
"""
from __future__ import annotations

import base64
import binascii
import json
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from loguru import logger

from api.services import private_store

# --------------------------------------------------------------------------- the memory's own files

STUB = "stub"          # the conversation itself: its words go at the Delete, its older versions at the emptying
FORGET = "forget"      # a rule in ``episode_forget.RULES``: at "Delete and forget", and on every version at the emptying
INDEX = "index"        # derived, never in git: forgets the words at the Delete, rebuilt at the emptying
EMPTIED = "emptied"    # ``hard_delete`` takes it out of the file and of every version, at the emptying
KEPT = "kept"          # stays, and why

#: ``name -> (what a deletion does, why)``. A folder's row covers what is in it, except ``sources/``, where every file
#: is another store and has its own.
BANK: dict[str, tuple[str, str]] = {
    "episodes": (STUB, "the conversation"),
    "entities": (FORGET, "pages, their claims, and the claims and facts ledgers beside them"),
    "hubs": (FORGET, "lists of pages"),
    "_index.md": (FORGET, "the list of hubs and pages"),
    "graph_edges.yaml": (FORGET, "links between pages"),
    "inbox": (FORGET, "questions, open, settled and decided"),
    "clarifications": (FORGET, "questions, before the inbox"),
    "nudges": (FORGET, "questions, before the inbox"),
    "pending_entities.jsonl": (FORGET, "names heard once"),
    "pending_facts.jsonl": (FORGET, "what Sleep read and still owes"),
    "pending_skills.jsonl": (FORGET, "skills seen in one conversation"),
    "_redirects.yaml": (FORGET, "old page ids"),
    "_merge_rejected.yaml": (FORGET, "pairs of pages kept apart, by id and name"),
    "_same_name_doubts.yaml": (FORGET, "pairs of people in doubt, by id"),
    "_claim_watermarks.json": (FORGET, "decay dates by claim id"),
    "_decay_held.json": (FORGET, "decay state by page id"),
    "_still_answered.yaml": (FORGET, "answers by claim id"),
    "_contacts_rejected.yaml": (FORGET, "cards the person took off a page, by page id"),
    "project_groupings.yaml": (FORGET, "projects dismissed or imported, by page id"),
    "sources/chat-follow.json": (FORGET, "chats to follow: who, and the words that asked"),
    "_state.md": (EMPTIED, "the state every agent is sent, with recent conversations' titles"),
    ".awake": (INDEX, "a conversation's provisional read; removed with its words"),
    "search_index.db": (INDEX, "the word index"),
    "vector_index.db": (INDEX, "the meaning index"),
    "assets": (KEPT, "pictures the person added, and looks; a removed page's picture goes at the emptying"),
    "candidates": (KEPT, "an empty folder every memory is made with"),
    "_procedures": (KEPT, "an empty folder every memory is made with"),
    "_preferences.md": (KEPT, "the person's own block"),
    "_predicates.yaml": (KEPT, "the words relations are written in, shared by every page"),
    "_decay_tuning.yaml": (KEPT, "how fast each kind of page fades: numbers"),
    "_chats.yaml": (EMPTIED, "the person's marks on a chat, a title of theirs too: they go with its last conversation"),
    "import_deselected.json": (KEPT, "chats left out of an import: an export's own ids, never a title"),
    "backlog": (KEPT, "items the person or an agent filed; each has its own delete"),
    "reminders": (KEPT, "what the person asked to be reminded of; each has its own delete"),
    "design": (KEPT, "looks the person saved"),
    "groups": (KEPT, "the person's groups of saves"),
    "captures": (KEPT, "captures of sites, not of a conversation"),
    "feeds.yaml": (KEPT, "the feeds followed"),
    "calendars.yaml": (KEPT, "the calendars followed"),
    "sleep_schedule.yaml": (KEPT, "when Sleep runs"),
    "sync_state.json": (KEPT, "when each source last synced: counts and days"),
    "_home.json": (KEPT, "which computer holds the memory"),
    "_bank.yaml": (KEPT, "what the memory is"),
    "_format.json": (KEPT, "how the memory is stored"),
    "sources/agent_memory.json": (KEPT, "which of an agent's notes were read: paths and hashes"),
    "sources/apple_books.json": (KEPT, "a switch"),
    "sources/bookmark_seen.json": (KEPT, "which bookmarks were seen: hashes"),
    "sources/calendar_index.json": (KEPT, "which calendar entries were read; a deleted one is not read again"),
    "sources/folder_citations.json": (KEPT, "papers a watched file cites"),
    "sources/folders.json": (KEPT, "the folders watched"),
    "sources/mail.json": (KEPT, "mail settings"),
    "sources/messages.json": (KEPT, "which chats are ticked"),
    "sources/telegram.json": (KEPT, "which chats are ticked"),
    "sources/whatsapp.json": (KEPT, "which chats are ticked"),
    "sources/notes_index.json": (KEPT, "which note is which conversation; a deleted one is not read again"),
    "sources/locked_notes": (STUB, "words of a note locked since it was read; they go with its conversation"),
    "sources/folder_reasons.json": (KEPT, "why the person keeps a folder of saves"),
    "sources/list_order.json": (KEPT, "the order a site lists saves in, by hash"),
    "meetings": (EMPTIED, "who the person said a meeting's speaker is: goes with its meeting"),
    "sources/reading": (KEPT, "reading lists: what a site listed"),
    "sources/url_index.json": (KEPT, "the person's saves; a save has its own delete (`bookmark_forget`)"),
    "sources/watched": (KEPT, "videos watched, from the sites' own histories"),
    "sources/wispr_flow.json": (KEPT, "a switch and the person's speaker names"),
}

# --------------------------------------------------------------------------- Cicada's own stores

SWEPT = "swept"        # this memory's files: every record naming a deleted thing goes
SHARED = "shared"      # the same, in files every memory shares
DROPPED = "dropped"    # a cache of this memory: it goes whole, and is built again on use
OWN = "own"            # a store with its own rule in ``hard_delete``
LEFTOVER = "leftover"  # scratch: a file of :data:`LEFTOVERS`' names that a stopped run left over a day ago goes

#: ``name in $CICADA_HOME -> (what an emptying does, why)``.
HOME: dict[str, tuple[str, str]] = {
    # queues
    "video_queue": (SWEPT, "videos to watch"),
    "explore_queue": (SWEPT, "sites to explore"),
    "reading_asks": (SWEPT, "links to read"),
    "mention_asks": (SWEPT, "saves a conversation talked about"),
    "agent_requests": (SWEPT, "what agents asked, with their reasons"),
    "refresh_queue": (SWEPT, "sources to check again, by page"),
    "export_requests": (SWEPT, "exports asked for"),
    "repairs": (SWEPT, "copies a repair made, each named by its conversation, so the copy goes whole"),
    "inbox_catchup": (SWEPT, "question ids"),
    "question_revisits": (SWEPT, "question ids"),
    "fading-offers": (SWEPT, "page ids"),
    "harness_seen": (SWEPT, "question ids"),
    "harness_sessions": (SHARED, "sessions running now"),
    "reminder-due-said.json": (SHARED, "reminders said"),
    "idempotency": (SHARED, "answers kept for a resend, titles in them"),
    "goodreads_waiting.json": (KEPT, "the person's own Goodreads export, waiting"),
    "site_later.json": (KEPT, "the person's saves"),
    "spool": (KEPT, "on its way to a capture, which refuses a deleted conversation and masks a turn naming it"),
    # caches
    "cache": (OWN, "page headers (`header_snapshot`), with a stopped save's leftovers"),
    "handshake": (DROPPED, "the primer, with recent titles"),
    "derived": (OWN, "saves joined to pages (`derived_store`)"),
    "continuity": (OWN, "the index of conversations"),
    "continuity-hook-hints": (SHARED, "hashes of folders"),
    "previews": (SHARED, "link previews, by page"),
    "logos": (SHARED, "logos, by page or site"),
    "image-cache": (KEPT, "pictures of links, by hash"),
    "readmes": (SWEPT, "repositories' readmes, by page"),
    "pictures": (SWEPT, "people's photos, by page"),
    "link_enrich": (SWEPT, "the last run's counts"),
    "lazy-articles": (OWN, "page ids"),
    "page-reads": (OWN, "page ids"),
    "web_context": (SWEPT, "lookups, by page"),
    "web_check": (SWEPT, "checks, by page"),
    "site_lookup": (SWEPT, "sites, by page"),
    "books": (KEPT, "public facts about books, by ISBN"),
    "captures": (KEPT, "captures of sites, not of a conversation"),
    "look-reads": (SWEPT, "looks read"),
    "design-index": (SWEPT, "the board's index"),
    "alias_reads": (SWEPT, "answers by hash"),
    "full_name_reads": (SWEPT, "answers by hash"),
    "typo_reads": (SWEPT, "answers by hash"),
    "two_name_reads": (SWEPT, "names that may be one, by page id"),
    "which_one_reads": (SWEPT, "answers by hash"),
    "described_landing_reads": (SWEPT, "answers by hash"),
    "inbox_judged": (SWEPT, "question ids"),
    "inbox_tidy": (SWEPT, "counts"),
    "sensitive_sweep": (SWEPT, "conversation ids"),
    "group-suggestions": (SWEPT, "suggested groups and examples"),
    "group-sorting": (SWEPT, "how groups were sorted"),
    "saved_join.json": (KEPT, "a switch per memory"),
    "saved_lists.json": (KEPT, "the person's lists on other sites"),
    "youtube_lists.json": (KEPT, "the person's lists on YouTube"),
    "substack_lists.json": (KEPT, "the person's lists on Substack"),
    "save-looks": (SWEPT, "saves offered as looks, by conversation id"),
    "chat-marks-backfill.json": (KEPT, "which memories were marked"),
    "source-edits": (KEPT, "hashes of files agents edited"),
    # sync, devices, copies
    "sync": (OWN, "calls kept 8 days for a takeover, the capture record; the published log starts again"),
    "replica_of": (KEPT, "which memory this computer copies; a copy is thrown away and made again (`replica`)"),
    "devices": (KEPT, "paired devices"),
    "remote": (KEPT, "the connector's clients"),
    "merge": (KEPT, "a memory being brought in; its folder goes when that ends (`bring_in_apply`)"),
    "exports": (LEFTOVER, "an export on its way to the browser"),
    "incoming": (KEPT, "a memory from a file, which goes within a day (`memory_file.sweep`)"),
    "given": (KEPT, "to whom pages were given, by id: a later delete says their copy stays (`given_away`)"),
    "backup": (OWN, "every dated version follows the rewritten history (`backup.record_purge`)"),
    # deleting
    "recently_deleted": (OWN, "the entry goes last"),
    "tombstones": (KEPT, "keyed hashes, so it never comes back (ruling 98 (A))"),
    "work": (OWN, "the rewrite's own scratch, removed when it ends"),
    # logs and counts
    "logs": (OWN, "lines naming it"),
    "telemetry": (OWN, "rows naming it"),
    "traces": (KEPT, "what was on the screen, sealed; it empties itself within 30 days"),
    "training-record": (OWN, "calls that held it, at the Delete itself"),
    # people and media
    "people": (OWN, "a number only it said leaves the vault; the address book is the person's"),
    "files": (KEPT, "media the person added, each with its own page"),
    "telegram": (KEPT, "cursors, consents and people's photos"),
    "github": (SHARED, "which repository an agent opened"),
    # Sleep and agents
    "sleep": (SWEPT, "runs, and what each step decided, by page and conversation"),
    "agents": (KEPT, "which agents connected"),
    "skills": (KEPT, "skills installed and asked for"),
    "skills-archive": (KEPT, "skills put aside"),
    "state": (KEPT, "which of an agent's notes were sent: paths and hashes"),
    "working-rules": (OWN, "rules read from an agent's notes"),
    "jobs": (KEPT, "a job's sandbox: code, removed when it ends"),
    "repos": (KEPT, "clones of repositories"),
    "bench": (KEPT, "benchmark copies, made by hand"),
    # settings
    **{name: (KEPT, "a setting") for name in (
        "owner.json", "memory_places.json", "connections.json", "reading.json", "reading-last.json",
        "agent_methods.json", "agent_folders.json", "agent-harness.json", "agent-browser.json", "editors.json",
        "numbers_switch.json", "chat_window_switch.json")},
    # written by other programs
    "codex": (KEPT, "the Codex engine's own home; Cicada runs it so that it saves no session (`--ephemeral`)"),
    "engine-scratch": (LEFTOVER, "what an engine was sent, removed after each call"),
    "agent-chrome": (KEPT, "a browser profile no longer used"),
    "chat-media": (OWN, "thumbnails of the deleted chat"),
}


def bank_rule(rel: str) -> tuple[str, str] | None:
    """The row for a bank-relative path, or None for one no table knows."""
    parts = rel.split("/")
    if parts[0] == "sources" and len(parts) > 1:
        return BANK.get("/".join(parts[:2]))
    return BANK.get(parts[0])


# --------------------------------------------------------------------------- taking a record out

#: The answer for a record that goes whole.
GONE = object()


def scrub(value, names_it: Callable[[str], bool]):
    """``(value, removed)`` without the smallest records naming a deleted thing, or ``(GONE, n)`` when the value itself is
    one: a string that names it; a map with a plain field that does; a row of plain values (a pair) holding it. A map
    keyed by it loses that key, and a list of ids under a key loses only that id."""
    if isinstance(value, str):
        return (GONE, 1) if names_it(value) else (value, 0)
    if isinstance(value, dict):
        out, n, hit = {}, 0, False
        for key, item in value.items():
            if isinstance(key, str) and names_it(key):
                n += 1
                continue
            new, k = scrub(item, names_it)
            n += k
            if new is GONE:
                hit = hit or isinstance(item, str)
                continue
            out[key] = new
        return (GONE, max(n, 1)) if hit else (out, n)
    if isinstance(value, list):
        out, n = [], 0
        for item in value:
            if isinstance(item, list) and any(isinstance(x, str) and names_it(x) for x in item):
                n += 1            # a pair, or a row: half of it says nothing
                continue
            new, k = scrub(item, names_it)
            n += k
            if new is not GONE:
                out.append(new)
        return out, n
    return value, 0


def _scrub_file(value, names_it: Callable[[str], bool]):
    """:func:`scrub` for a whole file. One that holds records loses only what names it, never everything because a field
    of its own did (a "last read" beside the records); a file that is one flat record goes."""
    if not (isinstance(value, dict) and any(isinstance(v, (dict, list)) and v for v in value.values())):
        return scrub(value, names_it)
    out, n = {}, 0
    for key, item in value.items():
        new, k = (GONE, 1) if isinstance(key, str) and names_it(key) else scrub(item, names_it)
        n += k
        if new is not GONE:
            out[key] = new
    return out, n


_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')


def _json_like(text: str, data, names_it: Callable[[str], bool]) -> str:
    """``data`` as JSON, laid out as ``text`` was. A file with one record a line only loses those lines, so nothing else
    in it (or in its older versions) moves."""
    def named(line: str) -> bool:
        for m in _STRING.finditer(line):
            try:
                if names_it(json.loads(m.group(0))):
                    return True
            except ValueError:
                continue
        return False

    lines = re.sub(r",(\s*[\]}])", r"\1", "".join(x for x in text.splitlines(keepends=True) if not named(x)))
    try:
        if json.loads(lines) == data:
            return lines
        before = json.loads(text)
    except ValueError:
        before = None
    end = "\n" if text.endswith("\n") else ""
    for indent in (2, 1, None):
        for ascii_only in (False, True):
            if before is not None and json.dumps(before, indent=indent, ensure_ascii=ascii_only) + end == text:
                return json.dumps(data, indent=indent, ensure_ascii=ascii_only) + end
    return json.dumps(data, indent=2, ensure_ascii=False) + end


def ids_text(rel: str, text: str, names_it: Callable[[str], bool]) -> tuple[str | None, int]:
    """A bank file of ids (JSON, JSON lines or YAML) without the records naming a deleted thing; ``None`` when nothing is
    left. Anything else, and a file that does not parse, comes back as it is."""
    if rel.endswith(".jsonl"):
        out, n = [], 0
        for line in text.splitlines(keepends=True):
            try:
                new, k = scrub(json.loads(line), names_it) if line.strip() else (None, 0)
            except ValueError:
                new, k = None, 0
            if not k:
                out.append(line)
                continue
            n += k
            if new is not GONE:
                out.append(json.dumps(new, ensure_ascii=False) + "\n")
        return ("".join(out) or None, n) if n else (text, 0)
    if rel.endswith(".json"):
        try:
            new, n = _scrub_file(json.loads(text), names_it)
        except ValueError:
            return text, 0
        if not n:
            return text, 0
        return (None, n) if new is GONE or not new else (_json_like(text, new, names_it), n)
    if rel.endswith((".yaml", ".yml")):
        import yaml

        from api.services import markdown_parser

        try:
            new, n = _scrub_file(markdown_parser.load_yaml(text), names_it)
        except Exception:  # noqa: BLE001 - a file that does not parse is no reason to damage it
            return text, 0
        if not n:
            return text, 0
        if new is GONE or not new:
            return None, n
        head = re.match(r"(?:#[^\n]*\n)*", text).group(0)
        return head + yaml.safe_dump(new, allow_unicode=True, sort_keys=False), n
    return text, 0


# --------------------------------------------------------------------------- what one emptying looks for

#: A title shorter than this is too common to look for inside other text.
MIN_TITLE = 12


def spellings(name: str) -> list[str]:
    """``name`` as a file may hold it: itself, and as an ASCII-only JSON or YAML writer escapes it."""
    return list(dict.fromkeys((name, json.dumps(name)[1:-1])))


@dataclass
class Deleted:
    """What one emptying removes, as its stores may name it. ``names`` (only ones the memory no longer holds anywhere) and
    conversation ids are looked for as whole words in any text; a page id and a title only as a whole value, since either
    can be ordinary words. Nothing here is shared with a conversation that stays."""
    pages: set[str] = field(default_factory=set)
    episodes: set[str] = field(default_factory=set)
    #: Ids only deleted conversations go by elsewhere: their session, or their chat.
    sessions: set[str] = field(default_factory=set)
    #: Every chat one of them was in, with those that go on.
    chats: set[str] = field(default_factory=set)
    names: list[str] = field(default_factory=list)
    titles: list[str] = field(default_factory=list)

    def pattern(self) -> re.Pattern | None:
        cached = self.__dict__.get("_p", False)
        if cached is False:
            words = [w for w in (*self.episodes, *(s for s in self.sessions if len(s) >= 8), *self.names) if w]
            words = sorted({s for w in words for s in spellings(w)}, key=len, reverse=True)
            cached = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, words)) + r")(?!\w)",
                                re.IGNORECASE) if words else None
            self.__dict__["_p"] = cached
        return cached

    def named_in(self, text: str) -> bool:
        if text in self.pages or (len(text) >= MIN_TITLE and text.strip().casefold() in self._titles()):
            return True
        if text.startswith("entities/") and text[len("entities/"):].removesuffix(".md") in self.pages:
            return True
        pattern = self.pattern()
        return bool(pattern and pattern.search(text))

    def _titles(self) -> set[str]:
        return {t.casefold() for t in self.titles}

    def mentioned_in(self, text: str) -> bool:
        """:meth:`named_in`, with a title inside other text too: for a file that is rebuilt, where one match too many
        loses nothing."""
        folded = text.casefold()
        return self.named_in(text) or any(len(t) >= MIN_TITLE and t in folded for t in self._titles())


# --------------------------------------------------------------------------- the sweep of $CICADA_HOME

LEFTOVER_S = 86400
#: The files Cicada itself writes in its two scratch folders, each by its whole path there; the eight letters are
#: ``tempfile``'s. Nothing else in them is ever touched, whatever its age (22 Dec 2026).
LEFTOVERS = {
    "engine-scratch": re.compile(
        r"codex/call-[a-z0-9_]{8}\.(?:md|json)"                                                # codex_engine._write_private
        r"|(?:cursor|opencode|grok|antigravity)/call-[a-z0-9_]{8}/(?:request\.md|\.cursor/cli\.json)"),  # cli_engines.build_call
    "exports": re.compile(r"cicada-[^/]+-\d{8}T\d{6}Z(?:-\d+)?\.(?:zip(?:\.age)?|cicada)"),      # bank_registry.export_path
}
_TEXT = (".jsonl", ".log", ".txt", ".md")


def _own_tokens(memory_path: Path) -> set[str]:
    """Every way a store names this memory in a path."""
    from api.services import continuity_sessions, derived_store, sleep_local, video_queue

    path = Path(memory_path)
    out = {path.name}
    for key in (sleep_local.bank_key, continuity_sessions.bank_file_id, derived_store.bank_key,
                video_queue.bank_slug):
        try:
            out.add(str(key(path) or ""))
        except Exception:  # noqa: BLE001 - a store that cannot name this memory holds nothing of it
            continue
    return {t for t in out if t}


def _is_ours(parts: Iterable[str], tokens: set[str]) -> bool:
    return any(p in tokens or any(p.startswith(f"{t}.") for t in tokens) for p in parts)


def _files(base: Path) -> list[Path]:
    if base.is_symlink():
        return []
    if base.is_file():
        return [base]
    with private_store.raw("lists a store's files, to clean each through the door"):
        return sorted(p for p in base.rglob("*") if p.is_file() and not p.is_symlink()) if base.is_dir() else []


def _stale(path: Path) -> bool:
    try:
        return time.time() - path.stat().st_mtime > LEFTOVER_S
    except OSError:
        return False


def _clean_sqlite(path: Path, deleted: Deleted) -> int:
    conn = private_store.connect(path, timeout=30)
    try:
        conn.create_function("cicada_names", 1, lambda v: int(isinstance(v, str) and _line_names(v, deleted)))
        gone = 0
        for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
            quoted = '"' + table.replace('"', '""') + '"'
            columns = ['"' + c[1].replace('"', '""') + '"' for c in conn.execute(f"PRAGMA table_info({quoted})")]
            where = " OR ".join(f"cicada_names({c})" for c in columns)
            gone += max(conn.execute(f"DELETE FROM {quoted} WHERE {where}").rowcount, 0)
        conn.commit()
        if gone:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.execute("VACUUM")
        return gone
    finally:
        conn.close()


def _line_names(line: str, deleted: Deleted) -> bool:
    """Does a log line or a JSON row name a deleted thing, inside a base64 body too (a call kept as it was sent)?"""
    return deleted.named_in(line) or any(deleted.named_in(v) for v in strings(line))


def strings(text: str) -> Iterable[str]:
    """Every string in a JSON text, keys too, and in a JSON body kept as base64 inside it."""
    try:
        todo = [json.loads(text)]
    except ValueError:
        return
    while todo:
        value = todo.pop()
        if isinstance(value, dict):
            todo += [*value.keys(), *value.values()]
        elif isinstance(value, list):
            todo += value
        elif isinstance(value, str):
            yield value
            if len(value) >= 24 and re.fullmatch(r"[A-Za-z0-9+/\s]+={0,2}", value):
                try:
                    todo.append(json.loads(base64.b64decode(value).decode("utf-8")))
                except (binascii.Error, ValueError):
                    continue


def clean_file(path: Path, deleted: Deleted) -> int:
    """One of Cicada's own files without the records naming a deleted thing. How many went."""
    from api.services import oslock

    lock = path.with_name(path.name + ".lock")
    if lock.is_file():          # the store's own lock, where it has one: never between its read and its write
        with open(lock, "a") as held:
            oslock.flock(held.fileno(), oslock.LOCK_EX)
            try:
                return _clean_file(path, deleted)
            finally:
                oslock.flock(held.fileno(), oslock.LOCK_UN)
    return _clean_file(path, deleted)


def _clean_file(path: Path, deleted: Deleted) -> int:
    if path.stem in deleted.pages or path.stem in deleted.episodes:
        private_store.unlink(path, missing_ok=True)
        return 1
    if path.suffix in (".db", ".sqlite"):
        return _clean_sqlite(path, deleted)
    if path.suffix != ".json" and path.suffix not in _TEXT:
        return 0
    try:
        text = private_store.read_text(path)
    except (OSError, UnicodeDecodeError):
        return 0
    if path.suffix == ".json":
        new, n = ids_text(path.name, text, deleted.named_in)
    else:
        lines = text.splitlines(keepends=True)
        kept = [line for line in lines if not _line_names(line, deleted)]
        new, n = "".join(kept), len(lines) - len(kept)
    if not n:
        return 0
    if new:
        private_store.write_text(path, new)
    else:
        private_store.unlink(path, missing_ok=True)
    return n


def drop_primers(memory_path: Path) -> int:
    """Every :data:`DROPPED` cache of this memory."""
    tokens, n = _own_tokens(memory_path), 0
    for name, (how, _why) in HOME.items():
        if how != DROPPED:
            continue
        base = private_store.home(name)
        for path in _files(base):
            if _is_ours(path.relative_to(base.parent).parts, tokens):
                private_store.unlink(path, missing_ok=True)
                n += 1
    return n


def _is_leftover(name: str, base: Path, path: Path) -> bool:
    return name in LEFTOVERS and LEFTOVERS[name].fullmatch(path.relative_to(base).as_posix()) is not None


def sweep(memory_path: Path, deleted: Deleted) -> dict[str, int]:
    """Clean every store of :data:`HOME` with no rule of its own. ``records``, ``files`` and ``failed``, counts only: one
    that cannot be cleaned never stops the rest."""
    tokens = _own_tokens(memory_path)
    out = {"records": 0, "files": drop_primers(memory_path), "failed": 0}
    for name, (how, _why) in HOME.items():
        if how not in (SWEPT, SHARED, LEFTOVER):
            continue
        base = private_store.home(name)
        for path in _files(base):
            try:
                staged = path.name.startswith(".") and path.name.endswith(".tmp")   # a store's own half-made save
                if how == LEFTOVER or staged:
                    if _stale(path) and (staged and how != LEFTOVER or _is_leftover(name, base, path)):
                        private_store.unlink(path, missing_ok=True)
                        out["files"] += 1
                    continue
                if how == SWEPT and not _is_ours(path.relative_to(base.parent).parts, tokens):
                    continue
                out["records"] += clean_file(path, deleted)
            except Exception as exc:  # noqa: BLE001 - one store never stops the rest
                out["failed"] += 1
                logger.warning(f"Emptying: a file of {name} could not be cleaned ({type(exc).__name__})")
    return out


def drop_chat_media(ids: Iterable[str]) -> int:
    """The thumbnails the app drew for these chats (``ChatMediaCache``: one folder a chat). Drawn again if one is opened."""
    n, base, ids = 0, private_store.home("chat-media"), set(ids)
    for folder in base.glob("*/*") if base.is_dir() else []:
        if folder.is_dir() and not folder.is_symlink() and folder.name in ids:
            shutil.rmtree(folder, ignore_errors=True)
            n += 1
    return n
