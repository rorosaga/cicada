"""A relationship the person said took another's place closes the one it replaced (G289, 2026-12-21).

"It keeps its data in SQLite now", weeks after "stores its data in Postgres", left both current: the new line is worded
with another predicate, or its predicate may hold several things at once (a second job never ends the first, owner
2026-10-14), so Stage 3 never compares them. Only words that name the ending ("dropped", "left") closed anything.

**What starts it: the words, read where they were said.** Stage 1 adds ``replaces`` to a relationship or a value when the
words say things changed ("now", "these days", "since this week", "lo lleva ... desde"), in any language: what it took
the place of, by name or by the part it plays. A line without it is never looked at here, so a second job, place or tool
that is only mentioned can close nothing. No list of words, no list of predicates.

**Every answer must be yes; one no keeps.** For each such line, one call to Sleep's small judge shows the open, older lines
that share one of its two ends (`candidates`) and asks which of them it took the place of; each one it names is then put
to the judge alone, with the words behind both, against the ways both can be true (one more, another part, for a while,
only planned); and a yes is asked once more from the other
side: read alone, as worded, is the old line false today? A new role does not end working there, nor a new address living
in that city. A failed or unclear answer keeps the old line.

**Rails the judge cannot talk its way past** (`_may_end`, checked again by Stage 3 when it closes): the new line rests on
located words; an assistant's or another speaker's words never close what the person's own words say
(`inbox_tend.may_close`), nor a line the person wrote or picked; nothing true for life, no event, no line said later than
the change or in the same conversation, no other observer's or context's line.

**Undoable.** Closing is `valid_to` and `superseded_by`; nothing is deleted. Each closed line leaves a record under
"Settled by Sleep" (``inbox/settled/chg-NNN.md``: ids, the two sentences and a span, never a copy of the person's words), and its Undo reopens the line
and marks it picked, so Sleep never closes it again.

**Cost:** nothing unless a line says something changed; then one call, plus one or two per line it names, at most `MAX_ASKS` and
`MAX_CHECKS` a batch. Never at capture.
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Callable, Iterable

from loguru import logger

from api.services import claim_reconciler as reconciler
from api.services import side_by_side
from api.services.claims import Claim, is_event, is_record, is_value_claim, same_value_attribute
from api.services.id_utils import sanitize_id
from api.services.value_alignment import MAX_LINE_CHARS, MAX_WORDS_CHARS

RULE = "replaced"
RECORD_PREFIX = "chg-"
SETTLED_DIR = "settled"
REASON = "You said this changed, and the new fact took its place."
TRIGGER = "sleep/replaced"
MAX_ASKS = 24
MAX_CHECKS = 40
#: Older lines shown for one change: the likeliest first (`_rank`), so a page of thousands costs one call of this many.
MAX_LINES = 30
MAX_NOTE_CHARS = 80

PROMPT = """One person's memory holds facts said at different times. A later conversation said that something changed.

LATER: {new}
   the words: "{new_words}"
   read as taking the place of: {replaces}

EARLIER LINES:
{lines}

Which EARLIER lines did LATER take the place of, so that they stopped being so? A line counts when it says who or what \
played that same part before for the same thing (where it is kept, who leads it, where they meet), however it is worded \
and in whatever language. A second reader checks every line you give. Most lines are about something else; often none \
counts.

Reply with JSON only: {{"replaced": [<line numbers>]}}"""

CHECK = """One person's memory holds two facts, said at different times.

EARLIER: {old}
{old_words}LATER: {new}
   the words: "{new_words}"

Do the LATER words say that things changed, so that EARLIER is no longer so because LATER took its place? That needs both:
- the two play the same part for the same thing: where it is kept, what runs it, who leads it, where someone works or meets;
- the words say or plainly mean it is now this instead of what it was.
Or can EARLIER still be true beside LATER: one more job, home, place, tool, person or activity; another part, purpose or \
day; for a while, for one occasion or standing in for someone; only planned, tried or wondered about? "Now" alone can start \
something new without ending anything. When unsure, EARLIER is still true.
Judge EARLIER exactly as its line is worded, not the rest of its words or what else was so then. A change inside something \
leaves the wider fact true: a new role, team or title at an employer does not end working there, a new course does not end \
being at that school or when it starts, a new address does not end living in that city or country. The two names may be \
written differently and be the same person, company or place.

