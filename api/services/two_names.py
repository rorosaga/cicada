"""Two names that may be one person or one thing: joined when the record shows it, held in doubt when it does not (G209).

The owner, 2026-12-22: "two same people or two same things written with different names/nicknames or different languages
[...] can just be merged, but i think should happen under the hood. when smth is not clear that is the same it keeps
separate and its noted and once there is evidence that is not the same or it is the same then the action happens."

**The gap.** One name for two people is `same_name_people`'s; a short name inside a full one, a misspelling and an open
question each have a lane. Two names that share no letters had none: on an invented bank "Memo" and "Guillermo", "JT" and
"Jonas Thorsen", one man in two alphabets, an institute and its initials, and an app the person said "is the same app"
under another name all stayed two pages, with nothing on record to say they might be one.

**What a run does**, in Sleep's tail after the older lanes, for the pages and held lines that changed since the last run
only (`_touched`; never a sweep of the memory):

1. *Finds* (code, then one small-model call for at most :data:`SCREEN` names): what each name could be another name of.
   The code offers pages whose names could be forms of one name (`forms`), that say the same rare words (the lexical
   index) or that one conversation of theirs shares; the small model says which of those could be one.
2. *Reads* a pair with the main model, against both records and every turn that names both: names the code can see as
   forms of one name first, then the others, those only when something said ties them (`_tied`).
   **One** needs two agreeing reads, the second told to look for a reason they are two, each standing on words the code
   finds: ``said``, the person's own words presenting the two names as one (a named speaker's, ``heard``, only as a plain
   statement and when the names are also forms of one name that fit nobody else), or ``fact``, one line of
   each side stating the same specific fact AND names the code itself can see as forms of one name (`forms`; a translation
   of a thing's name is the one form only the reader can see), when no turn names both. A shared fact alone never joins: a
   couple shares a house. Two more proofs of one person are read by code (`two_name_proofs`): ``account``, one personal
   account both hold as their own, and ``beside``, one turn of the person's own that says "<Full Name> and I" and then
   "<Short> and me" of one thing. **Two** needs two agreeing reads and a turn of the person's own that names both.
3. *Holds the doubt* (`same_name_doubts` ``names``) of a pair whose names fit or that reads like one: on record, apart, no
   other lane asks about it, and it is read again when either side changes. A pair only the small model thought of leaves no
   trace in the memory.
4. *Acts*: a join or "two" is one undoable settle through the person's own resolver (`inbox_tend.apply`); taking a join
   back keeps the pair apart for good. Anything else leaves the doubt, and a later conversation has it read again.
5. *Asks* only about a doubt that does not read like two, as one question a person would ask, with what was said of each,
   at most :data:`MAX_QUESTIONS` a run and :data:`MAX_OPEN` open. It comes up when either name does (`inbox_ask_gate`).

What was read is remembered outside every bank (ids and digests). Engine-free apart from the injected ``judge``/``screen``.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import subprocess
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path

from loguru import logger

from api.services import (engine_errors, full_name_join, given_names, person_duplicates, private_store, same_name_doubts,
                          text_fold, two_name_proofs)

RULE = "two_names_one"
APART = "two_names_apart"
DETECTED = "two_names"
#: The step's own switch in ``$CICADA_HOME``: there is on, gone is off (:func:`on`).
SWITCH = "two-names-on"
#: Names one run asks the small model about, candidates each is shown beside, and pairs the main model reads. Names past
#: the cap wait for the next runs, the newest :data:`MAX_TODO` of them: one said again comes back by itself.
SCREEN = 60
MAX_TODO = 240
PER_CALL = 15
CANDIDATES = 6
MAX_READS = 12
MAX_QUESTIONS = 3
MAX_OPEN = 10
LINE_CHARS = 220
CLAUSE_CHARS = 60
MIN_QUOTE_CHARS = 12
MAX_UNREAD_TRIES = 2
#: A word on more pages than this, the pair's own, the owner's and the word's own page left out, is common ground.
RARE_PAGES = 3
_EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
#: Never a side: a saved link, a list, a date.
_SKIP_TYPES = frozenset({"media", "directory", "deadline"})
#: Kinds one thing may be filed under twice; a company is never its app, nor a person a thing.
_KINDS = ({"project", "tool", "concept"}, {"location", "concept"}, {"event", "concept"}, {"company", "concept"},
          {"skill", "concept", "tool"})

SYSTEM = ("You decide, from what a person's memory and their conversations hold, whether two names are one real person or "
          "thing, or two, and you answer in JSON.")
SCREEN_SYSTEM = "You spot names that may be two names of one real person or thing, and you answer in JSON."

SCREEN_PROMPT = """A person's memory holds entries that may be ONE real person or thing under two names: a nickname, initials, an abbreviation, a misspelling, the name in another language or alphabet, a former or local name. For each entry N, which of the entries listed under it could be the same person or thing?{speaker}

{items}

List a pair when what is said of both fits one person or thing, or when one name is a usual form of the other and nothing said rules it out. Do not list two that are only related: relatives, colleagues, a company and its product, a part and its whole, a place and what is in it, two versions, an event and its subject.

Answer in JSON only: {{"pairs": [{{"n": <number>, "other": "<letter>"}}]}}"""

PROMPT = """A person's memory holds two entries that may be ONE real {noun} known by two names, or two different ones.{speaker} Decide whether the record shows they are ONE.

A: "{a}" (also written: {a_names}). What the memory holds about A:
{a_record}

B: "{b}" (also written: {b_names}). What the memory holds about B:
{b_record}
{account}
TURNS OF CONVERSATIONS, numbered, each with its day and who said it. The first group names BOTH; the second names one of them:
{turns}

Answer with one of:
- "one": the record shows one {noun}. Give EITHER "said": words copied without gaps from ONE turn that present the two names as the same {noun} (they must carry both names); OR "here" and "there": one line about A and one about B, each copied word for word from what is shown for that side, that state the SAME specific fact about one individual {noun}. OR, for a person, "first" and "then": two passages of ONE turn of the person's own, each copied word for word, where the first has the person and somebody by the one name, just the two of them, doing something ("<Full Name> and I are entering the fair"), and the second tells of that SAME thing with that same one other person by the other name ("<Short> and me finished at four"); never when a third one is in it, when they are two occasions, or when the turn could mean two people. You may give more than one. A fact two different ones can share (an employer, a school, a city, a team, a hobby, a household, a trip taken together) is not enough.
- "two": the record has them as two: a turn names them as two (they met, a list, one compared with the other, one a part, a version, a product, a successor or a relative of the other), or something in it cannot be true of one. When a turn says so, copy its words as "said" (they must carry both names).
- "cannot_tell": anything else. Then "leaning": "two" when they read like two (nothing in common, different worlds), "one" when they read like one, "none" when nothing points either way.
Rules:
- A wrong join tells the person things about one that are true of another; a doubt left costs little. When any turn or anything in the memory points to two, say "two" or "cannot_tell".
- Both names in one turn is not one {noun}: the words must present them as one. A question, a guess, a plan or a joke does not.
- Only the person's own turns and a named speaker's can say it, never an assistant's. A named speaker can be wrong, guess, tease or mean somebody else: their words count only when they plainly talk about these same two.
- That one name is usually short for the other, or its translation, is no evidence by itself: many people share it.
- "how": what the second name is to the first: "nickname", "initials", "spelling", "alphabet", "translation", "renamed" or "other".
- "known_a", "known_b": how a friend would remind the person who or what each is, from what is shown and nothing else: a clause of at most 8 words that follows the name and speaks to them as "you", in English ("who sold you a kayak", "the notary who prepared your deed"). Name neither side in it.

