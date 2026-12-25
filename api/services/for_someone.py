"""An export for someone else (G279, stage 3): what of a page may be handed over, and the file that hands it over.

**What goes.** Pages the person picks, each as lines: the paragraphs of its article and its facts, current ones, with
their day. Never a conversation, a history, a hidden number, Recently Deleted or a locked note.

**Whose words decide.** A line goes by itself only when it is the person's to give (:meth:`_Sources.may_go`):

- a fact, when the person said it: one of its quotes is in their own turn, or they wrote it here;
- anything else (a paragraph is written from several conversations), when *every* conversation behind it may go: the
  person's own with their AI apps, their notes, or a line that is theirs in a talk with other people.

What someone else said or wrote (a message, a meeting, a saved page, a file that isn't theirs) is ``others``; a line
with no conversation on record is ``unsourced``. Both stay out until the person ticks that line.

**What no tick moves** is ``never``, here or in a request: a password, card, ID or phone number; anything from a locked
note; and **a line that repeats a conversation** (`said_words`), whoever said it. A fact that is the person's own sentence
word for word is one: it says how they said it, and what goes to somebody else is only what is so. It is compared with the
conversations it rests on and the ones its page comes from; one with no record, or that a person or an agent wrote here
themselves, with every one (:meth:`_Held._among`). A line that rests on a conversation that is gone can't be compared with
it, so it stays too, and so does a line somebody sent in a file, being their words as they
wrote them. Nothing is reworded: the line stays whole, and is listed with why, where a secret is only counted.

**What was read is what goes.** Every line has an id made from its page and its words. The file is built again from the
memory from the ids the person left ticked; one that isn't there any more stops it, in words, so nothing the person
didn't see can go. A page that isn't picked is only ever a name.

**What was given** is kept outside the memory (`given_away`): to whom, when, which pages and which conversations stood
behind them, by id. Cicada can't reach a copy that was handed over, so a later delete says so.

No model, no network. The memory is only read. Logs carry counts."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from loguru import logger

from api.services import from_someone, private_store, said_words, sealed_export, sealed_memory
from api.services.memory_file import CONTENTS, FOR_SOMEONE, OPEN_PART, SUFFIX, FileRefused

PAGES = "pages.json"
GO, OTHERS, UNSOURCED, NEVER = "go", "others", "unsourced", "never"
SAID, RECEIVED, GONE, LOCKED = "said", "received", "gone", "locked"
TEXT, FACT = "text", "fact"
MOST_PAGES = 60
#: Lines of one page. The longest pages hold thousands of facts nobody could read through; what is over is counted.
MOST_LINES = 600
_SECTIONS = {"summary": TEXT, "article": TEXT, "key_facts": FACT}
_WIKILINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
_LINK = re.compile(r"!?\[([^\]]*)\]\([^)\s]*(?:\s+\"[^\"]*\")?\)")

CHANGED = "Something in these pages changed since you looked. Look again, then export."
NOTHING = "Tick at least one line to give."
NO_NAME = "Say who it is for."
UNCHECKED = "These pages couldn't be compared with your conversations, so nothing was exported. Try again."


@dataclass
class Line:
    page: str
    kind: str
    text: str
    state: str
    date: str | None = None
    why: str | None = None                # for `never`: said, received, gone, locked, or a secret's kind
    claim: object | None = None
    episodes: tuple[str, ...] = ()

    @property
    def id(self) -> str:
        return hashlib.sha256("\0".join((self.page, self.kind, self.text)).encode()).hexdigest()[:16]

    def shown(self) -> dict:
        """What the person reads before they give it: everything the file would say of this line. One that never goes is
        told by its kind; its words are shown when they are no secret, so the person sees what stays."""
        if self.state == NEVER and self.why not in (SAID, RECEIVED, GONE):
            return {"id": "", "kind": self.kind, "text": "", "date": None, "state": NEVER, "why": self.why}
        return {"id": self.id, "kind": self.kind, "text": self.text, "date": self.date, "state": self.state,
                "why": self.why}


@dataclass
class _Episode:
    exists: bool = False
    locked: bool = False
    mine: bool = False                     # a talk between the person and their AI apps, or their own note
    invite: bool = False                   # a calendar event: no turn says whose words it holds
    received: bool = False                 # what somebody sent in a file of theirs
    body: str = ""


@dataclass
class _Sources:
    """The conversations behind the lines, each read once."""
    bank: Path
    held: dict[str, _Episode] = field(default_factory=dict)

    def of(self, eid: str) -> _Episode:
        if eid not in self.held:
            self.held[eid] = self._read(eid)
        return self.held[eid]

    def _read(self, eid: str) -> _Episode:
        from api.services import bank_index, evidence, notes_sync

        if not evidence.is_episode_id(eid):
            return _Episode()
        if notes_sync.was_locked(self.bank, eid):
            return _Episode(locked=True)
        held = bank_index.file(self.bank, "episodes", f"{eid}.md")
        body = held.body() if held is not None else None
        if not body:
            return _Episode()
        fm = held.frontmatter or {}
        invite = any("calendar" in str(fm.get(k) or "") for k in ("origin", "source"))
        return _Episode(exists=True, mine=not invite and self._mine(fm, body), invite=invite, body=body,
                        received=fm.get("source") == from_someone.SOURCE)

    @staticmethod
    def _mine(fm: dict, body: str) -> bool:
        """Is nobody else's word in it? A text an importer filed as not the person's (`evidence_kind: assistant`: a page
        of a shared notebook, a file by someone else) says whose it isn't, never whose it is, so it isn't theirs."""
        from api.services import authorship, evidence

        if fm.get("correspondent") or fm.get("deleted") or authorship.is_saved(fm) \
                or str(fm.get("evidence_kind") or "") == "assistant":
            return False
        roles = {t.role for t in evidence.turns(body, override=authorship.of(fm), gaps=evidence.gap_ranges(fm, body))
                 if body[t.start:t.end].strip()} - {evidence.GAP_KIND}
        return bool(roles) and roles <= {"user", "assistant"}

    def said(self, ev) -> bool:
        """Does this evidence stand in the person's own turn, as the conversation's record says today?"""
        from api.services import evidence

        episode = self.of(ev.episode)
        return (ev.kind == "user" and ev.is_span() and episode.exists and not episode.invite
                and evidence.whose_now(self.bank, ev) == "user")

    def stays(self, rows: list) -> str | None:
        """Why a line these rows stand behind goes to nobody, ticked or not: a locked note's words, a line somebody sent
        (it is their words as they wrote them), or a conversation that is gone, which it can't be compared with."""
        from api.services import evidence

        behind = [(ev.episode, self.of(ev.episode)) for ev in rows]
        if any(e.locked for _eid, e in behind):
            return LOCKED
        if any(e.received for _eid, e in behind):
            return RECEIVED
        return GONE if any(evidence.is_episode_id(eid) and not e.exists for eid, e in behind) else None

    def may_go(self, rows: list, *, one_is_enough: bool) -> str:
        """``go``, ``others`` or ``unsourced`` for a line these rows stand behind."""
        if not rows:
            return UNSOURCED
        mine = [self.said(ev) for ev in rows]
        if one_is_enough and any(mine):
            return GO
        states = [GO if own else self._behind(ev) for own, ev in zip(mine, rows)]
        return next((s for s in (OTHERS, UNSOURCED) if s in states), GO)

    def _behind(self, ev) -> str:
        from api.services import evidence

        episode = self.of(ev.episode)
        # What the person pasted into their own message is somebody else's until they say otherwise.
        if ev.kind in ("speaker", "page", "media") or evidence.whose_now(self.bank, ev) == evidence.PASTED:
            return OTHERS
        if not episode.exists:
            return UNSOURCED
        return GO if episode.mine else OTHERS