Reply with JSON only: {{"why": "<the part each plays, and whether EARLIER as worded is false today>", "no_longer_so": true or false}}"""


LAST = """Someone said a sentence once, and later said something else.

THE SENTENCE: {old}
LATER, their words: "{new_words}"
   noted as: {new}

Read THE SENTENCE alone, exactly as worded, as a statement about today. First name the one thing it states and what kind of \
thing that is (a city, a street, an employer, a role, a tool, a person, how far along something is). Then what the LATER words put \
in its place, and its kind. A street does not take a city's place, nor a role an employer's, nor a \
subject the place of how far along a thing is: one can change inside the other.
- "false": the LATER words put another thing of the same kind in its place, so the sentence is untrue today;
- "true": they change or add something the sentence does not state (a role, a team, a subject, an address, a detail), and \
what it states can go on;
- "unclear": they do not settle it, or it only might have changed too.
Names may be spelled differently and still be the same person or place.

Reply with JSON only: {{"states": "<the one thing, and its kind>", "instead": "<what the later words put, and its kind>", \
"same_kind": true or false, "today": "false" or "true" or "unclear"}}"""


def note_of(item: dict) -> str:
    """Stage 1's ``replaces`` on a relationship or a value, tidied, or ``""``."""
    raw = item.get("replaces")
    if raw is True:
        return "not said"
    text = " ".join(raw.split()) if isinstance(raw, str) else ""
    return "" if text.lower() in ("", "null", "none", "false", "n/a") else text[:MAX_NOTE_CHARS]


def replaces(claim: Claim) -> str:
    return str(getattr(claim, "replaces", "") or "")


class _Words:
    """The located words behind a claim, whoever said them: whose they are is `may_close`'s to weigh, not the judge's."""

    def __init__(self, memory_path):
        self.memory_path = Path(memory_path) if memory_path else None
        self._sources: dict = {}

    def of(self, claim: Claim) -> str:
        from api.services import source_spans

        if self.memory_path is None:
            return ""
        for ev in sorted(claim.evidence or [], key=lambda e: getattr(e, "kind", "") != "user"):
            try:
                if not ev.is_span():
                    continue
                if ev.episode not in self._sources:
                    self._sources[ev.episode] = source_spans.Source.open(self.memory_path, ev.episode)
                source = self._sources[ev.episode]
                if source is None or source.status(ev.start, ev.end, ev.hash) not in (source_spans.CURRENT,
                                                                                      source_spans.GROWN):
                    continue
                said = " ".join(source.text[ev.start:ev.end].split())
            except Exception as exc:  # noqa: BLE001 - a span that cannot be read is no words
                logger.info(f"replaced: a span was not read ({type(exc).__name__})")
                continue
            if said:
                return said if len(said) <= MAX_WORDS_CHARS else said[:MAX_WORDS_CHARS].rstrip() + "…"
        return ""


def _ends(claim: Claim) -> tuple[str, str]:
    """A claim's two ends as ids; a value has only the first."""
    return claim.subject, (sanitize_id(str(claim.object or "")) if claim.object_kind == "node" else "")


def _may_end(new: Claim, old: Claim, memory_path: Path | None) -> bool:
    """The guards no judge's yes gets past (the module's docstring)."""
    from api.services import phone_numbers
    from api.services.inbox_tend import may_close

    return (not phone_numbers.is_number_claim(old) and reconciler.open_(old) and not old.superseded_by and not old.picked and not is_event(old)
            and not is_record(old) and old.decay_class != "evergreen"
            and not (reconciler.is_human(old) and not reconciler.is_human(new)) and may_close(new, [old], memory_path))


def _older(new: Claim, old: Claim) -> bool:
    return (str(old.valid_from or "") <= str(new.valid_from or "")
            and not (set(old.source_episodes or []) & set(new.source_episodes or [])))


def _rank(new: Claim, old: Claim, kinds: dict[str, str]) -> tuple:
    """The likeliest first: the thing Stage 1 named, then the same wording, then the same kind of thing at the end that
    differs (a tool beside a tool, a person beside a person), then the newest."""
    named = f"-{sanitize_id(replaces(new))}-"
    s, o = _ends(new)
    a, b = _ends(old)
    other = b if a == s else a       # the old line's end that is not shared
    mine = o if a == s else s if b == o or a == o else o
    literal = sanitize_id(str(old.object or "")) if not b else ""
    hit = any(x and f"-{x}-" in named for x in (other, literal))
    alike = bool(kinds.get(other)) and kinds.get(other) == kinds.get(mine)
    return (not hit, old.predicate != new.predicate, not alike)