Answer in JSON only: {{"verdict": "one" | "two" | "cannot_tell", "leaning": "one" | "two" | "none", "how": "...", "said": "words of one turn" | null, "here": "words about A" | null, "there": "words about B" | null, "first": "..." | null, "then": "..." | null, "known_a": "...", "known_b": "...", "reason": "one short sentence"}}
"""

SKEPTIC = """You are the sceptical reader. Your job is to look for any reason these are TWO, or that the record does not show them as one, before you answer.

""" + PROMPT.replace("Answer with one of:", 'Answer with one of (say "one" only if, having looked for a reason they are two, you find none):')


#: Shown when the code found one personal account on both records (`two_name_proofs.Accounts.shared`).
ACCOUNT = """
ONE ACCOUNT: the memory holds {account} as A's own and as B's own. A personal account has one owner, so this shows ONE person and "one" needs no other words, UNLESS something shown says otherwise: the account is a team's, a company's, a fan's or used by two people, or anything held about A or about B is somebody else's (another family, another job or another life than the account's owner). Then answer "cannot_tell".
"""


# --------------------------------------------------------------------------- names, read by code

#: Letters of the two alphabets a name is most often respelt from, as they are usually written in Latin letters.
_ROMAN = {**dict(zip("абвгдежзийклмнопрстуфхцчшщъыьэюяёіїєґ",
                     "a b v g d e zh z i i k l m n o p r s t u f kh ts ch sh shch _ y _ e yu ya e i i ie g".split())),
          **dict(zip("αβγδεζηθικλμνξοπρστυφχψως",
                     "a v g d e z i th i k l m n x o p r s t y f ch ps o s".split()))}


@lru_cache(maxsize=65536)
def script(text: str) -> str:
    """The alphabet a name is written in ("LATIN", "CYRILLIC", "CJK"); "" for no letter."""
    letter = next((c for c in str(text or "") if c.isalpha()), "")
    return unicodedata.name(letter, "?").split()[0] if letter else ""


def roman(text: str) -> str:
    """``text`` folded, Cyrillic and Greek letters in Latin ones; any other script as it is."""
    return "".join(_ROMAN.get(c, c) for c in text_fold.fold(str(text or ""))).replace("_", "")


@lru_cache(maxsize=65536)
def _words(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[^\W_]+", roman(text)))


@lru_cache(maxsize=65536)
def _initials(short: str, long_: str) -> bool:
    """"JT" / "Jonas Thorsen", "N.T.I." / "Nordic Tide Institute"."""
    tight = re.sub(r"[\s.\-&]", "", str(short or ""))
    if not (2 <= len(tight) <= 6) or not tight.isalpha() or tight != tight.upper() or tight == tight.lower():
        return False
    words = _words(long_)
    small = [w for w in words if w not in given_names._SMALL]
    return len(small) >= 2 and roman(tight) in ("".join(w[0] for w in words), "".join(w[0] for w in small))


@lru_cache(maxsize=65536)
def _one_word(x: str, y: str) -> bool:
    return x == y or person_duplicates.word_match(x, y) in ("sound", "spelling")


@lru_cache(maxsize=65536)
def _could_be(x: str, y: str) -> bool:
    """`given_names.could_be`, which says yes to two alphabets since there a yes only asks a judge. Here a yes is a form
    the code saw, so a handle with a digit ("0xzorb"), a word it cannot read in the other's letters, and a lone letter (a
    middle initial, the s of "his brother's", "N.O.V.A.") are none."""
    return (min(len(x), len(y)) > 1 and x.isalpha() and y.isalpha() and given_names._script(x) == given_names._script(y)
            and given_names.could_be(x, y))


def form(a: str, b: str, *, person: bool) -> str:
    """How the code itself can see ``a`` and ``b`` as two forms of one name, or "". Never says they are one."""
    wa, wb = (_words(a), _words(b)) if person else (_bare(a), _bare(b))
    if not wa or not wb:
        return ""
    other_alphabet = script(a) != script(b)
    if wa == wb:
        return "alphabet" if other_alphabet else "spelling"
    if _initials(a, b) or _initials(b, a):
        return "initials"
    if len(wa) == len(wb) and all(x == y or _respelt(x, y, person) for x, y in zip(wa, wb)):
        return "alphabet" if other_alphabet else "spelling"
    if not person:
        return ""
    short, full = sorted((wa, wb), key=len)
    if len(short) == 1 and (len(full) == 1 or not other_alphabet):
        givens = full if len(full) == 1 else [g for g in full[:-1] if g not in given_names._TITLES]
        if any(_could_be(short[0], g) for g in givens) or short[0] in full:
            return "nickname"
    return ""


def _respelt(x: str, y: str, person: bool) -> bool:
    """One word written two ways. A number is only itself ("Release 11" / "Release 12"), and a short word of a thing's name too."""
    if any(c.isdigit() for c in x + y) or (not person and min(len(x), len(y)) < 5):
        return False
    return _one_word(x, y)


def forms(a_names: list[str], b_names: list[str], *, person: bool) -> str:
    """`form` over the two titles (each list's first), and for a person of one word against the other's full names too. An
    alias of one word decides nothing: "Alex" on a full name's page would fit every other Alex."""
    if not a_names or not b_names:
        return ""
    pairs = [(a_names[0], b_names[0])]
    if person:
        if len(_words(a_names[0])) == 1:
            pairs += [(a_names[0], y) for y in b_names[1:] if len(_words(y)) > 1]
        if len(_words(b_names[0])) == 1:
            pairs += [(x, b_names[0]) for x in a_names[1:] if len(_words(x)) > 1]
    return next((f for x, y in pairs if (f := form(x, y, person=person))), "")


_ARTICLES = frozenset("the a an el la los las le les il lo gli der die das het de o os as".split())


def _bare(name: str) -> tuple[str, ...]:
    """The words of a thing's name without its leading article ("La Casa del Viento" / "Casa del Viento")."""
    words = _words(name)
    return words[1:] if len(words) > 1 and words[0] in _ARTICLES else words


def _inside(a: str, b: str) -> bool:
    """One name holds every word of the other: a part, a product, a version ("Kelvo" / "Kelvo Notes")."""
    wa, wb = set(_bare(a)), set(_bare(b))
    return bool(wa and wb) and wa != wb and (wa <= wb or wb <= wa)


# --------------------------------------------------------------------------- the sides


@dataclass
class Thing:
    """One name on record: a page, or a line that waits for one."""

    id: str
    name: str
    names: list[str]
    type: str
    page: bool
    episodes: list[str]
    fm: dict = field(default_factory=dict)
    line: object = None

    @property
    def person(self) -> bool:
        return self.type == "person"


def _page_thing(f) -> Thing | None:
    from api.services import role_people

    fm = f.frontmatter or {}
    kind, name = str(fm.get("type") or "concept").lower(), str(fm.get("name") or f.stem)
    if (kind in _SKIP_TYPES or fm.get("owner") is True or fm.get("unnamed")
            or str(fm.get("status") or "").lower() in ("archived", "dropped") or role_people.parse(name) is not None):
        return None
    return Thing(f.stem, name, full_name_join._names_of(fm), kind, True, [str(e) for e in fm.get("source_episodes") or () if e], fm)