class _Secrets:
    """What never leaves in a file for someone else: read as the copy to keep reads the memory (`export_copy`), so a
    password said in one conversation is found on a page that only repeats it."""

    def __init__(self, root: Path, name: str, bank: Path):
        from api.services import bank_registry, export_copy

        self.bank = bank
        try:
            self.copy = export_copy.plan(bank_registry.export_files(root, name)[0])
        except (export_copy.CopyError, OSError):
            raise FileRefused(export_copy.FAILED, "unchecked", 500) from None

    def kind(self, text: str, claim=None, episodes=()) -> str | None:
        from api.services import export_copy, phone_numbers, sensitive_text

        if phone_numbers.has_token(text) or phone_numbers.redact(text, self.bank) != text \
                or (claim is not None and phone_numbers.is_number_claim(claim)):
            return "number"
        for value in self.copy.index.of(text):
            if sensitive_text.holds(text, value):
                return export_copy._kind(self.copy.everywhere[value].mark)   # noqa: SLF001
        for where in episodes:
            for value, mark in (self.copy.nearby.get(where) or {}).items():
                if sensitive_text.holds(text, value):
                    return export_copy._kind(mark)   # noqa: SLF001
        hit = next(iter(sensitive_text.find(text, harness=True)), None)
        if hit is not None:
            return hit.kind
        if claim is not None and sensitive_text.key_names_a_secret(str(getattr(claim, "predicate", "") or "")):
            return sensitive_text.PASSWORD
        return None