def candidates(new: Claim, pool: Iterable[Claim], kinds: dict[str, str] | None = None,
               memory_path: Path | None = None) -> list[Claim]:
    """The open, older lines a change could have ended: they share exactly one end with it (what the thing is, or who or
    what now plays the part), or are a value stated about the same thing. At most `MAX_LINES`, the likeliest first."""
    s, o = _ends(new)
    found: list[Claim] = []
    for c in pool:
        a, b = _ends(c)
        if s not in (a, b) and not (o and o in (a, b)):
            continue
        if c.id == new.id or {a, b} == {s, o} or not _older(new, c) or not _may_end(new, c, memory_path):
            continue
        if c.context != new.context or reconciler.slot_observer(c) != reconciler.slot_observer(new):
            continue
        if is_value_claim(c) and is_value_claim(new) and same_value_attribute(c.predicate, new.predicate):
            continue    # Stage 3's own: a newer value of the same attribute
        found.append(c)
    found.sort(key=lambda c: str(c.valid_from or ""), reverse=True)
    found.sort(key=lambda c: _rank(new, c, kinds or {}))   # stable: the newest first within a rank
    return found[:MAX_LINES]


def _line(claim: Claim) -> str:
    text = " ".join((claim.text or "").split())[:MAX_LINE_CHARS]
    day = str(claim.valid_from or "")[:10]
    return f"{text} ({day})" if day else text


def _picked(reply, n: int) -> list[int]:
    raw = reply.get("replaced") if isinstance(reply, dict) else None
    out = [int(x) for x in raw if str(x).strip().isdigit()] if isinstance(raw, list) else []
    return [i for i in dict.fromkeys(out) if 1 <= i <= n]


class Ended(dict):
    """``{new claim id: {ids of the lines it ended}}``, and in ``held`` the claims that wait under a name, by id."""

    def __init__(self):
        super().__init__()
        self.held: dict[str, Claim] = {}


def held_claims(memory_path) -> list[Claim]:
    from api.services import pending_store

    out = []
    for line in pending_store.load(Path(memory_path)):
        for data in line.held_claims:
            try:
                out.append(Claim.from_dict(data))
            except (TypeError, ValueError):
                continue
    return out


def plan(incoming: list[Claim], existing_by_subject: dict, judge: Callable[[str], dict] | None, memory_path=None,
         kinds: dict[str, str] | None = None, held: Callable[[], list[Claim]] | None = None) -> "Ended":
    """What each change ended. Mutates nothing: Stage 3 closes them (``replaced``). ``held`` reads the claims waiting under
    a name with no page yet (someone named once leads the design; now someone else does): read only when a change is
    said. A call that fails keeps the rest of the batch's lines open and never loses a claim."""
    changes = [c for c in incoming if replaces(c) and not is_event(c) and not is_record(c)]
    if judge is None or not changes:
        return Ended()
    words = _Words(memory_path)
    pool = [c for claims in existing_by_subject.values() for c in claims] + incoming
    out = Ended()
    try:
        known = {c.id for c in pool}
        out.held = {c.id: c for c in (held() if held else []) if c.id not in known}
    except Exception as exc:  # noqa: BLE001 - a store that cannot be read has nothing to end
        logger.info(f"replaced: the waiting names were not read ({type(exc).__name__})")
    pool += out.held.values()
    asked = checked = 0
    failed: Exception | None = None

    def ask(prompts: list[str]) -> list[tuple[int, dict]]:
        """No question here rests on the answer to one beside it, so a round's calls overlap (`side_by_side`)."""
        nonlocal failed
        replies, failure = side_by_side.answered([lambda text=text: judge(text) for text in prompts])
        failed = failed or failure
        return replies

    try:
        shown: list[tuple[Claim, str, list[Claim]]] = []
        for new in changes:
            said = words.of(new)
            lines = candidates(new, pool, kinds, words.memory_path) if said else []   # no located words: nothing says it changed
            if not lines:
                continue
            if len(shown) >= MAX_ASKS:
                break
            shown.append((new, said, lines))
        asked = len(shown)
        picked = ask([PROMPT.format(new=_line(new), new_words=said, replaces=replaces(new),
                                    lines="\n".join(f"{i}. {_line(c)}" for i, c in enumerate(lines, 1)))
                      for new, said, lines in shown])
        pairs = [(new, said, lines[i - 1]) for at, reply in picked for new, said, lines in (shown[at],)
                 for i in _picked(reply, len(lines))][:MAX_CHECKS]
        checked = len(pairs)
        verdicts = ask([CHECK.format(old=_line(old), new=_line(new), new_words=said,
                                     old_words=f'   the words: "{before}"\n' if (before := words.of(old)) else "")
                        for new, said, old in pairs])
        gone = [pairs[at] for at, verdict in verdicts if isinstance(verdict, dict) and verdict.get("no_longer_so") is True]
        # The same question from the other side: a yes to "it changed" is easy to give about a wider fact that stands.
        for at, last in ask([LAST.format(old=_line(old), new=_line(new), new_words=said) for new, said, old in gone]):
            if (isinstance(last, dict) and last.get("same_kind") is True
                    and str(last.get("today")).strip().lower() == "false"):
                new, _said, old = gone[at]
                out.setdefault(new.id, set()).add(old.id)
        if failed is not None:
            raise failed
    except Exception as exc:  # noqa: BLE001 - no answer keeps every line it was about, as before this step
        logger.info(f"replaced: a call failed ({type(exc).__name__}); the rest of the batch keeps its lines")
    logger.info(f"replaced: {len(changes)} change(s) said, {asked} asked, {checked} checked, "
                f"{sum(map(len, out.values()))} older line(s) ended")
    return out