def _line_thing(line) -> Thing | None:
    from api.services import role_people
    from api.services.id_utils import sanitize_id

    ident, kind = sanitize_id(line.name), str(line.type or "concept").lower()
    if (not ident or kind in _SKIP_TYPES or line.name.lower().startswith("unnamed") or line.title or line.held_against or line.correspondent
            or role_people.parse(line.name) is not None):
        return None
    return Thing(ident, line.name, [line.name, *[a for a in line.aliases or [] if str(a).strip()]], kind, False,
                 [e for e in line.episodes() if e.startswith("ep_")], {}, line)


def things(memory_path: Path) -> dict[str, Thing]:
    """Every page and held name that may be a side, by id. A held name whose id is a page's is that page's business."""
    from api.services import bank_index, pending_store

    files = bank_index.files(Path(memory_path), "entities")
    taken = {f.stem for f in files}
    out = {t.id: t for f in files if (t := _page_thing(f)) is not None}
    for line in pending_store.load(Path(memory_path)):
        if (t := _line_thing(line)) is not None and t.id not in taken:
            out[t.id] = t
    return out


def _thing(memory_path: Path, ident: str, name: str = "") -> Thing | None:
    """One side as it is now, without reading the rest."""
    from api.services import bank_index, pending_store

    f = bank_index.file(Path(memory_path), "entities", f"{ident}.md") if ident else None
    if f is not None:
        return _page_thing(f)
    line = pending_store.held_line(Path(memory_path), name) if name else None
    return _line_thing(line) if line is not None else None


class Names:
    """Every name of a run, indexed once: whose names could be forms of one name, and which held lines say a word."""

    def __init__(self, memory_path: Path, all_: dict[str, Thing]):
        self.memory_path, self.all = Path(memory_path), all_
        self._people = [t for t in all_.values() if t.person]
        self._keys: dict[tuple, set[str]] = {}
        self._said: dict[str, set[str]] | None = None
        self._near: dict[str, list[Thing]] = {}
        self._accounts = two_name_proofs.Accounts(all_.values())
        for t in all_.values():
            for key in self._of(t):
                self._keys.setdefault(key, set()).add(t.id)

    @staticmethod
    def _of(t: Thing) -> set[tuple]:
        keys: set[tuple] = set()
        for name in () if t.person else t.names[:1]:
            bare, words = _bare(name), _words(name)
            if not words:
                continue
            keys.add(("first letters", tuple(w[0] for w in bare)))
            keys.add(("initials", "".join(w[0] for w in words)))
            keys.add(("initials", "".join(w[0] for w in words if w not in given_names._SMALL)))
            if len("".join(words)) <= 6:
                keys.add(("initials", "".join(words)))
        return keys

    def near(self, t: Thing) -> list[Thing]:
        """Whoever's name could be a form of one of ``t``'s (`forms`), of a kind that fits."""
        if t.id not in self._near:
            pool = self._people if t.person else [self.all[i] for i in {i for k in self._of(t) for i in self._keys.get(k, ())}]
            self._near[t.id] = [o for o in pool if o.id != t.id and kinds_fit(t, o) and forms(t.names, o.names, person=t.person)]
        return self._near[t.id]

    def alone(self, a: Thing, b: Thing) -> bool:
        """Could nobody else be meant? A short form (a nickname, initials, one word) that fits a third name is no join on a
        fact; another record of the very same full name is no third."""
        for x, y in ((a, b), (b, a)):
            if len(_words(x.name)) > 1 and not _initials(x.name, y.name):
                continue
            if any(o.id not in (a.id, b.id) and text_fold.fold(o.name) != text_fold.fold(y.name) for o in self.near(x)):
                return False
        return True

    def with_account(self, t: Thing) -> list[Thing]:
        return [o for o in self._accounts.beside(t) if self.account(t, o)] if t.person else []

    def account(self, a: Thing, b: Thing) -> str:
        """The one personal account both hold as their own ("@kitmor9 on X"), or ""."""
        return self._accounts.shared(a, b, lambda x, y: bool(form(x, y, person=True)))

    def saying(self, words: list[str], skip: set[str]) -> dict[str, int]:
        """The held lines that say at least two of ``words``: the lexical index holds pages only."""
        if self._said is None:
            self._said = {}
            for t in self.all.values():
                if not t.page:
                    for w in _own_words(t, lines_of(self.memory_path, t), set()):
                        self._said.setdefault(w, set()).add(t.id)
        count: dict[str, int] = {}
        for w in words:
            for i in self._said.get(w, ()) if w not in skip else ():
                count[i] = count.get(i, 0) + 1
        return {i: n for i, n in count.items() if n >= 2}


def kinds_fit(a: Thing, b: Thing) -> bool:
    return a.type == b.type or (not a.person and not b.person and any({a.type, b.type} <= k for k in _KINDS))


@dataclass
class Kept:
    """What is on record as two, or belongs to another lane, read once for a run."""

    apart: set[tuple[str, str]]
    same_name: set[tuple[str, str]]
    doubted: set[str]

    @classmethod
    def load(cls, memory_path: Path) -> "Kept":
        from api.services import merge_rejections

        same_name = set(same_name_doubts.pairs(memory_path))
        return cls(merge_rejections.load_rejected(memory_path) | merge_rejections.load_split(memory_path),
                   same_name | set(same_name_doubts.joins(memory_path)), {i for pair in same_name for i in pair})


def may_be_one(memory_path: Path, a: Thing, b: Thing, kept: Kept | None = None) -> str:
    """"" when the pair may be looked at, else why never. Engine-free: the kinds, the person's word, the names."""
    from api.services import pending_store, typo_join, which_one_file

    if a.id == b.id or not (a.page or b.page):
        return "no_page"
    if not kinds_fit(a, b):
        return "kinds"
    if text_fold.fold(a.name) == text_fold.fold(b.name):
        return "same_title"          # `same_name_people`'s
    pair = tuple(sorted((a.id, b.id)))
    kept = kept or Kept.load(memory_path)
    if pair in kept.apart:
        return "kept_apart"
    if pair in kept.same_name:
        return "in_a_doubt"          # one name for two people: `same_name_tend`'s (a doubt of this step's own is what it reads)
    for held, other in ((a, b), (b, a)):
        if not held.page and (other.id in pending_store.apart_of(memory_path, held.name) or other.id in held.line.apart_pages()
                              or which_one_file.blocked(held.line, other.id)):
            return "kept_apart"
        if typo_join._removed_from(held.fm, other.names):
            return "alias_removed"
    if a.person:
        if given_names.apart(a.name, b.name, a.names, b.names):
            return "two_full_names"
        if kept.doubted & {a.id, b.id}:
            return "in_a_doubt"
    elif _inside(a.name, b.name):
        return "part"                # a part, a version, a product: `entity_relations` and `name_revisit` read those
    return ""


# --------------------------------------------------------------------------- finding


def _state_file(memory_path: Path) -> Path:
    from api.services import continuity_sessions

    return private_store.home("two_name_reads", f"{continuity_sessions.bank_file_id(Path(memory_path))}.json")