def _plain(text: str, names: dict[str, str]) -> str:
    """A line as words: a link to a page is that page's name, a link to the web its title."""
    text = _WIKILINK.sub(lambda m: (m.group(2) or names.get(m.group(1).strip()) or m.group(1)).strip(), text)
    return "\n".join(" ".join(row.split()) for row in _LINK.sub(r"\1", text).splitlines() if row.strip())


def _known(body: str) -> str:
    """``body`` with every heading Cicada doesn't write itself read as the article's, so what the person wrote under one
    of their own is a line they are asked about, never something left out unsaid."""
    from api.services.section_provenance import TITLES

    def heading(m: re.Match[str]) -> str:
        return m.group(0) if m.group(1).strip() in TITLES.values() else "## Article"

    return "## Article\n" + re.sub(r"(?m)^##\s+(.+?)\s*$", heading, body)


def _day(value) -> str | None:
    found = re.match(r"\d{4}-\d{2}-\d{2}", str(value or ""))
    return found.group(0) if found else None


def _said_day(episodes) -> str | None:
    from api.services import episode_ids

    days = [str(p[0]) for e in episodes if (p := episode_ids.parse_episode_id(e)) is not None]
    return _day(max(days, default=None))


@dataclass
class _Draft:
    """A line as its page has it, before anyone asked whether it may go."""
    kind: str
    text: str
    rows: list
    claim: object | None = None
    date: str | None = None
    human: bool = False
    by_hand: bool = False                  # written here by the person or an agent, not by Sleep


@dataclass
class _Page:
    name: str
    drafts: list[_Draft]
    behind: set[str]                       # every conversation the page comes from
    received: bool = False                 # it came in somebody's file


def _read_page(bank: Path, page: str, names: dict[str, str]) -> _Page:
    from api.services import evidence, markdown_parser, page_relevance, section_provenance
    from api.services.claim_reads import page_claims
    from api.services.claim_reconciler import is_human
    from api.services.claims import Evidence, is_current, is_mark, is_record

    path = bank / "entities" / f"{page}.md"
    doc = markdown_parser.parse(path, ledger=False, facts=True)
    matched = section_provenance.matched(doc.frontmatter, doc.body)
    out = []
    for section, items in section_provenance.scan(_known(doc.body)).items():
        for item in items if section in _SECTIONS else ():
            record = matched.get(section, {}).get(item.key)
            out.append(_Draft(_SECTIONS[section], _plain(item.text, names), list(record[1]) if record else []))
    claims = [c for c in page_claims(path) or [] if is_current(c) and not is_record(c) and not is_mark(c)]
    claims.sort(key=lambda c: str(c.valid_from or c.recorded_at or ""), reverse=True)
    for claim in claims:
        rows = list(claim.evidence or [])
        cited = {ev.episode for ev in rows}
        rows += [Evidence(episode=e) for e in claim.source_episodes or [] if e and e not in cited]
        out.append(_Draft(FACT, _plain(page_relevance.said(claim, names), names), [ev for ev in rows if ev.episode], claim,
                          _day(claim.valid_from), is_human(claim),
                          is_human(claim) or claim.origin == "mcp" or bool(claim.session_id)))
    behind = {str(e) for e in (doc.frontmatter or {}).get("source_episodes") or []}
    behind |= {ev.episode for rows in matched.values() for record in rows.values() for ev in record[1]}
    for claim in page_claims(path) or []:            # the ones that stopped being true too
        behind |= {*(claim.source_episodes or []), *(ev.episode for ev in claim.evidence or [])}
    return _Page(names.get(page, page), [d for d in out if d.text], {e for e in behind if evidence.is_episode_id(e)},
                 bool((doc.frontmatter or {}).get("received")))