def close(replaced: Ended, landed: dict[str, Claim], reconciled: dict[str, list[Claim]], audit: list[dict],
          said_of: Callable[[Claim], str | None], memory_path: Path | None) -> None:
    """Stage 3's part, once every claim is placed: close what `plan` named, under the same guards read again on the
    claims as they now are. ``landed``: ``{incoming claim id: the claim its page keeps for it}``."""
    by_id = {c.id: c for claims in reconciled.values() for c in claims}
    for new_id, old_ids in replaced.items():
        new = landed.get(new_id)
        if new is None or not reconciler.open_(new):
            continue
        for old_id in sorted(old_ids):
            old = landed.get(old_id) or by_id.get(old_id) or replaced.held.get(old_id)
            if old is None or old is new or not _may_end(new, old, memory_path):
                continue
            if str(said_of(old) or old.valid_from or "")[:10] > str(said_of(new) or new.valid_from or "")[:10]:
                audit.append({"action": "replaced_older", "kept": old.id, "by": new.id})   # said again since
                continue
            earlier = new.supersedes
            reconciler._close_event(old, by=new)
            new.supersedes = earlier or old.id
            audit.append({"action": "replaced", "closed": old.id, "by": new.id,
                          **({"held": True} if old_id in replaced.held else {})})


# ---- the record and its Undo -----------------------------------------------------------------------------------------

class NotUndoable(ValueError):
    """No such record, or the line changed since."""


def is_record_id(item_id: str) -> bool:
    return bool(re.fullmatch(re.escape(RECORD_PREFIX) + r"\d{3,}", item_id or ""))


def _span(claim: Claim) -> dict:
    ev = next((e for e in sorted(claim.evidence or [], key=lambda e: e.kind != "user") if e.is_span()), None)
    return {"episode": ev.episode, "start": ev.start, "end": ev.end, "kind": ev.kind, "claim_id": claim.id} if ev else {}