def _state(memory_path: Path) -> dict:
    try:
        data = json.loads(private_store.read_text(_state_file(memory_path)))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(memory_path: Path, data: dict) -> None:
    try:
        path = _state_file(memory_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        private_store.write_text(path, json.dumps(data, sort_keys=True))
    except OSError:
        pass


def _git(memory_path: Path, *args: str) -> str:
    out = subprocess.run(["git", "-C", str(memory_path), *args], capture_output=True, text=True, encoding="utf-8")
    return out.stdout.strip() if out.returncode == 0 else ""


def _touched(memory_path: Path, mark: str, all_: dict[str, Thing]) -> tuple[list[str], str]:
    """``(ids changed since the last run, the new mark)``. The first run starts from what the bank was a day ago, so it
    never reads a whole memory: what was there before is looked at when something new is said about it."""
    head = _git(memory_path, "rev-parse", "-q", "--verify", "HEAD")
    if not head:
        return [], ""
    if not mark or not _git(memory_path, "cat-file", "-t", mark):
        mark = _git(memory_path, "rev-list", "-1", "--before=24 hours ago", "HEAD") or _EMPTY_TREE
    names = _git(memory_path, "-c", "core.quotepath=off", "diff", "--name-only", "-z", mark, head, "--", "entities",
                 "pending_entities.jsonl")
    files = [n for n in names.split("\0") if n]
    ids = [Path(n).stem for n in files if n.startswith("entities/") and n.endswith(".md")]
    if "pending_entities.jsonl" in files:
        before = set(_git(memory_path, "show", f"{mark}:pending_entities.jsonl").splitlines())
        now = Path(memory_path) / "pending_entities.jsonl"
        for raw in now.read_text(encoding="utf-8").splitlines() if now.exists() else []:
            if raw.strip() and raw not in before:
                from api.services.id_utils import sanitize_id

                ids.append(sanitize_id(str(json.loads(raw).get("name") or "")))
    return [i for i in dict.fromkeys(ids) if i in all_], head


def lines_of(memory_path: Path, t: Thing) -> list[str]:
    from api.services import question_revisit, typo_join

    return question_revisit._page_lines(memory_path, t.id) if t.page else typo_join._held_texts(t.line)[:question_revisit.MAX_FACTS]


def _own_words(t: Thing, lines: list[str], skip: set[str]) -> list[str]:
    own = {w for n in t.names for w in _words(n)} | skip
    seen: list[str] = []
    for line in lines:
        for w in _words(line):
            if len(w) >= 4 and w not in own and w not in seen:
                seen.append(w)
    return seen[:40]


def offers(memory_path: Path, t: Thing, index: Names, reader, kept: Kept, speaker: str) -> list[Thing]:
    """What ``t`` could be another name of, best first: a form of its name, the same rare words, one conversation."""
    all_, skip = index.all, set(_words(speaker))
    words = _own_words(t, lines_of(memory_path, t), skip)
    score: dict[str, float] = {}
    if words and reader is not None:
        match = " OR ".join(f'"{w}"' for w in words)
        try:
            best: dict[int, float] = {}
            for table in ("ent", "clm"):
                for at, (i, _r) in enumerate(reader.ranked(table, match, 30)):
                    best[i] = min(best.get(i, 99.0), at)
            rows = sorted(best.items(), key=lambda kv: (kv[1], kv[0]))
            docs = reader.docs([i for i, _r in rows])
        except Exception as exc:  # noqa: BLE001 - a derived index only finds less
            logger.debug(f"Two names: the index did not answer ({type(exc).__name__})")
            rows, docs = [], {}
        for i, at in rows:
            if i in docs and docs[i].ref in all_:
                score[docs[i].ref] = 1.0 - at / 40
    mine = set(words)
    recent = set(t.episodes[-4:])
    for o in index.near(t):
        score[o.id] = score.get(o.id, 0.0) + 1.0
    for i, n in index.saying(sorted(mine), skip).items():
        score[i] = score.get(i, 0.0) + 0.2 * n
    for o in all_.values():
        if recent and not recent.isdisjoint(o.episodes):
            score[o.id] = score.get(o.id, 0.0) + 0.5
    out: list[Thing] = []
    for i, _s in sorted(score.items(), key=lambda kv: (-kv[1], kv[0])):
        if i != t.id and kinds_fit(t, all_[i]) and not may_be_one(memory_path, t, all_[i], kept):
            out.append(all_[i])
            if len(out) == CANDIDATES:
                break
    return out


def _speaker_line(speaker: str) -> str:
    named = " ".join(str(speaker or "").replace('"', "").split())
    return (f' The speaker, the person whose memory it is, appears in it as "{named}"; what someone is to the speaker is a '
            "fact about that someone like any other.") if named else ""


def screen_prompt(memory_path: Path, group: list[tuple[Thing, list[Thing]]], speaker: str) -> str:
    def said(t: Thing) -> str:
        return " / ".join(full_name_join._trim(x, LINE_CHARS) for x in lines_of(memory_path, t)[:3]) or "(nothing)"

    out = []
    for n, (t, others) in enumerate(group, 1):
        out.append(f'N{n}. "{t.name}" ({t.type}): {said(t)}')
        out += [f'   {chr(97 + i)}. "{o.name}" ({o.type}): {said(o)}' for i, o in enumerate(others)]
    return SCREEN_PROMPT.format(items="\n".join(out), speaker=_speaker_line(speaker))


def picked(parsed: object, group: list[tuple[Thing, list[Thing]]]) -> list[tuple[str, str]]:
    out = []
    for row in (parsed.get("pairs") or []) if isinstance(parsed, dict) else []:
        try:
            n = int(re.sub(r"\D", "", str(row["n"])))
            t, others = group[n - 1]
            other = others[ord(str(row["other"]).strip().lower()[0]) - 97]
        except (KeyError, ValueError, IndexError, TypeError):
            continue
        if n >= 1:
            out.append(tuple(sorted((t.id, other.id))))
    return list(dict.fromkeys(out))


# --------------------------------------------------------------------------- reading a doubt


def ordered(a: Thing, b: Thing) -> tuple[Thing, Thing]:
    """``(the name that would fold, the one that stays)``: the fuller name of a person or of initials stays, else the one
    more was said under; a name with no page always folds."""
    if a.page != b.page:
        return (b, a) if a.page else (a, b)

    def weight(t: Thing, o: Thing) -> tuple:
        full = len(_words(t.name)) if t.person or _initials(o.name, t.name) or _initials(t.name, o.name) else 0
        return full, len(t.episodes), str(o.fm.get("created") or ""), t.id

    return (a, b) if weight(a, b) <= weight(b, a) else (b, a)


def case_of(memory_path: Path, a: Thing, b: Thing, fm: dict | None = None, account: str = ""):
    """``(case, "")`` or ``(None, why it is not read)``: `question_revisit`'s own case, so its rules on whose words count,
    on a denial never cut for room and on a quote's place are the ones used here."""
    from api.services import name_revisit, question_revisit as qr

    why = may_be_one(memory_path, a, b)
    if why:
        return None, why
    # The one account both hold (`Names.account`) names neither against the other: written on both, it is the proof, not a doubt.
    a_names, b_names = (two_name_proofs.without(t.names, account) for t in (a, b))
    named = qr._distinguishing(a_names, b_names, a.name, b.name)
    if isinstance(named, str):
        return None, named
    sides = [qr.Side(t.id, t.name, names, lines_of(memory_path, t), t.episodes, dict(t.fm), t.names)
             for t, names in ((a, named[0]), (b, named[1]))]
    if not sides[0].texts or not sides[1].texts:
        return None, "nothing_to_read"
    episodes, why = qr._conversations(memory_path, dict(fm or {}), *sides)
    if why:
        return None, why
    turns, why = qr._turns_for(memory_path, episodes, *sides, cut=name_revisit.cut_ranges)   # a long turn: its sentences on them
    if why:
        return None, why
    return qr.Case("", sides[0], sides[1], turns, [], dict(fm or {})), ""


def _noun(a: Thing, b: Thing) -> str:
    return "person" if a.person and b.person else "thing"


def build_prompt(case, noun: str, speaker: str, *, skeptic: bool = False, account: str = "") -> str:
    def others(side) -> str:
        return ", ".join(f"“{n}”" for n in side.all_names if text_fold.fold(n) != text_fold.fold(side.name)) or "no other name"

    def shown(group: list) -> str:
        return "\n".join(f"[{t.n}] ({t.day or 'undated'}, {t.role}) {t.text}" for t in group) or "(none)"

    turns = (f"NAMING BOTH:\n{shown([t for t in case.turns if t.both])}\n\n"
             f"NAMING ONE:\n{shown([t for t in case.turns if not t.both])}")
    return (SKEPTIC if skeptic else PROMPT).format(
        noun=noun, speaker=_speaker_line(speaker), a=case.a.name.replace('"', ""), b=case.b.name.replace('"', ""),
        a_names=others(case.a), b_names=others(case.b), a_record="\n".join(f"- {t}" for t in case.a.texts),
        b_record="\n".join(f"- {t}" for t in case.b.texts), turns=turns, account=ACCOUNT.format(account=account) if account else "")


@dataclass
class Read:
    """``verdict`` one | two | cannot_tell | "" (nothing usable), on what the code found: ``by`` ``said`` (the person's words), ``heard`` (a named
    speaker's), ``fact``, ``account`` and/or ``beside`` (`two_name_proofs`)."""

    verdict: str = ""
    by: frozenset = frozenset()
    leaning: str = ""
    how: str = ""
    span: dict | None = None
    quote: str = ""
    here: str = ""
    there: str = ""
    account: str = ""
    first: str = ""
    then: str = ""
    known: tuple = ("", "")
    reason: str = ""
    model: str = ""


def _text(parsed: dict, key: str) -> str:
    value = " ".join(str(parsed.get(key) or "").split())
    return "" if value.lower() in ("null", "none") else value


#: How a reminder that follows a name begins; anything else ("said she bought gloves") does not read as one and is dropped.
_OPENS = frozenset("who whose whom which that where the your a an one".split())


def _clause(text: str) -> str:
    clause = text.strip(" ,.;?").replace(chr(0x2014), ",")     # an em dash: never in what Cicada says
    opens = clause.split(" ", 1)[0].lower() in _OPENS
    return clause if opens and " " in clause and len(clause) <= CLAUSE_CHARS else ""


def _tied(memory_path: Path, case, person: bool, speaker: str) -> bool:
    """Does anything said tie two names that are no forms of one name? One turn that names both, or for a thing a word few
    others share. People with neither could only be joined on a shared fact, which never joins them (`decide`)."""
    if any(t.both for t in case.turns):
        return True
    return not person and _specific(memory_path, case, " ".join(case.a.texts), " ".join(case.b.texts), speaker)


def _specific(memory_path: Path, case, here: str, there: str, speaker: str) -> bool:
    """Do the two lines share a word few other pages say? The names of either side and the speaker's never count, nor does a
    word on more than :data:`RARE_PAGES` pages beside the pair, the speaker's and the word's own page. Letters are compared
    in one alphabet, so a line in another one can still name the same town."""
    from api.services import search_index, typo_join

    skip = {w for n in (*case.a.all_names, *case.b.all_names, speaker or "") for w in _words(n)}

    def stems(line: str) -> dict[str, str]:
        return {w[:typo_join.STEM]: w for w in _words(line) if len(w) >= typo_join.MIN_KEY and w not in skip}

    mine, theirs = stems(here), stems(there)
    shared = mine.keys() & theirs.keys()
    if not shared:
        return False
    try:
        with search_index.Reader(Path(memory_path)) as reader:
            for key in shared:
                # A page's prose and its claims both: a fact only the claims keep is said all the same.
                hits = {i for table, limit in (("ent", RARE_PAGES + 12), ("clm", 200))
                        for i, _r in reader.ranked(table, f'"{key}"*', limit)}
                docs = reader.docs(sorted(hits)).values()
                others = [d for d in docs if d.ref not in (case.a.id, case.b.id)
                          and not any(w.startswith(key) for w in _words(str(d.meta.get("name") or d.ref)))
                          and text_fold.fold(str(d.meta.get("name") or "")) != text_fold.fold(speaker or "")]
                if len(others) <= RARE_PAGES:
                    return True
    except Exception as exc:  # noqa: BLE001 - what cannot be counted anchors nothing
        logger.debug(f"Two names: rare words not counted ({type(exc).__name__})")
    return False


def _beside(memory_path: Path, case, first: str, then: str) -> tuple[str, str, dict] | None:
    """The two passages, when each is in the same turn of the person's own, names one side only and has it and the speaker as
    the two there are; ``None`` when any sentence of the person's own names both (they may be two at one table)."""
    from api.services import question_revisit as qr

    one, two = (qr._quote_span(memory_path, case, q) if q else None for q in (first, then))
    if one is None or two is None or one[0] is not two[0] or not one[2]["kind"] == two[2]["kind"] == "user":
        return None
    a, b = case.a.names, case.b.names
    sides = [qr._hits(a, b, q[1]) for q in (one, two)]
    if sorted(sides) != [(False, True), (True, False)]:
        return None
    if not all(two_name_proofs.beside_the_speaker(q[1], a if s[0] else b) for q, s in zip((one, two), sides)):
        return None
    if any(qr._names_both(a, b, s) for t in case.turns if t.role in qr._OWN_WORDS for s in two_name_proofs.breaths(t.text)):
        return None
    return one[1], two[1], one[2]


def located(memory_path: Path, case, parsed: object, speaker: str = "", account: str = "") -> Read:
    from api.services import name_revisit, question_revisit as qr, same_name_people as snp

    if not isinstance(parsed, dict):
        return Read()
    verdict = str(parsed.get("verdict") or "").strip().lower().replace(" ", "_")
    if verdict not in ("one", "two", "cannot_tell"):
        return Read()
    leaning = str(parsed.get("leaning") or "").strip().lower()
    read = Read(verdict, leaning=leaning if leaning in ("one", "two") else "", how=_text(parsed, "how").lower(),
                known=(_clause(_text(parsed, "known_a")), _clause(_text(parsed, "known_b"))),
                reason=full_name_join._trim(parsed.get("reason"), 200), model=str(parsed.get("_model") or ""))
    if verdict == "cannot_tell":
        return read
    by = set()
    said = _text(parsed, "said")
    if len(re.sub(r"\W+", "", said)) >= MIN_QUOTE_CHARS and "…" not in said and "..." not in said:
        found = qr._quote_span(memory_path, case, said)
        if found is not None and qr._names_both(case.a.names, case.b.names, found[1]):
            # Somebody else's words (a named speaker's) can be wrong or a joke: they never carry a join alone (`decide`), and
            # count at all only as a plain statement about these two (`name_revisit.linked`: no question, doubt, negation).
            if found[2]["kind"] == "user":
                by.add("said")
            elif name_revisit.linked(found[1], case.a.names, case.b.names):
                by.add("heard")
            read.quote, read.span = found[1], found[2]
    here, there = _text(parsed, "here"), _text(parsed, "there")
    if verdict == "one" and here and there:
        own = [t for t in case.turns if t.role in qr._OWN_WORDS]
        a_texts = [*case.a.texts, *[t.text for t in own if qr._hits(case.a.names, case.b.names, t.text)[0]]]
        b_texts = [*case.b.texts, *[t.text for t in own if qr._hits(case.a.names, case.b.names, t.text)[1]]]
        if (snp._located(here, a_texts) and snp._located(there, b_texts) and snp._says(here, case.a.name)
                and snp._says(there, case.b.name) and _specific(memory_path, case, here, there, speaker)):
            by.add("fact")
            read.here, read.there = here, there
    if verdict == "one" and account:
        by.add("account")
        read.account = account
    if verdict == "one" and "said" not in by:
        found = _beside(memory_path, case, _text(parsed, "first"), _text(parsed, "then"))
        if found is not None:
            by.add("beside")
            read.first, read.then, read.span = found
    read.by = frozenset(by)
    if verdict == "one" and not by:
        read.verdict, read.leaning = "cannot_tell", "one"
    if verdict == "two" and "said" not in by:
        read.verdict, read.leaning = "cannot_tell", "two"
    return read


@dataclass
class Outcome:
    """``what``: join | apart | wait | unread. ``read`` the first read, ``quiet`` when nobody should be asked."""

    what: str
    read: Read
    calls: int = 1

    @property
    def quiet(self) -> bool:
        return self.what != "wait" or self.read.leaning == "two"


def decide(first: Read, second: Read | None, names_fit: str, alone: bool, person: bool, together: bool = False,
           clash: bool = False) -> str:
    """What two reads allow. Pure: the bar for a join is here and nowhere else. ``together``: a turn names both, so only
    words that present them as one can join them, never a shared fact (ruling 74 b, 65 c). ``clash``: each has an account of
    its own on one site, so only the person's own words join them."""
    if not first.verdict or (second is not None and not second.verdict):
        return "unread"
    if second is None or first.verdict != second.verdict or first.verdict == "cannot_tell":
        return "wait"
    if first.verdict == "two":
        return "apart"
    if "said" in first.by and "said" in second.by:
        return "join"
    if clash:
        return "wait"
    if "account" in first.by and "account" in second.by:
        return "join"                # one personal account, and names that fit (`two_name_proofs`)
    if person and names_fit and alone and "beside" in first.by and "beside" in second.by:
        return "join"                # "<Full Name> and I", then "<Short> and me", of one thing in one turn
    if names_fit and alone and "heard" in first.by and "heard" in second.by:
        return "join"                # a named speaker says it plainly and the names are forms of one name
    if together or not ("fact" in first.by and "fact" in second.by and alone):
        return "wait"
    if names_fit:
        return "join"
    return "join" if not person and first.how == second.how == "translation" else "wait"


async def assess(memory_path: Path, case, a: Thing, b: Thing, judge, *, speaker: str, alone: bool, account: str = "") -> Outcome:
    async def ask(skeptic: bool) -> Read:
        try:
            parsed = await judge(SYSTEM, build_prompt(case, _noun(a, b), speaker, skeptic=skeptic, account=account))
        except (asyncio.CancelledError, engine_errors.EngineError):
            raise
        except Exception as exc:  # noqa: BLE001 - a read that failed has read nothing
            logger.debug(f"Two names read failed: {type(exc).__name__}")
            return Read()
        return await asyncio.to_thread(located, memory_path, case, parsed, speaker, account)

    first = await ask(False)
    if first.verdict not in ("one", "two"):
        return Outcome(decide(first, None, "", alone, a.person), first)
    second = await ask(True)
    what = decide(first, second, forms(a.names, b.names, person=a.person), alone, a.person, any(t.both for t in case.turns),
                  a.person and two_name_proofs.clash(a, b))
    if what == "wait" and second.verdict and first.verdict != second.verdict:
        first.leaning = second.leaning if second.verdict == "cannot_tell" else ""
    return Outcome(what, first, 2)


# --------------------------------------------------------------------------- acting


def _guard(memory_path: Path, a: Thing, b: Thing) -> dict:
    from api.services import inbox_tend, pending_store

    guard = inbox_tend._guard(memory_path, a.id if a.page else "", b.id)
    if not a.page:
        store = pending_store.store_path(Path(memory_path))
        guard[store.relative_to(memory_path).as_posix()] = inbox_tend._hash(store)
    return guard


def digest(case, a: Thing, b: Thing, account: str = "") -> str:
    h = hashlib.sha256()
    for part in (a.id, b.id, account, json.dumps([a.names, b.names, case.a.texts, case.b.texts]),
                 json.dumps([(t.episode, t.text) for t in case.turns])):
        h.update(part.encode("utf-8", "replace") + b"\0")
    return h.hexdigest()[:20]


def open_item(memory_path: Path, a: str, b: str) -> Path | None:
    """The open question about these two, when it is one this step may settle."""
    from api.services import bank_index

    for f in bank_index.files(Path(memory_path), "inbox"):
        fm = f.frontmatter or {}
        if (str(fm.get("kind") or "") == "merge_suggestion" and str(fm.get("status") or "pending") == "pending"
                and {str(fm.get("entity_id") or ""), str(fm.get("merge_target_hint") or "")} == {a, b}):
            return Path(memory_path) / "inbox" / f"{f.stem}.md"
    return None


def question(a: Thing, b: Thing, known: tuple[str, str]) -> str:
    """"Is Sam, who sold you a kayak, the same person as Samira Haddad, the notary who prepared your deed?\""""
    def side(t: Thing, clause: str, last: bool) -> str:
        return f"{t.name}, {clause}{'' if last else ','}" if clause else t.name

    def ask(first: str, second: str) -> str:
        return f"Is {side(a, first, False)} the same {_noun(a, b)} as {side(b, second, True)}?"

    from api.services.inbox_wording import MAX_QUESTION

    # Too long for the card: the longer reminder goes, never the end of the sentence.
    tries = [known, (known[0], "") if len(known[0]) <= len(known[1]) else ("", known[1]), ("", "")]
    return next((q for k in tries if len(q := ask(*k)) <= MAX_QUESTION), ask("", ""))


def _refit(item: Path, a: Thing, b: Thing, known: tuple[str, str]) -> None:
    """An open question about these two, said as this step says it: what was said of each, the name that would fold first."""
    from api.services import markdown_parser

    parsed = markdown_parser.parse(item)
    fm = {**parsed.frontmatter, "entity_id": a.id, "entity_name": a.name, "merge_target_hint": b.id,
          "title": question(a, b, known), "uncertainty_type": f"Possible duplicate of {b.name}", "detected": DETECTED,
          "known_for": {a.id: known[0], b.id: known[1]}, **({"fold_page": True} if a.page else {})}
    markdown_parser.write(item, fm, parsed.body)


def _adoptable(item: Path, a: Thing, b: Thing) -> bool:
    """A question about two pages that this step may say or settle: not another lane's, put off, or taken back."""
    from api.services import markdown_parser

    fm = markdown_parser.parse(item).frontmatter
    return (str(fm.get("detected") or "") in (DETECTED, "person_duplicate") and a.page and b.page
            and not fm.get("sleep_settle") and not fm.get("remind_after"))


def write_question(memory_path: Path, a: Thing, b: Thing, known: tuple[str, str], today: date) -> Path:
    from api.services import bank_index, inbox_service, markdown_parser

    inbox = Path(memory_path) / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    path = inbox / f"inbox-{inbox_service.next_inbox_num(inbox):03d}.md"
    fm = {
        "kind": "merge_suggestion", "required_input": "merge", "status": "pending", "priority": 0.5,
        "entity_id": a.id, "entity_name": a.name, "title": question(a, b, known),
        "uncertainty_type": f"Possible duplicate of {b.name}", "suggested_classification": b.type,
        "suggested_confidence": 0.5, "created_date": today.isoformat(), "merge_target_hint": b.id,
        **({"fold_page": True} if a.page else {}), "detected": DETECTED, "known_for": {a.id: known[0], b.id: known[1]},
    }
    markdown_parser.write(path, fm, "Why this is asked: what you said about each does not settle whether they are one.")
    bank_index.invalidate(Path(memory_path))
    return path


def still_holds(memory_path: Path, d) -> bool:
    """Inside the settle: the two sides are still there and nothing has said they are two since."""
    from api.services import markdown_parser

    memory_path = Path(memory_path)
    try:
        fm = dict(markdown_parser.parse(memory_path / "inbox" / f"{d.item_id}.md").frontmatter)
    except Exception:  # noqa: BLE001
        return False
    a = _thing(memory_path, str(fm.get("entity_id") or ""), str(fm.get("entity_name") or ""))
    b = _thing(memory_path, str(fm.get("merge_target_hint") or ""))
    return a is not None and b is not None and not may_be_one(memory_path, a, b)


def _reason(outcome: Outcome) -> str:
    from api.services import episode_scrub

    read, limit = outcome.read, full_name_join.REASON_QUOTE_CHARS
    if read.by & {"said", "heard"}:
        text = f"{'You said it' if 'said' in read.by else 'It was said'}: “{full_name_join._trim(read.quote, limit)}”"
    elif "account" in read.by:
        text = f"Two names for one: both are {read.account}."
    elif "beside" in read.by:
        text = f"You said “{full_name_join._trim(read.first, limit)}” and “{full_name_join._trim(read.then, limit)}” of one person."
    else:
        text = (f"Two names for one: “{full_name_join._trim(read.here, limit)}” and "
                f"“{full_name_join._trim(read.there, limit)}” say the same thing.")
    return episode_scrub.scrub(text)[0]


async def _settle(memory_path: Path, settings, a: Thing, b: Thing, outcome: Outcome, guard: dict, today: date) -> str | None:
    """The join, or the "two", as one Sleep settle through the person's own resolver; the settled record's path."""
    from api.services import bank_index, inbox_tend

    item = open_item(memory_path, a.id, b.id)
    made = before = None
    if item is not None:
        if not _adoptable(item, a, b):
            return None
        before = item.read_bytes()
        _refit(item, a, b, outcome.read.known)
    else:
        item = made = write_question(memory_path, a, b, outcome.read.known, today)
    join = outcome.what == "join"
    read = outcome.read
    user = read.span if read.span and read.span.get("kind") == "user" else None
    decision = inbox_tend.Decision(
        item.stem, "merge_suggestion", RULE if join else APART,
        {"action": "merge", "merge_target": b.id} if join else {"action": "dismiss"},
        answer=f"Same as {b.name}" if join else f"Not {b.name}",
        quote={"episode": user["episode"], "quote": read.quote or read.first} if user else None, model=read.model or None,
        fingerprint=item.read_bytes(), guard=guard, reason=_reason(outcome), spans=[read.span] if read.span else [],
        why=read.reason)
    try:
        ok = await inbox_tend.apply(memory_path, settings, decision)
    except Exception as exc:  # noqa: BLE001 - one that will not settle never stops the others
        logger.info(f"Two names: not applied ({type(exc).__name__})")
        ok = False
    if not ok:
        if made is not None:
            made.unlink(missing_ok=True)
        elif item.exists():
            item.write_bytes(before)
    bank_index.invalidate(memory_path)
    return f"inbox/settled/{item.stem}.md" if ok else None


@dataclass
class Report:
    looked: int = 0
    held: int = 0
    read: int = 0
    joined: int = 0
    apart: int = 0
    asked: int = 0
    calls: int = 0
    skipped: dict[str, int] = field(default_factory=dict)

    def skip(self, why: str) -> None:
        self.skipped[why] = self.skipped.get(why, 0) + 1


async def _commit(memory_path: Path, paths: list[str]) -> None:
    from api.services import git_service

    message = git_service.build_commit_message(
        "Names that may be one", [f"{p}: updated (trigger: sleep/two-names)" for p in paths], authors=["cicada"])
    try:
        await asyncio.to_thread(git_service.commit_paths_sync, memory_path, message, paths)
    except Exception as exc:  # noqa: BLE001 - left for the next run's commit
        logger.warning(f"Two names commit failed: {type(exc).__name__}")


def switch_path() -> Path:
    from api.services.auth import cicada_home

    return cicada_home() / SWITCH


def on(settings=None) -> bool:
    """Is the step on, on this computer? Its own file (``api/scripts/two_names.py on|off``), read each time so off needs no
    restart, or ``CICADA_TWO_NAMES``."""
    if getattr(settings, "two_names", False):
        return True
    try:
        return switch_path().is_file()
    except OSError:
        return False


async def tend(memory_path: Path, settings, judge, screen, *, today: date | None = None, dry_run: bool = False,
               trace=None, ids: list[str] | None = None, still_on=lambda: True) -> Report:
    """One run. ``ids``: look at these instead of what changed (a dry run). ``dry_run`` writes and remembers nothing;
    ``trace(row)`` is handed each pair read, for a private report. ``still_on``: asked before each pair is read and before
    it is written, so turning the step off stops a run on its way; the pairs left wait."""
    from api.services import search_index, silence_close, same_name_tend

    memory_path, today, report = Path(memory_path), today or date.today(), Report()
    all_ = await asyncio.to_thread(things, memory_path)
    state = _state(memory_path)
    new, mark = (ids, "") if ids is not None else await asyncio.to_thread(_touched, memory_path, str(state.get("mark") or ""), all_)
    todo = [i for i in dict.fromkeys([*new, *(state.get("todo") or [])]) if i in all_]
    if not todo:
        if not dry_run and mark:
            _save_state(memory_path, {**state, "mark": mark, "todo": []})
        return report
    if await asyncio.to_thread(search_index.ensure_fresh, memory_path, wait=True, max_age_s=0) != "ready":
        report.skip("index_not_ready")       # the mark stays: the same names are looked at next time
        return report
    todo.sort(key=lambda i: (not all_[i].page, not all_[i].person))     # pages first: a held name is said again soon
    now, later = todo[:SCREEN], todo[SCREEN:]
    speaker = same_name_tend._speaker(memory_path) or ""
    kept = await asyncio.to_thread(Kept.load, memory_path)
    held = {p for p in same_name_doubts.names(memory_path) if p[0] in all_ and p[1] in all_}
    index = Names(memory_path, all_)

    def find() -> tuple[list[tuple[Thing, list[Thing]]], list[tuple[str, str]]]:
        rows, sure, seen = [], [], set(held)
        for i in todo:                       # one personal account on both: read with no screen
            for o in index.with_account(all_[i]):
                pair = tuple(sorted((i, o.id)))
                if pair not in seen and not may_be_one(memory_path, all_[i], o, kept):
                    seen.add(pair)
                    sure.append(pair)
        for i in todo:                       # a form of one name that fits nobody else is read with no screen
            for o in index.near(all_[i]):
                pair = tuple(sorted((i, o.id)))
                if (pair not in seen and (o.person or forms(all_[i].names, o.names, person=False) != "initials")
                        and index.alone(all_[i], o) and not may_be_one(memory_path, all_[i], o, kept)):
                    seen.add(pair)
                    sure.append(pair)
        with search_index.Reader(memory_path) as reader:
            for i in now:
                found = []
                for o in offers(memory_path, all_[i], index, reader, kept, speaker):
                    pair = tuple(sorted((i, o.id)))
                    if pair not in seen:
                        seen.add(pair)
                        found.append(o)
                if found:
                    rows.append((all_[i], found))
        return rows, sure

    groups, fresh = await asyncio.to_thread(find)
    report.looked = len(now)
    for at in range(0, len(groups), PER_CALL):
        group = groups[at:at + PER_CALL]
        report.calls += 1
        try:
            fresh += picked(await screen(SCREEN_SYSTEM, screen_prompt(memory_path, group, speaker)), group)
        except engine_errors.EngineError:
            raise
        except Exception as exc:  # noqa: BLE001 - names not screened tonight wait for their next change
            logger.debug(f"Two names screen failed: {type(exc).__name__}")
            report.skip("screen_failed")
    account = {p: index.account(all_[p[0]], all_[p[1]]) for p in [*fresh, *held]}
    fit = {p: forms(all_[p[0]].names, all_[p[1]].names, person=all_[p[0]].person) or ("account" if account[p] else "")
           for p in [*fresh, *held]}
    fresh = [p for p in dict.fromkeys(fresh) if p not in held]
    # Rows, each id a value of its own, so deleting a page finds and drops them (`forget_reach`).
    known = {(str(r.get("a")), str(r.get("b"))): r for r in state.get("reads") or [] if isinstance(r, dict)}
    touched = set(todo)
    waiting: list[tuple[Thing, Thing, Outcome]] = []
    paths: list[str] = []
    again: list[str] = []
    settled: set[str] = set()
    try:
        # A doubt something new was said about, then names that fit, then what only the small model thought of.
        for pair in [*[p for p in held if touched & set(p)],
                     *sorted(fresh, key=lambda p: (not fit[p], not (all_[p[0]].page and all_[p[1]].page)))]:
            if settled & set(pair):
                again += pair                # one of them is another page now: read against it next time
                continue
            if not still_on():
                report.skip("switched_off")
                again += pair
                continue
            a, b = ordered(all_[pair[0]], all_[pair[1]])
            case, why = await asyncio.to_thread(case_of, memory_path, a, b, None, account[pair])
            if case is None:
                report.skip(why)
                if why in ("kept_apart", "two_full_names", "kinds", "part") and not dry_run:
                    same_name_doubts.drop_names(memory_path, [pair])
                continue
            key, stamp = pair, digest(case, a, b, account[pair])
            before = known.get(key) or {}
            tries = int(before.get("t") or 0) if before.get("d") == stamp else 0
            if before.get("d") == stamp and (before.get("o") != "unread" or tries >= MAX_UNREAD_TRIES):
                report.skip("read_already")
                continue
            if not fit[pair] and pair not in held and not await asyncio.to_thread(_tied, memory_path, case, a.person, speaker):
                report.skip("nothing_ties_them")
                continue
            if report.read >= MAX_READS:
                report.skip("max_reads")
                again += pair
                continue
            guard = _guard(memory_path, a, b)
            alone = await asyncio.to_thread(index.alone, a, b)
            outcome = await assess(memory_path, case, a, b, judge, speaker=speaker, alone=alone, account=account[pair])
            report.read += 1
            report.calls += outcome.calls
            if not still_on():
                report.skip("switched_off")
                again += pair
                continue
            if trace is not None:
                trace({"a": a, "b": b, "outcome": outcome, "alone": alone, "form": fit[pair]})
            # What the memory keeps of it: people whose names fit, or a pair that reads like one or like nothing either way.
            # Anything else was only a guess.
            keep = pair in held or bool(fit[pair] and (a.person or outcome.read.leaning != "two")) or outcome.read.leaning == "one" or outcome.read.verdict == "one"
            if dry_run:
                continue
            known[key] = {"a": pair[0], "b": pair[1], "d": stamp, "o": outcome.what, "t": tries + 1}
            if outcome.what != "join" and not keep:
                continue
            if outcome.what in ("join", "apart"):
                done = await _settle(memory_path, settings, a, b, outcome, guard, today)
                if done is None:
                    report.skip("not_applied")
                    known[key]["o"] = "unread"
                    same_name_doubts.add_names(memory_path, [pair], today=today.isoformat())
                    continue
                same_name_doubts.drop_names(memory_path, [pair])
                if outcome.what == "join":
                    report.joined += 1
                    settled |= set(pair)
                else:
                    report.apart += 1
            elif outcome.what == "wait":
                report.held += same_name_doubts.add_names(memory_path, [pair], today=today.isoformat())
                same_name_doubts.lean(memory_path, *pair, leans=outcome.read.leaning)
                if not outcome.quiet and alone:
                    waiting.append((a, b, outcome))
        room = MAX_OPEN - _open_questions(memory_path)
        for a, b, outcome in waiting if still_on() else ():
            pair = tuple(sorted((a.id, b.id)))
            if (not (a.page and b.page) or settled & set(pair) or "asked" in same_name_doubts.names(memory_path).get(pair, {})
                    or silence_close.asked_and_quiet(memory_path, a.id, b.id)):
                continue
            item = open_item(memory_path, a.id, b.id)
            if item is not None:
                if _adoptable(item, a, b):
                    _refit(item, a, b, outcome.read.known)      # asked already, with nothing of what was said: said now
                    paths.append(f"inbox/{item.name}")
                    same_name_doubts.mark_name_asked(memory_path, *pair, today=today.isoformat())
                continue
            if report.asked >= min(MAX_QUESTIONS, room):
                report.skip("question_budget")
                break
            paths.append(f"inbox/{write_question(memory_path, a, b, outcome.read.known, today).name}")
            same_name_doubts.mark_name_asked(memory_path, *pair, today=today.isoformat())
            report.asked += 1
        if ids is None and not dry_run:
            state = {"mark": mark, "todo": list(dict.fromkeys([*again, *later]))[:MAX_TODO]}
    finally:
        if not dry_run:
            _save_state(memory_path, {**state, "reads": [known[k] for k in sorted(known)]})
            from api.services import git_service

            if paths or await asyncio.to_thread(git_service.dirty_paths_sync, memory_path, same_name_doubts.FILE):
                await _commit(memory_path, [*paths, same_name_doubts.FILE])
    return report


def _open_questions(memory_path: Path) -> int:
    from api.services import bank_index

    return sum(1 for f in bank_index.files(Path(memory_path), "inbox")
               if str((f.frontmatter or {}).get("detected") or "") == DETECTED
               and str((f.frontmatter or {}).get("status") or "pending") == "pending")


def has_work(memory_path: Path) -> bool:
    """Did the last run leave names over its cap (`question_steps`)? What tonight changes is not known before tonight."""
    from api.config import get_settings

    return on(get_settings()) and bool(_state(Path(memory_path)).get("todo"))


async def run_tail(memory_path: Path, settings, *, user_triggered: bool, judge=None, screen=None,
                   today: date | None = None) -> Report:
    """Sleep's tail step. A plan limit is a pause (the names wait), no engine means no look. Never raises."""
    from api.services import demo_guard, engine_select, entity_resolver, same_name_tend

    report, memory_path = Report(), Path(memory_path)
    try:
        if demo_guard.is_demo(memory_path) or not on(settings):
            return report
        if judge is None:
            strong, why = await same_name_tend.main_engine(settings, user_triggered=user_triggered)
            if strong is None:
                report.skip(why)
                return report
            small, _why = await engine_select.resolve_settings(settings, user_triggered=user_triggered)

            async def judge(system: str, prompt: str) -> object:
                return await full_name_join.ask_main(strong, system, prompt)

            async def screen(system: str, prompt: str) -> object:
                return await entity_resolver._same_name_ask(small, system, prompt)

        return await tend(memory_path, settings, judge, screen, today=today, still_on=lambda: on(settings))
    except (engine_errors.EngineThrottled, engine_errors.EngineExhausted, engine_errors.EngineOverage):
        report.skip("plan_limit")
    except Exception as exc:  # noqa: BLE001 - never fails a Sleep
        logger.warning(f"Two names stopped: {type(exc).__name__}")
        report.skip("error")
    return report