@dataclass
class _Held:
    """The picked pages as they are now, and everything their lines are asked against."""
    bank: Path
    names: dict[str, str]
    pages: dict[str, _Page]
    sources: _Sources
    secrets: _Secrets
    repeats: said_words.Repeats

    def name_stays(self, page: str) -> bool:
        """A page named after a secret, or in a conversation's words, can't be given at all."""
        held = self.pages[page]
        return self.secrets.kind(held.name) is not None or self.repeats.name(held.name, held.behind or None)

    @staticmethod
    def _among(line: _Draft, page: _Page) -> set[str] | None:
        """The conversations a line is compared with. Six ordinary words are somewhere in any large memory, so a line Sleep
        wrote is held to the conversations it was written from. Another conversation's words get in by hand:
        an agent looks one up word for word and writes it down as a fact or on the page, or the person pastes it. A fact
        says who wrote it; an edited line of a page keeps no record (`page_edits`). Those are compared with every one."""
        from api.services import evidence

        cited = {ev.episode for ev in line.rows if evidence.is_episode_id(ev.episode)}
        return None if line.by_hand or not cited else cited | page.behind

    def _why(self, line: _Draft, page: _Page, episodes: tuple[str, ...]) -> str | None:
        """Why a line never goes, or None."""
        # The value of a fact is read too: a number may stand only there.
        said = f"{line.text}\n{line.claim.predicate}: {line.claim.object}" if line.claim is not None else line.text
        stays = self.sources.stays(line.rows)
        # A secret is said before what may be shown.
        return (stays if stays == LOCKED else None) or self.secrets.kind(said, line.claim, episodes) or stays \
            or (RECEIVED if page.received and not line.rows else None) \
            or (SAID if self.repeats.line(line.text, self._among(line, page)) else None)

    def lines(self, page: str) -> tuple[list[Line], int]:
        """One page's lines, and how many more it has than anybody could read."""
        from api.services import fact_policy

        held = self.pages[page]
        named = (self.secrets.kind(held.name) or SAID) if self.name_stays(page) else None
        out: list[Line] = []
        told: dict[str, list[str]] = {}
        more = 0
        for d in held.drafts:
            if len(out) >= MOST_LINES:
                more += 1
                continue
            episodes = tuple(dict.fromkeys(ev.episode for ev in d.rows if ev.episode))
            why = self._why(d, held, episodes) or named
            state = NEVER if why else GO if d.human else self.sources.may_go(d.rows, one_is_enough=d.claim is not None)
            # A fact a line of the page already says is given once.
            if d.claim is not None and fact_policy.covered(d.text, told.get(state, [])):
                continue
            if d.claim is None:
                told.setdefault(state, []).append(d.text)
            out.append(Line(page, d.kind, d.text, state, d.date or _said_day(episodes), why, d.claim, episodes))
        unique = {line.id: line for line in reversed(out)}
        return [line for line in out if unique.pop(line.id, None) is not None], more


def _project_pages(bank: Path, project: str) -> list[tuple[str, bool]]:
    """``(page, ticked)``: the project, the projects inside it, and the pages in it. People, saves, files and what an
    agent only proposed start unticked."""
    from api.services import project_timeline

    built = project_timeline.build(bank, project, tz_name=None)
    if built is None:                             # merged away or put aside
        return [(project, True)]
    reader = project_timeline._Bank(bank, None)   # noqa: SLF001 - its one reading of a project's tree
    tree = project_timeline._tree(reader, built.project.id)[0]   # noqa: SLF001
    out = [(p, True) for p in dict.fromkeys([built.project.id, *tree])]
    for row in built.pages:
        if (bank / "entities" / f"{row.id}.md").is_file():
            out.append((row.id, row.type not in ("person", "media") and row.tie != "proposed"
                        and row.group not in ("files", "saves")))
    return list(dict.fromkeys(out))