def record(memory_path: Path, audit: list[dict], reconciled: dict[str, list[Claim]], held: dict[str, Claim],
           names: Callable[[str], str], *, by: str) -> list[str]:
    """Close the lines that wait under a name where they wait, then one record per line closed, there or on a page Stage 5
    wrote. Returns the records' paths; they ride Sleep's own commit."""
    from api.services import episode_ids, markdown_parser, pending_store

    memory_path = Path(memory_path)
    pages = {c.id: page for page, claims in reconciled.items() for c in claims}
    by_id = {**held, **{c.id: c for claims in reconciled.values() for c in claims}}
    waiting = {r["closed"] for r in audit if r.get("action") == "replaced" and r.get("held")}

    def shut(data: dict) -> bool:
        if data.get("valid_to"):
            return False
        data.update(valid_to=held[data["id"]].valid_to, superseded_by=held[data["id"]].superseded_by)
        return True

    pending_store.amend_held(memory_path, waiting, shut)
    folder = memory_path / "inbox" / SETTLED_DIR
    taken = [int(p.stem[len(RECORD_PREFIX):]) for p in folder.glob(f"{RECORD_PREFIX}*.md") if is_record_id(p.stem)]
    n, paths = max(taken, default=0), []
    for row in audit:
        old, new = by_id.get(row.get("closed")), by_id.get(row.get("by"))
        if row.get("action") != "replaced" or old is None or new is None:
            continue
        page = old.subject if row.get("held") else pages.get(old.id, "")
        if not row.get("held") and not (memory_path / "entities" / f"{page}.md").is_file():
            continue
        n += 1
        folder.mkdir(parents=True, exist_ok=True)
        span = _span(new)
        rec = {"group": "sleep", "rule": RULE, "at": episode_ids.utc_now_iso(), "by": by, "by_kind": "sleep",
               "reason": REASON, "answer": new.text, "entity_id": page, "entity_name": names(page),
               "predicate": old.predicate, "claim_id": old.id, "closed_by": new.id, "valid_to": old.valid_to,
               **({"evidence": span, "evidence_spans": [span], "episode": span["episode"]} if span else {})}
        path = folder / f"{RECORD_PREFIX}{n:03d}.md"
        markdown_parser.write(path, {"kind": "replaced", "question": f"Is this still so: {old.text}?", "entity_id": page,
                                     "entity_name": names(page), "settled": rec}, "")
        paths.append(path.relative_to(memory_path).as_posix())
    return paths


def undo(memory_path: Path, record_id: str) -> tuple[list[str], list[str], dict]:
    """Reopen the line one record closed, only while it is as the close left it, and keep it: ``picked``, so no later
    change ends it without asking. The new fact stays; both are then true. Returns ``(paths, manifest lines, record)``."""
    from api.services import bank_index, claims_ledger, markdown_parser, pending_store, private_store, settle_guard
    from api.services.claims import MalformedClaimsBlockError, parse_claims, write_claims

    memory_path = Path(memory_path)
    path = memory_path / "inbox" / SETTLED_DIR / f"{record_id}.md"
    if not is_record_id(record_id) or not path.is_file():
        raise NotUndoable("No such settled change.")
    rec = markdown_parser.parse(path).frontmatter.get("settled")
    if not isinstance(rec, dict) or rec.get("rule") != RULE:
        raise NotUndoable("No such settled change.")
    rel = f"entities/{rec.get('entity_id')}.md"
    page_path = memory_path / rel
    claims: list[Claim] = []
    if page_path.is_file():
        page = markdown_parser.parse(page_path)
        try:
            claims = parse_claims(page.body, strict=True)
        except MalformedClaimsBlockError as exc:
            raise NotUndoable("The page's claims could not be read; nothing was changed.") from exc
    old = next((c for c in claims if c.id == rec.get("claim_id")), None)
    today = str(date.today())
    if old is None:
        # Closed where it waited under a name, and still waiting there.
        def reopen(data: dict) -> bool:
            if data.get("superseded_by") != rec.get("closed_by") or data.get("valid_to") != rec.get("valid_to"):
                return False
            data.pop("superseded_by"), data.update(valid_to=None, picked=today)
            return True

        if not pending_store.amend_held(memory_path, [str(rec.get("claim_id"))], reopen):
            raise NotUndoable("This fact was changed since; nothing was changed.")
        rel = pending_store.PENDING_STORE_FILE
    else:
        if old.superseded_by != rec.get("closed_by") or old.valid_to != rec.get("valid_to"):
            raise NotUndoable("This fact was changed since; nothing was changed.")
        old.valid_to, old.superseded_by, old.picked = None, None, today
        for c in claims:
            if c.id == rec.get("closed_by") and c.supersedes == old.id:
                c.supersedes = None
        markdown_parser.write(page_path, page.frontmatter, write_claims(page.body, claims))
    settle_guard.writing(path)
    private_store.unlink(path, missing_ok=True)
    settle_guard.wrote(path, None)
    bank_index.invalidate(memory_path)
    record_rel = path.relative_to(memory_path).as_posix()
    ledger = claims_ledger.rel_for(rel)
    paths = [rel, *([ledger] if ledger and (memory_path / ledger).exists() else []), record_rel]
    return paths, [f"{rel}: updated (source: {record_id}, trigger: {TRIGGER}/undone)",
                   f"{record_rel}: removed (source: {record_id}, trigger: {TRIGGER}/undone)"], rec