def _held(root: Path, name: str, bank: Path, pages: list[str]) -> _Held:
    from api.services import page_relevance

    names = page_relevance.page_names(bank)
    read = {page: _read_page(bank, page, names) for page in pages}
    repeats = said_words.Repeats({d.text for p in read.values() for d in p.drafts}, {p.name for p in read.values()})
    try:
        for path in private_store.paths(private_store.folder(bank)):
            repeats.read(path.stem, private_store.read_text(path, errors="replace"))
    except OSError:
        raise FileRefused(UNCHECKED, "unchecked", 500) from None
    return _Held(bank, names, read, _Sources(bank), _Secrets(root, name, bank), repeats)


def _check(bank: Path, pages: list[str]) -> list[str]:
    wanted = list(dict.fromkeys(pages))
    if not wanted or len(wanted) > MOST_PAGES:
        raise FileRefused(f"Pick between 1 and {MOST_PAGES} pages.", "pages", 400)
    for page in wanted:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}", page) or not (bank / "entities" / f"{page}.md").is_file():
            raise FileRefused(CHANGED, "changed")
    return wanted


@private_store.raw("asks which conversations a page's lines stand on, for the person to see before they give it")
def look(root: Path, name: str, pages: list[str]) -> dict:
    """What each page would give, line by line, for the person to read and tick. A project brings its pages
    (:func:`_project_pages`); any other page picked is ticked, a person too. Nothing is written.
    ``{title, pages: [{id, name, type, ticked, nameStays, more, lines: [...]}], morePages, password}``."""
    from api.services import bank_registry

    bank = Path(bank_registry.bank_dir(root, name))
    ticked: dict[str, bool] = {}
    for page in _check(bank, pages):
        inside = _project_pages(bank, page) if _type(bank, page) == "project" else [(page, True)]
        for found, tick in inside:
            ticked[found] = tick or ticked.get(found, False)
    over = max(0, len(ticked) - MOST_PAGES)
    ticked = dict(list(ticked.items())[:MOST_PAGES])
    held = _held(root, name, bank, _check(bank, list(ticked)))
    out = []
    for page, read in held.pages.items():
        lines, more = held.lines(page)
        out.append({"id": page, "name": read.name, "type": _type(bank, page), "ticked": ticked[page],
                    "nameStays": held.name_stays(page), "more": more, "lines": [line.shown() for line in lines]})
    return {"title": out[0]["name"], "pages": out, "morePages": over, "password": password()}


def _type(bank: Path, page: str) -> str:
    from api.services import bank_index

    held = bank_index.file(bank, "entities", f"{page}.md")
    return str((held.frontmatter or {}).get("type") or "concept") if held is not None else "concept"


@lru_cache(maxsize=1)
def _words() -> tuple[str, ...]:
    from api.services import sensitive_text

    words = (sensitive_text._BIP39_DIR / sensitive_text._BIP39_FILES[0]).read_text(encoding="utf-8").split()   # noqa: SLF001
    return tuple(w for w in words if w.isascii() and 4 <= len(w) <= 6)


def password() -> str:
    """Words a person can say over the phone. Each guess at one costs a second (`sealed_memory`)."""
    return "-".join(secrets.choice(_words()) for _ in range(5))


@lru_cache(maxsize=1)
def _ties() -> frozenset[str]:
    from api.services import predicates

    return frozenset(str(p) for p in predicates._load_seed_map().get("canonical") or [])   # noqa: SLF001


def tie(raw: str) -> str:
    """One of Cicada's own words for how two pages are tied, whatever the memory, or somebody's file, calls it."""
    slug = re.sub(r"[\s_]+", "-", raw.strip().casefold())
    return slug if slug in _ties() else "relates-to"


def _given(line: Line, places: dict[str, str]) -> dict:
    """One line as the file says it: what was read, and the page of this file it ties to. ``places``: a page to its place
    in the file, because an id may be an older name. A tie goes by one of Cicada's own words for it."""
    out = {"kind": line.kind, "text": line.text, "date": line.date}
    claim = line.claim
    if claim is not None and claim.predicate and claim.object_kind == "node" and claim.object in places \
            and claim.object != line.page:
        out["link"] = {"predicate": tie(claim.predicate), "page": places[claim.object]}
    return {k: v for k, v in out.items() if v is not None}


@private_store.raw("writes the lines the person ticked, and nothing else, to a file for someone else")
def make(root: Path, name: str, to: str, picks: dict[str, list[str]], secret: str | None, *,
         of: list[str] | None = None, now: datetime | None = None) -> Path:
    """The file, in ``$CICADA_HOME/exports/`` for the length of the response. ``picks``: page to the ids of its lines, in
    no order. ``of``: the pages :func:`look` was asked about. The file is named after them and they come first, and a
    later file of the same ones carries the same ``share``, whatever is ticked in either."""
    from api.services import bank_registry, demo_guard, given_away, owner_identity
    from api.version import __version__

    now = now or datetime.now(timezone.utc)
    to = " ".join(str(to or "").split())[:80]
    if not to:
        raise FileRefused(NO_NAME, "no_name", 400)
    if secret is not None:
        secret = sealed_export.clean_password(secret)
    bank = Path(bank_registry.bank_dir(root, name))
    if demo_guard.is_demo(bank):
        raise FileRefused("The demo memory is on every Mac already.", "demo")
    wanted = {page: set(ids) for page, ids in picks.items() if ids}
    if not wanted:
        raise FileRefused(NOTHING, "nothing", 400)
    chosen: dict[str, list[Line]] = {}
    held = _held(root, name, bank, _check(bank, list(wanted)))
    for page in held.pages:
        lines = {line.id: line for line in held.lines(page)[0]}
        if any(i not in lines or lines[i].state == NEVER for i in wanted[page]):
            raise FileRefused(CHANGED, "changed")
        chosen[page] = [line for i, line in lines.items() if i in wanted[page]]
    first = [p for p in of or () if p in chosen]
    chosen = {p: chosen[p] for p in (*first, *sorted(chosen.keys() - set(first), key=lambda p: (_type(bank, p) != "project", p)))}
    same = sorted(set(of)) if of else [next(iter(chosen))]
    places = {page: f"p{n}" for n, page in enumerate(chosen)}
    pages = [{"id": places[page], "name": held.pages[page].name, "type": _type(bank, page),
              "lines": [_given(line, places) for line in lines]} for page, lines in chosen.items()]
    body = json.dumps({"pages": pages}, ensure_ascii=False).encode("utf-8")
    contents = {"format": sealed_memory.FORMAT, "for": FOR_SOMEONE, "cicada": __version__,
                "made": now.isoformat(timespec="seconds"), "title": pages[0]["name"],
                # The same for every file of these pages, so a newer one can be told from another; it says nothing else.
                "share": hashlib.sha256(json.dumps([bank_registry.bank_id(root, name), same]).encode()).hexdigest()[:32],
                "from": {"name": owner_identity.owner_name(bank) or ""},
                "pages": len(pages), "lines": sum(len(p["lines"]) for p in pages),
                "parts": {PAGES: {"size": len(body), "sha256": hashlib.sha256(body).hexdigest()}}}
    header = {"cicada_memory": sealed_memory.FORMAT, "for": FOR_SOMEONE, "cicada": __version__,
              "made": now.date().isoformat()}

    def write(out) -> None:
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr(PAGES, body)
            zf.writestr(CONTENTS, json.dumps(contents, ensure_ascii=False))

    out = bank_registry.export_path(root, name, private_store.home("exports"), now=now, ending=SUFFIX)
    if secret is not None:
        sealed_export.seal(write, out, secret,
                           program=(str(Path(sealed_memory.__file__).resolve()), "seal", str(out), json.dumps(header)))
    else:
        _open_file(out, header, write)
    try:
        given_away.add(bank, to, list(chosen), sorted({e for ls in chosen.values() for line in ls for e in line.episodes}),
                       now=now)
    except OSError:
        private_store.unlink(out, missing_ok=True)
        raise FileRefused("What you give couldn't be written down, so nothing was exported. Try again.", "failed",
                          500) from None
    logger.info(f"memory file: made for someone else, {contents['pages']} pages, {contents['lines']} lines")
    return out


def _open_file(out: Path, header: dict, write) -> None:
    """The file with no password: the same two layers, the inner one as it is."""
    try:
        with private_store.open_write(out, exclusive=True) as raw, zipfile.ZipFile(raw, "w", zipfile.ZIP_STORED) as zf:
            zf.writestr(sealed_memory.HEADER, json.dumps(header))
            with zf.open(zipfile.ZipInfo(OPEN_PART), "w") as fh:
                write(fh)
    except BaseException:
        private_store.unlink(out, missing_ok=True)
        raise
