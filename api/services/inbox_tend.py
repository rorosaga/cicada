"""Sleep tends the inbox (ruling 29, owner 2026-10-17; amends G21 and G113).

The owner, 2026-10-17: "a single consolidation also should take care of cleaning up the inbox. … sleep would also
take into account the inbox so that, as conversations come through, questions get answered. There are also many
things that maybe can be assumed, like they don't have to be explicit … There are little things that are honestly
not that big of a deal."

Two moves, one writer.

**1 — Answered in conversation** (:func:`run_pass`, once per run over all its conversations; :func:`conversation_pass`
for a cycle that is no run of batches). For each open question whose subject the conversations touched, and only over the
lines that could settle it (:func:`_may_answer`; whether it is about them is the ask gate's own rule,
``inbox_ask_gate.relevant``, over the person's turns only), the engine reads the person's lines about it and says whether their own words already answer it, copying the words.
The words must be found, exactly (``evidence.verify``: exact → whitespace → case, never fuzzy), in one of the person's
own turns (``kind: user``) — or nothing is settled. The conversation that raised a question never answers it (its
words are already the question's cause or one option's evidence).

**2 — Small stuff is assumed** (:func:`policy`). Engine-free rules, plus one bounded judge for duplicate pages
(the full table is in ``docs/architecture/features.md``, "Settled by Sleep"):

* any kind but a proposed edit — what it asks about is gone (merged away, archived, dropped): retired;
* ``merge_suggestion`` — the same name once spelling is folded, same type, not a person: merged; else the judge reads
  both pages: ``same`` ≥ 0.9 merges, ``different`` ≥ 0.9 keeps the pair apart; unsure stays. A person pair that
  should never have been asked (owner 2026-11-04, ``pair_evidence``) is retired with nothing written:
  ``owner_unsaid`` (the owner's page, no words of theirs naming themselves so), ``no_pair_evidence`` (no conversation
  names the two together);
* ``normalization`` — the two labels differ only in spelling (case, separators, a plural): "Correct fold";
* ``decay`` — a one-off nobody would miss (a concept, tool, media or company page on one conversation, never kept, no
  words of the person's on it): archived;
* ``conflict`` — the newest dated statement settles it (single-valued, one option said strictly later than every
  other, never a machine claim over the person's own);
* ``conflict`` / ``clarification`` about Cicada's OWN runtime settings, on its own page — which engine Sleep runs read
  with, whether scheduled runs use the plan, the schedule's time (``web_settle.own_settings``; owner 2026-10-19) — retired as ``own_settings`` (no claim touched): the system
  knows them and Settings shows them, so they are never asked;
* ``followup`` — one on a page not in the person's list, never started or taken out (ruling 56, ``not_started``):
  retired with nothing written;
* ``clarification`` asking a person known only by a description for their name, on a page that rests on one conversation
  (owner 2026-11-24, ``name_once``): retired with nothing written; asked again, new, when they come up in a second
  conversation (`role_people.ensure_question`); undone, it is theirs and Sleep never retires it again;
* everything else — a clarification, a follow-up on a project they started, a proposed edit — stays for the person (move
  1 aside).

Never a question about who a person is, or merging two people, without the person's own words on the record (move 1) —
except two pages that two independent kinds of evidence join (ruling 74, ``two_signals``, ``person_duplicates``).

**3 — Answered already, anywhere in the record** (:func:`read_record_answer`, part 2, 2026-10-17). A clarification,
a follow-up or a conflict still open after moves 1 and 2 is looked for across the whole bank, not just the batch: the
conversations the subject's page points at (its claims' evidence and ``source_episodes`` — the pointers Ask's source
words follow) plus the bank's conversations that name it (the lexical index, every spelling of the page). Only the
person's own turns that name the subject reach the engine, each tagged with its conversation; the answer settles
only on the person's words located exactly in that conversation's own turn (``kind: user`` span, never fuzzy,
never an agent's words), recorded as the evidence. A conflict is answered only by words said after every side of it,
a follow-up only by words said after its thread was last heard. Inside Sleep a few questions per drain
(:data:`RECORD_CAP`); in the tidy only with ``judge=true``, every eligible question.

**Label-only conflicts** (an older format: every option a label, no ``claim_id``) are judged too: each label is tied
to the page's open claims by folded text (:func:`label_matches` — no model, never fuzzy), and the judge reads the
labels with those claims and their evidence lines. A side with nothing on the record is never picked, and the
owner's-words rail (:func:`may_close`) holds over the tied claims.

**Part 3 (2026-10-17): passing names and label conflicts.** A clarification about a name with no page, said in one
conversation and only in passing there, with nothing tying it to the person's life, closes as mentioned in passing
(:func:`passing_rule`, ``in_passing``: the person's own dismiss, nothing written about who it is). A label-only
conflict is settled by the person's newest plain statement of one side (:func:`newest_words`, ``newest_words``,
engine-free, located exactly in their own turn, dated that day); when that is not mechanical the conflict judge reads
the same lines (:func:`label_lines`) and may rest its pick on one under the same guards.

**One writer.** A settle goes through ``inbox_service``'s own resolver — the one the person's answer uses — with
``inbox_actor`` saying Sleep answered: the commit is Sleep's (``Inbox settled by Sleep``, trigger
``inbox/<kind>/settled:<label>``, the judging model or ``cicada`` as author), the G113 ledger row says ``by: sleep``
and its rule, and the settle's record (``inbox/settled/<id>.md``, ``settled.group: sleep``) rides in that same commit.
:func:`undo` takes back exactly that commit — the reverse of its diff, applied three-way onto each file as it is now,
refused whole if anything since conflicts with it (a join Cicada's own steps alone wrote over since goes back page by page,
`join_undo`) — and puts the question back, marked so Sleep never settles it
again (user authority).

**A settle that does not commit leaves nothing behind** (`settle_guard`): :func:`apply` and :func:`undo_committed` take a
picture of the tree inside the admitted write before the first file is touched, and put every file back exactly if the
commit does not land (the settle is then reported as not having happened).
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import os
import re
import subprocess
import tempfile
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from loguru import logger

from api.services import join_undo, page_ledgers
from api.services import authorship, bank_index, inbox_actor, inbox_questions, markdown_parser, settle_guard, text_fold
from api.services import name_or_thing, private_store, silence_close, training_record

GROUP = "sleep"
#: ``claim_reconciler.SAID_LATER``.
SAID_LATER = "said_later"
SETTLED_DIR = "settled"
#: The restored question remembers the person took Sleep's answer back: Sleep never settles it again.
UNDONE_KEY = "sleep_settle"
STAGE = "inbox_tend"
TRIGGER = "sleep/inbox-tend"

#: The rules, and the words the Inbox shows for each ("Settled by Sleep").
RULES: dict[str, str] = {
    "said_in_conversation": "You answered this in a conversation",
    "subject_gone": "What it asked about is no longer in your memory",
    "same_spelling": "The same name, spelled differently",
    "judged_same": "Both pages describe the same thing",
    "judged_different": "The two pages describe different things",
    # G21 (2026-12-06): a part, version, product or alternative of the other: two things, so no question.
    "judged_related": "Two related things, not one: a part, version or product of the other",
    "judged_two": "Read twice as two things, not one; nothing was joined, and what is held about it is still held",
    "spelling_fold": "The two labels differ only in spelling",
    "seed_fold": "Cicada's own word list says the two labels mean the same",
    "one_off": "Mentioned once and nothing else rests on it",
    "unanswered": "Asked twice in conversation over two weeks with no answer",
    "newest_evidence": "Your newest dated statement settles it",
    "multi_valued": "Both can be true at once: every value was already kept",
    "judged_conflict": "The record clearly supports one answer",
    "judged_fold": "The two labels mean the same thing",
    "judged_archive": "Nothing suggests it is still live",
    "judged_keep": "It is still live",
    "said_on_record": "You already said this in an earlier conversation",
    "in_passing": "Mentioned once in passing; nothing ties it to your life",
    "newest_words": "Your newest words on it say this",
    "own_settings": "About Cicada's own settings, which Cicada already knows: Settings shows them",
    "named_account": "You gave this link for them in your own words",
    "owner_unsaid": "Nothing you said names you that: it is not a question about you",
    "no_pair_evidence": "No conversation names the two together",
    "two_signals": "Two separate kinds of evidence say these are one person",
    "full_name_one": "Your own words name them together as one person",
    "typo_one": "The same name spelled two ways, and the record says one person",
    # 2026-12-22 (`two_names`): two different names for one person or thing, and two that are not.
    "two_names_one": "Two names for one: your words, or the same fact said of both",
    "two_names_apart": "Your own words name them as two",
    "already_one_page": "The record already answers it: they are one page",
    "already_a_name": "The record already answers it: that name is one of this page's names",
    "names_one_page": "Both values name one person, spelled two ways",
    "not_started": "It is not one of your projects",
    "name_once": "They have come up once; their name is asked if they come up again",
    "already_named": "You already said who this is",
    "already_known": "You already said who they are to you",
    "same_value": "The same value, said two ways",
    # `claim_reconciler.SAID_LATER`, #1256's sentence, for a question raised before it (`said_later_decision`).
    "said_later": "A later word in the same conversation gave a different value",
    "moved_on": "It moved: the latest is current, the earlier ones are kept as past",
    "own_bookkeeping": "About Cicada's own counters, which Cicada already knows",
    "already_described": "Sleep already read what it is; nothing was changed",
    "not_fading": "It is not fading any more; nothing was changed",
    "source_corrected": "The words it asked about were corrected",
    # G98 (2026-12-06): Stage 3's prose comparison, which no longer asks.
    "prose_compare": "Two ways one page was described, not two facts; nothing was changed",
    # 2026-11-24 (`alias_collisions`): two pages that go by one name.
    "alias_apart": "Two different things: one no longer lists the other's name as its own",
    "alias_quiet": "A saved link shares the name; it is no question about your memory",
    "alias_doubt": "Sleep could not tell whether they are one thing; nothing was changed",
    # Ruling 83 (`which_one`): a pairwise question about a mention that could be several pages, folded into the one question.
    "which_one_folded": "Asked once, as one question with every page the name could be on it",
    # Ruling 83 (`which_one_reader`): the conversation where the name was said says which one it was; the main model read it twice.
    "which_one_read": "Read where you said it: the words around the name say which one you meant",
    # Ruling 83 (`which_one_file`): each conversation went to the one it meant; what is left on the line carries no conversation.
    "which_one_answered": "Read where you said it: each conversation was filed under the one it meant",
    # 2026-11-24 (`question_revisit`, ruling 82): an open question read again, by the main model, against the whole record.
    "revisit_one": "Read again against everything on record: it says they are one person",
    # `name_revisit` (ruling 82): a name with no page, read again against the page it was asked about.
    "revisit_same": "Read again against everything on record: your own words say it is the same thing",
    "revisit_apart": "Read again against everything on record: it is a different thing; nothing was joined",
    # `name_revisit` (ruling 82): the page it asked about has faded since, and the name was not said after its last mention.
    "target_faded": "The page it asked about has faded, and the name has not come up since; what is held about it is still held",
    # `name_revisit` (ruling 82 (e)): no conversation it came from says the name: a label Cicada made up for something.
    "name_not_said": "It asked about a label Cicada made up, not something that was said; what is held about it is still held",
    # Ruling 84 (2026-11-25, `harness_agent`): Cicada's own agent read the person's files, the web or their browser.
    "found_by_agent": "Found by Cicada's agent: what it read is shown with the answer",
    # Ruling 105 (owner 2026-12-07, `fading_close`): fading checks and names that went quiet.
    "fading_closed": "Not answered in 30 days; the page stays as it is, and it is asked again if it fades further",
    "fading_archived": "Faded with nothing new said about it; archived, and a later mention brings it back",
    "name_quiet": "Not said in 30 days; the name is still findable, and it is asked again if it comes up",
    # Ruling 105 amended (owner 2026-12-21, `silence_close`): a conflict, a "same as?" and a page edit nobody answered.
    **silence_close.RULES,
}
#: What the settled list says each retired "same as?" question became (owner 2026-11-04, `pair_evidence`).
RETIRED = {"owner_unsaid": "Not asked: nothing you said names you that",
           "no_pair_evidence": "Not asked: no conversation names them together"}
#: The rules that read only the bank: re-run inside each settle, which goes ahead only when they still agree.
#: The rules whose settle is a join Sleep read twice: taking one back is the person saying they are two (74b, 74c).
JOINS = frozenset({"full_name_one", "typo_one", "revisit_one", "revisit_same", "two_names_one"})
#: The settle that took a name off a page (`alias_collisions`): taking it back is the person keeping the name.
ALIAS_RULES = frozenset({"alias_apart"})
ENGINE_FREE = frozenset({"subject_gone", "same_spelling", "spelling_fold", "seed_fold", "one_off", "unanswered",
                         "newest_evidence",
                         "multi_valued", "in_passing", "newest_words", "own_settings", "named_account",
                         "owner_unsaid", "no_pair_evidence", "two_signals", "not_started", "name_once", "already_named",
                         "already_known", "same_value", "moved_on",
                         "own_bookkeeping", "prose_compare", "already_described", "not_fading", "source_corrected",
                         "already_one_page", "already_a_name", "names_one_page", "which_one_folded",
                         "fading_closed", "fading_archived", "name_quiet", *silence_close.RULES})
#: The judged kinds (owner, 2026-10-17: the inbox keeps only what genuinely needs the person). Not ``decay`` since ruling
#: 105 (owner 2026-12-07): every fading check is settled by a rule (archived, or closed after 30 days) or waits for the
#: person, so the judge's reads go to the questions it can close (24 of a night's 30 had gone to fading checks).
JUDGED_KINDS = frozenset({"merge_suggestion", "conflict", "normalization"})
MAX_REASON_CHARS = 160
MAX_EVIDENCE_LINES = 2
#: Kinds the person's words in a conversation may answer (decay is answered by the mention itself; a fold and a
#: proposed edit are the app's; a follow-up is progress, written only by `progress.py`).
CONVERSATION_KINDS = frozenset({"conflict", "clarification", "merge_suggestion"})
NEVER = frozenset({"page_edit", "sensitive", "chat_follow", "decision"})
#: The page types a decay question may be assumed for ("pages nobody would miss").
ONE_OFF_TYPES = frozenset({"concept", "tool", "media", "company"})
JUDGE_THRESHOLD = 0.9
#: G21 (2026-12-06): two pages the judge reads as related, kept apart (`judge_merge`).
RELATED_RULE = "judged_related"
#: G21: a name with NO page read twice as two things, its question retired with nothing written (`judge_merge`).
TWO_READS_RULE = "judged_two"
#: Each read's bar for that retirement. JUDGE_THRESHOLD stays the bar for every write (a join, a pair kept apart).
TWO_READS_BAR = 0.6
#: Per batch: how many touched questions the engine reads, and how many duplicate pairs the judge reads.
CONVERSATION_CAP = 8
#: Questions the judge reads in one drain (Sleep's). 6 until 2026-12-06 (G21): with ~900 open and what it found unclear
#: remembered for 30 days (G113), six a night reached each question once in five months; one call each (a name with no
#: page read as two things, two), on the judge's small model.
JUDGE_CAP = 30
MAX_LINES = 6
MAX_LINE_CHARS = 400
MAX_PAGE_CHARS = 2000
MAX_ANSWER_CHARS = 120
#: What is already held about the subject of a "who or what is it?", shown to its two readers.
MAX_HELD_CHARS = 700
_GENERIC_KEYS = frozenset({"both", "neither", "other", "remind_later"})
#: Move 3: the kinds the whole record may answer, and how many questions one drain searches it for (the tidy with
#: ``judge=true``: every one).
RECORD_KINDS = frozenset({"clarification", "followup", "conflict"})
RECORD_CAP = 4
#: Move 3's reading: at most this many conversations, the person's lines in each, and all lines in one prompt.
MAX_RECORD_EPISODES = 6
MAX_RECORD_LINES_PER_EPISODE = 2
MAX_RECORD_LINES = 8
#: Per spelling of the subject, how many conversations the lexical index is asked for.
RECORD_SEARCH_PER_NAME = 8
#: The follow-up answers Sleep may take from the person's words: never "that didn't happen" (a withdrawal) and never
#: a moved date — those stay the person's to give.
FOLLOWUP_KEYS = {"happened": ("done", "still", "stopped"), "milestone": ("done", "missed", "dropped"),
                 "due": ("done", "missed", "dropped")}
#: Why move 2 left a question that move 3 may still answer: everything but the person's own hold on it.
_RECORD_SKIP = frozenset({"undone", "deferred", "person_only"})


class NotUndoable(ValueError):
    """The settle cannot be taken back as asked; the reason is said in words and nothing was written."""


@dataclass
class Decision:
    item_id: str
    kind: str
    rule: str
    #: The resolver call: ``{"action": ..., "option_key": ..., "merge_target": ..., "answer": ...}``; ``None`` retires
    #: the question without a resolver, touching nothing else (its subject is gone, or it is Cicada's own settings).
    request: dict | None
    #: What Sleep answered, in words, for the settled list.
    answer: str = ""
    #: The person's own words, ``{"episode", "quote"}`` (move 1 only).
    quote: dict | None = None
    model: str | None = None
    #: The item file's bytes when it was decided: a question changed since is left alone.
    fingerprint: bytes = b""
    #: ``{memory-relative path: sha256}`` of every page the decision read: a page changed since (another
    #: conversation, the person's edit, a Sleep batch) leaves the question for the next look, never settled on a stale
    #: read. ``None`` for a missing page.
    guard: dict = field(default_factory=dict)
    #: The judge's one-line reason, shown in "Settled by Sleep" (the rule's own words otherwise).
    reason: str = ""
    #: ``source_corrected`` only: the corrected conversation the question rested on (G104 slice 3).
    basis: str = ""
    #: The located words a read rested on, ``{"episode", "start", "end", "kind"}`` (``kind``: whose words they are), ids
    #: and offsets only: the settled list shows them beside the reason (`question_revisit`, ruling 82).
    spans: list = field(default_factory=list)
    #: ``found_by_agent`` only (ruling 84): ``{"episode": the citations' episode, "evidence": [{where, quote}], "trail": [the
    #: audit of the session]}``. The claim's span points into the episode; the record keeps the evidence and the trail.
    found: dict | None = None
    #: ``silence_newest`` only: the value kept is marked unsure (``Claim.unsure``).
    unsure: bool = False
    #: G118 slice 4: the judging model's own one line, when ``reason`` is a template built from the person's words (a
    #: join's, a revisit's). Empty: a model's decision keeps ``reason`` as its why; an engine-free rule keeps none.
    why: str = ""


@dataclass
class Report:
    settled: int = 0
    asked: int = 0
    judged: int = 0
    read: int = 0
    by_kind: dict[str, dict[str, int]] = field(default_factory=dict)
    stopped: str | None = None
    engine: str | None = None
    run_read: bool = False   # `run_pass` got to the end of what its run's conversations touched

    def count(self, kind: str, outcome: str) -> None:
        row = self.by_kind.setdefault(kind or "unknown", {})
        row[outcome] = row.get(outcome, 0) + 1

    def as_dict(self) -> dict:
        out = {"settled": self.settled, "asked": self.asked, "judged": self.judged, "read": self.read,
               "by_kind": {k: dict(sorted(v.items())) for k, v in sorted(self.by_kind.items())}}
        if self.stopped:
            out["stopped"] = self.stopped
        if self.engine:
            out["engine"] = self.engine
        return out


# --------------------------------------------------------------------------- reading the inbox


def _inbox(memory_path: Path) -> Path:
    return Path(memory_path) / "inbox"


def pending(memory_path: Path) -> list[tuple[Path, dict, str]]:
    """Every open question on disk, ``(path, frontmatter, body)``, by id. Unreadable files are skipped."""
    out = []
    for path in sorted(_inbox(memory_path).glob("inbox-*.md")):
        try:
            parsed = markdown_parser.parse(path)
        except Exception:  # noqa: BLE001 — an unreadable question is never settled
            continue
        out.append((path, dict(parsed.frontmatter), parsed.body))
    return out


def _page(memory_path: Path, entity_id: str) -> tuple[Path, dict, str] | None:
    from api.services.id_utils import resolve_entity_file

    if not entity_id:
        return None
    path = resolve_entity_file(Path(memory_path), entity_id)
    if path is None:
        return None
    try:
        parsed = markdown_parser.parse(path)
    except Exception:  # noqa: BLE001
        return None
    return path, dict(parsed.frontmatter), parsed.body


def _type_of(fm: dict | None, fallback: str = "") -> str:
    raw = str((fm or {}).get("type") or fallback or "").strip().lower()
    return re.split(r"[\u2014:]", raw.split(" ")[0])[0].strip()


def _fold_name(text) -> str:
    return " ".join(text_fold.words(str(text or "")))


def _names(fm: dict) -> set[str]:
    out = {_fold_name(fm.get("name"))}
    out |= {_fold_name(a) for a in (fm.get("aliases") or [])}
    return {n for n in out if n}


def _blocked(fm: dict, today: str) -> str | None:
    """Why Sleep never touches this question: the person took a settle back, or put it off."""
    if str(fm.get(UNDONE_KEY) or "") == "undone" or str(fm.get("web_check") or "") == "undone":
        return "undone"
    if inbox_questions.is_deferred(fm, today):
        return "deferred"
    kind = str(fm.get("kind") or "")
    if kind in NEVER:
        return "person_only"
    return None


def _gone(memory_path: Path, fm: dict) -> bool:
    from api.services import inbox_service

    kind = str(fm.get("kind") or "")
    anchor = inbox_service._fold_anchor(memory_path, fm)
    return inbox_service._subject_gone(memory_path, anchor, inbox_service._hiding_kind(kind, fm.get("asks")))


#: The kinds only ever raised FROM an existing page: their page missing means the question is dead (G98). A
#: clarification may be about a page not made yet; a fold is anchored on any live covered page (``_fold_anchor``); a
#: duplicate's mention may have no page.
_PAGE_BOUND = frozenset({"conflict", "decay", "followup"})


def _page_state(memory_path: Path, fm: dict) -> str:
    """``ok`` | ``missing`` | ``unreadable`` for the page a page-bound question asks about (``ok`` for other kinds).
    ``missing`` also covers a name that resolves to no file on disk; ``unreadable`` is a page that is there and cannot
    be parsed — never read as gone."""
    from api.services.id_utils import resolve_entity_file

    entity_id = str(fm.get("entity_id") or "").strip()
    if str(fm.get("kind") or "") not in _PAGE_BOUND or not entity_id:
        return "ok"
    path = resolve_entity_file(Path(memory_path), entity_id)
    if path is None or not path.is_file():
        return "missing"
    try:
        markdown_parser.parse(path)
    except Exception:  # noqa: BLE001
        return "unreadable"
    return "ok"


def _hash(path: Path) -> str | None:
    import hashlib

    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _guard(memory_path: Path, *entity_ids: str) -> dict:
    """The pages a decision read, as content hashes (``entities/<id>.md`` and its ledger when it has one)."""
    out: dict = {}
    for eid in entity_ids:
        if not eid:
            continue
        page = _page(memory_path, eid)
        rel_path = page[0] if page is not None else Path(memory_path) / "entities" / f"{eid}.md"
        rel = rel_path.relative_to(memory_path).as_posix()
        out[rel] = _hash(rel_path)
        for ledger in page_ledgers.paths(rel_path):
            if ledger.exists():
                out[ledger.relative_to(memory_path).as_posix()] = _hash(ledger)
    return out


def guard_holds(memory_path: Path, d: "Decision") -> bool:
    return all(_hash(Path(memory_path) / rel) == digest for rel, digest in (d.guard or {}).items())


def _first_mention_name(memory_path: Path, fm: dict) -> bool | None:
    """``True`` when this name question is about an unnamed person page that rests on fewer than two conversations
    (`role_people.heard_again`), else ``None``. A page that cannot be read, a person who declined and a page the question
    does not name are never this rule's."""
    from api.services import role_people

    page = _page(memory_path, str(fm.get("entity_id") or ""))
    if page is None:
        return None
    pfm = page[1]
    if not pfm.get(role_people.UNNAMED_KEY) or pfm.get(role_people.DECLINED_KEY) or pfm.get("owner"):
        return None
    return None if role_people.heard_again(memory_path, pfm) else True


def _is_owner_page(fm: dict | None) -> bool:
    return bool((fm or {}).get("owner"))


# --------------------------------------------------------------------------- the policy (engine-free)


def _merge_rule(memory_path: Path, item_id: str, fm: dict) -> tuple[Decision | None, str]:
    from api.services import answered_questions

    answered = answered_questions.pair_answer(memory_path, fm)
    if answered is not None:
        # Owner 2026-11-24 (ruling 74c): a question the bank itself already answers — both ends one page, or the asked
        # name already a name of that page — is closed, nothing joined and nothing written but its record. Before every
        # other rule: nothing else may ask, judge or join a pair that is no longer two.
        request = {"action": "merge", "merge_target": answered.target_id} if answered.held else None
        return Decision(item_id, "merge_suggestion", answered.rule, request, answer="Already one",
                        guard=_guard(memory_path, answered.mention_id, answered.target_id)), ""
    if str(fm.get("detected") or "") in ("same_name_doubt", "two_names"):
        # 2026-11-23 (`same_name_tend`): two people who share a first name, held in doubt, asked once after everything on
        # record was read. A conversation that answers it settles it (move 1); no rule and no judge reading the same
        # pages again does: that is the guess this question exists to avoid.
        return None, "needs_person"
    target_id = str(fm.get("merge_target_hint") or "").strip()
    target = _page(memory_path, target_id)
    if target is None:
        return None, "no_target"
    mention = _page(memory_path, str(fm.get("entity_id") or ""))
    mention_fm = mention[1] if mention else {}
    mention_type = _type_of(mention_fm, str(fm.get("suggested_classification") or ""))
    target_type = _type_of(target[1])
    if "person" in (mention_type, target_type) or _is_owner_page(target[1]) or _is_owner_page(mention_fm):
        # Owner 2026-11-04 (`pair_evidence`): a question that should never have been asked is retired, nothing
        # written — the owner's page beside someone with no words of theirs naming themselves so, or two people no
        # conversation names together. Never a merge and never "different": who someone is stays the person's.
        from api.services import pair_evidence, person_duplicates

        verdict = pair_evidence.judge(
            memory_path, a_id=str(fm.get("entity_id") or ""), a_name=str(fm.get("entity_name") or ""),
            b_id=target[0].stem, b_name=str(target[1].get("name") or ""), person=True,
            source_episode=str(fm.get("source_episode") or ""), two_places=bool(fm.get("heard_in")))
        if not verdict.ask:
            return Decision(item_id, "merge_suggestion", verdict.reason, None, answer=RETIRED[verdict.reason],
                            guard=_guard(memory_path, str(fm.get("entity_id") or ""), target[0].stem)), ""
        # Ruling 74 (owner 2026-11-07): two pages joined when two independent kinds of evidence agree and a
        # conversation naming both is not what raised the pair (`person_duplicates.join_reason`). Everything else
        # about who someone is stays the person's (move 1).
        why = ""
        if (verdict.episode is None and mention is not None
                and not _is_owner_page(target[1]) and not _is_owner_page(mention_fm)):
            why = person_duplicates.join_reason(memory_path, mention[0].stem, target[0].stem)
        if why:
            name = str(target[1].get("name") or target[0].stem)
            return Decision(item_id, "merge_suggestion", "two_signals",
                            {"action": "merge", "merge_target": target[0].stem}, answer=f"Same as {name}",
                            guard=_guard(memory_path, mention[0].stem, target[0].stem), reason=why), ""
        return None, "person"     # who someone is: only the person's own words settle it (move 1)
    if mention is not None and mention[0] == target[0]:
        return None, "same_page"
    if mention is not None and _split_apart(memory_path, mention[0].stem, target[0].stem):
        return None, "kept_apart"   # the person split these two pages: Sleep never joins them back (G227 follow-up)
    name = _fold_name(fm.get("entity_name") or fm.get("entity_mention") or mention_fm.get("name"))
    if (mention is not None and fm.get("fold_page") is not True and name != _fold_name(target[1].get("name"))
            and name in _names(target[1])):
        # 2026-11-24 (`alias_collisions`, G21): two PAGES that meet only because one lists the other's title as an alias are
        # not "the same name, spelled differently": the resolver refuses a fold of a page that is no flagged page question
        # ("the fold is the person's call"), so settling it here only left the question open — and read as a join in the
        # dry run. The tending of alias collisions owns the pair: it reads both pages, then removes the alias, asks once, or holds.
        return None, "alias_collision"
    if mention_type and target_type and mention_type != target_type:
        # G21 (2026-12-06): two types are no join, but they were no reason to ask for ever either — 42 of the owner's open
        # "same as?" (a project name beside a concept page, mostly a feature beside the product) sat here unread. The
        # judge reads them: two things, or a relation, closes the question; its "same" across types never joins.
        return None, "needs_judge"
    if name and name in _names(target[1]):
        return Decision(item_id, "merge_suggestion", "same_spelling",
                        {"action": "merge", "merge_target": target[0].stem},
                        answer=f"Same as {target[1].get('name') or target[0].stem}",
                        guard=_guard(memory_path, str(fm.get("entity_id") or ""), target[0].stem)), ""
    return None, "needs_judge"


def _split_apart(memory_path: Path, a: str, b: str) -> bool:
    from api.services import merge_rejections

    try:
        from api.services import same_name_doubts

        # Two people of one first name held in doubt are kept apart here too: only `same_name_tend` settles or asks.
        return merge_rejections.is_split(memory_path, a, b) or tuple(sorted((a, b))) in same_name_doubts.kept(memory_path)
    except Exception:  # noqa: BLE001 — an unreadable list keeps nothing apart here; the rule asks as before
        return False


def _spelling(label: str) -> str:
    from api.services import predicates

    s = re.sub(r"[^a-z0-9]", "", predicates._slugify_predicate(label))
    return s.removesuffix("s")


def _normalization_rule(item_id: str, fm: dict) -> tuple[Decision | None, str]:
    raw = str(fm.get("raw_predicate") or "")
    canonical = str(fm.get("canonical_predicate") or "")
    if not raw or not canonical:
        return None, "judgement"
    if _spelling(raw) and _spelling(raw) == _spelling(canonical):
        return Decision(item_id, "normalization", "spelling_fold", {"action": "resolve", "option_key": "0"},
                        answer=f"{raw} is {canonical}"), ""
    if _shipped_fold(raw, canonical):
        # Owner decision A (2026-10-22): a fold from Cicada's own shipped seed is curated, like an ending — Sleep
        # settles it, undoable; only a fold the bank learned asks.
        return Decision(item_id, "normalization", "seed_fold", {"action": "resolve", "option_key": "0"},
                        answer=f"{raw} is {canonical}"), ""
    return None, "needs_judge"   # the judge folds only a same meaning; a changed meaning stays


def _shipped_fold(raw: str, canonical: str) -> bool:
    """Whether the predicate seed Cicada ships (its ``synonyms``, never a bank's own map) folds ``raw`` into
    ``canonical``. ``inverse_pairs`` flip a direction and are not folds."""
    from api.services import predicates

    synonyms = predicates._load_seed_map().get("synonyms") or {}
    slug = predicates._slugify_predicate
    want = slug(raw)
    return bool(want) and any(slug(str(k)) == want and slug(str(v)) == slug(canonical)
                              for k, v in synonyms.items() if isinstance(synonyms, dict))


def _confidence(fm: dict) -> float:
    try:
        return float(fm.get("confidence"))
    except (TypeError, ValueError):
        return 0.0


def _decay_rule(memory_path: Path, item_id: str, fm: dict, today: str | None = None) -> tuple[Decision | None, str]:
    """A fading check, settled by a rule or left for the person; never the judge's (ruling 105, owner 2026-12-07).
    A concept, tool, company or media page is archived (``one_off``, ``unanswered``, else ``fading_archived``); any
    other page, or one the person kept or that never fades, is closed with the page as it is once the check has waited
    :data:`fading_close.QUIET_DAYS` (``fading_closed``), or at once when it was offered twice in conversation with no
    answer (ruling 86 (e), which parks only the archived kinds now). All undoable."""
    from api.services import decay_policy, fading_close, fading_offers
    from api.services.claims import MalformedClaimsBlockError, parse_claims

    page = _page(memory_path, str(fm.get("entity_id") or ""))
    if page is None:
        return None, "judgement"
    _path, pfm, body = page
    from api.services.age_recompute import NUDGE_THRESHOLD

    guard = _guard(memory_path, _path.stem)
    if str(pfm.get("status") or "") == "active" and _confidence(pfm) >= NUDGE_THRESHOLD:
        # The question asks whether something fading still matters; a later mention already lifted it back over the
        # line a decay question needs. Retired, no claim and no confidence touched: it raises again if it fades again.
        return Decision(item_id, "decay", "not_fading", None, answer="Not fading any more", guard=guard), ""
    cls, _rate = decay_policy.resolve(pfm)
    # The person's keep wins (an evergreen page, the owner's own, a page they kept): never archived by a rule.
    archivable = (_type_of(pfm) in fading_close.ARCHIVE_TYPES and cls.value != "evergreen" and not _is_owner_page(pfm)
                  and not decay_policy.kept_dates(pfm))
    closed = Decision(item_id, "decay", fading_close.CLOSED, None, answer="Closed: not answered", guard=guard)
    if fading_offers.unanswered(memory_path, item_id, since=str(fm.get("created_date") or "") or None):
        # Ruling 86 (e) (owner 2026-12-01): offered in conversation twice, 14+ days apart, and never answered. Parked
        # (archived, undoable) for the kinds Sleep archives; a person's, project's, skill's or place's page stays as it
        # is (ruling 105 (1)).
        if archivable:
            return Decision(item_id, "decay", "unanswered", {"action": "archive"}, answer="Archived", guard=guard), ""
        return closed, ""
    if archivable:
        try:
            claims = parse_claims(body, strict=True)
        except MalformedClaimsBlockError:
            claims = None
        if claims is not None and not (cls.value == "durable" or decay_policy.conversations(pfm.get("source_episodes")) > 1
                                       or any(persons_words(c, memory_path) for c in claims)):
            return Decision(item_id, "decay", "one_off", {"action": "archive"}, answer="Archived", guard=guard), ""
        # Ruling 105 (2): never asked; a later mention brings the page back (`conflict_resolver`'s recovery).
        return Decision(item_id, "decay", fading_close.ARCHIVED, {"action": "archive"}, answer="Archived",
                        guard=guard), ""
    waited = fading_close.days_since(str(fm.get("created_date") or ""), date.fromisoformat(today) if today else None)
    if waited is not None and waited >= fading_close.QUIET_DAYS:
        return closed, ""   # ruling 105 (1): the page stays; asked again only if it fades further (`fading_close.held`)
    return None, "needs_person"


def persons_words(claim, memory_path: Path | None) -> bool:
    """Does the claim rest on the person's own words — their inbox answer (``is_human``), or a span in one of their
    own turns? Such a claim is closed only by another that does too (review 2026-10-17). Whose turn it is, is judged now
    (`evidence.whose_now`), never read off the claim: the label there is from the night it was written. ``memory_path`` is
    required so no caller forgets it; ``None`` is a caller with no bank, for which the label is all there is."""
    from api.services import evidence
    from api.services.claim_reconciler import is_human

    return is_human(claim) or any(ev.kind == "user" and ev.is_span() and evidence.whose_now(memory_path, ev) == "user"
                                  for ev in claim.evidence or [])


def may_close(winner, losers, memory_path: Path | None) -> bool:
    """The owner's-words rail: the winner may close the others only when no loser rests on the person's own words,
    or the winner does too, or it is a tracked source's dated re-check (ruling 26: the newest evidence wins)."""
    from api.services import source_refresh

    if persons_words(winner, memory_path) or str(winner.origin or "") == source_refresh.ORIGIN:
        return True
    return not any(persons_words(c, memory_path) for c in losers)


def _said(claim) -> str:
    """The latest day a claim was said: its evidence's conversations and its own ``valid_from``."""
    from api.services import episode_ids

    days = [str(claim.valid_from or "")[:10]]
    for ev in claim.evidence or []:
        parsed = episode_ids.parse_episode_id(str(getattr(ev, "episode", "") or ""))
        if parsed is not None:
            days.append(str(parsed[0]))
    return max((d for d in days if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)), default="")


def _phrase_in(needle: str, hay: str) -> bool:
    return bool(needle) and f" {needle} " in f" {hay} "


#: A label carrying one of these says the opposite of the value it names ("No longer on alpha-os"): it ties to a
#: claim only by equality, never by the value appearing inside it.
_NEGATIONS = frozenset("""no not never nor without anymore longer former formerly ex stopped quit left isn doesn didn
wasn weren aren don won hasn haven hadn nunca sin ya""".split())


def label_matches(label: str, claim) -> bool:
    """Is a label-only option about this claim? Matched on folded text (``text_fold.words``: case, accents and
    punctuation folded, whole words) — never fuzzy, no model: the label equals the claim's object or its sentence; or
    the claim's object (four characters or more) is a whole-word run inside the label ("Runs on alpha-os" ↔ object
    ``alpha-os``); or the label (two words or more) is a whole-word run inside the claim's sentence."""
    lab = _fold_name(label)
    if not lab:
        return False
    obj, txt = _fold_name(getattr(claim, "object", "")), _fold_name(getattr(claim, "text", ""))
    if lab in (obj, txt):
        return True
    if set(lab.split()) & _NEGATIONS:
        return False   # "No longer on alpha-os" is not the claim that it runs on alpha-os
    if len(obj) >= 4 and _phrase_in(obj, lab):
        return True
    return len(lab.split()) >= 2 and _phrase_in(lab, txt)


def label_claims(options: list[dict], claims: list, predicate: str = "") -> dict[str, list]:
    """``{option key: [open claims its label is tied to]}`` for a label-only conflict. Only open, non-event claims;
    on the conflict's own predicate unless it is the entity path's literal ``description`` (that path compares whole
    pages, so its labels may be about any belief on it). A claim tied to two labels supports neither."""
    from api.services.claims import is_event

    live = [c for c in claims if c.valid_to is None and not c.superseded_by and not is_event(c)]
    if predicate and predicate != "description":
        live = [c for c in live if c.predicate == predicate]
    tied = {str(o.get("key")): [c for c in live if label_matches(str(o.get("label") or ""), c)] for o in options}
    seen: dict[str, int] = {}
    for found in tied.values():
        for c in found:
            seen[c.id] = seen.get(c.id, 0) + 1
    return {key: [c for c in found if seen[c.id] == 1] for key, found in tied.items()}


def _prose_said(memory_path: Path, item_id: str, fm: dict) -> Decision | None:
    """A prose comparison the person's own newest words already answer (`newest_words`, the label path's mechanical
    settle), or ``None``. Never on the owner's page or a person's: who someone is is settled only as `_conflict_rule`
    allows, and there it never is for a description."""
    from api.services.claims import MalformedClaimsBlockError, parse_claims

    page = _page(memory_path, str(fm.get("entity_id") or ""))
    if page is None or _is_owner_page(page[1]) or _type_of(page[1]) == "person":
        return None
    try:
        claims = list(parse_claims(page[2], strict=True))
    except MalformedClaimsBlockError:
        return None
    options = [o for o in inbox_questions.normalize_options(fm.get("options"))
               if str(o.get("key")) not in _GENERIC_KEYS]
    if len(options) < 2:
        return None
    guard = _guard(memory_path, page[0].stem)
    d, _why = newest_words(memory_path, item_id, options, label_claims(options, claims, "description"),
                           label_lines(memory_path, fm, options))
    if d is not None:
        d.guard = guard
    return d


def prose_compare(fm: dict) -> bool:
    """A conflict Stage 3 raised by comparing a page's prose with an update's summary (before G98, 2026-12-06): the
    literal ``description`` predicate, and no option carrying a claim. Stage 3 raises none any more."""
    if str(fm.get("kind") or "") != "conflict" or str(fm.get("predicate") or "") != "description" or fm.get("asks"):
        return False
    options = inbox_questions.normalize_options(fm.get("options"))
    return not any(str(o.get("claim_id") or "") for o in options)


def _conflict_rule(memory_path: Path, item_id: str, fm: dict) -> tuple[Decision | None, str]:
    from api.services import predicates
    from api.services.claims import MalformedClaimsBlockError, is_event, parse_claims

    predicate = str(fm.get("predicate") or "description")
    page = _page(memory_path, str(fm.get("entity_id") or ""))
    if page is None:
        return None, "judgement"
    if (moved := _moved_rule(memory_path, item_id, fm, predicate, page)) is not None:
        return moved, ""
    from api.services import answered_questions

    spelled = answered_questions.labels_one_page(memory_path, fm)
    if spelled is not None:
        # Owner 2026-11-24 (ruling 74c): two values that are one person's name, spelled two ways, are not a conflict. The
        # option written as the page's own name stays; the other is closed (`same_value`'s resolver).
        page_id, options = spelled
        own = _fold_name(_page(memory_path, page_id)[1].get("name"))
        kept = next((o for o in options if _fold_name(o.get("label")) == own), None)
        if kept is not None:
            return Decision(item_id, "conflict", "names_one_page", {"action": "resolve", "option_key": str(kept["key"])},
                            answer=str(kept["label"]), guard=_guard(memory_path, page[0].stem, page_id)), ""
    if predicates.cardinality(memory_path, predicate) == "multi":
        # G98: a set, not a contradiction — Stage 3 already kept every value open; the question asks for a winner
        # that does not exist. The resolver's own "informational" dismiss closes nothing.
        return Decision(item_id, "conflict", "multi_valued", {"action": "dismiss"}, answer="Kept every value",
                        guard=_guard(memory_path, page[0].stem)), ""
    if predicate.startswith("value-of-"):
        decided = _value_rule(memory_path, item_id, fm, predicate, page)
        if decided is not None:
            return decided, ""
    if _is_owner_page(page[1]) or (_type_of(page[1]) == "person"
                                   and predicate in ("is-a", "type", "kind", "name", "description")):
        return None, "person"
    try:
        claims = {c.id: c for c in parse_claims(page[2], strict=True)}
    except MalformedClaimsBlockError:
        return None, "judgement"
    options = [o for o in inbox_questions.normalize_options(fm.get("options"))
               if str(o.get("key")) not in _GENERIC_KEYS]
    if len(options) >= 2 and not any(o.get("claim_id") for o in options):
        # An older format: labels only. The person's newest words on it settle it when they are mechanical (part 3);
        # otherwise only the judge reads it, and only when a label is tied to the record or the person's lines say one.
        guard = _guard(memory_path, page[0].stem)   # what the read rests on, as read
        tied = label_claims(options, list(claims.values()), predicate)
        lines = label_lines(memory_path, fm, options)
        d, why = newest_words(memory_path, item_id, options, tied, lines)
        if d is not None:
            d.guard = guard
            return d, ""
        if any(tied.values()) or why == "needs_judge":
            return None, "needs_judge"
        return None, "labels_not_on_record"
    picked = []
    for o in options:
        claim = claims.get(str(o.get("claim_id") or ""))
        if claim is None or claim.valid_to is not None or is_event(claim):
            return None, "judgement"
        picked.append((o, claim, _said(claim)))
    if len(picked) < 2:
        return None, "judgement"
    if any(not said for _, _, said in picked):
        return None, "needs_judge"
    picked.sort(key=lambda row: row[2], reverse=True)
    newest, rest = picked[0], picked[1:]
    if any(said >= newest[2] for _, _, said in rest):
        return None, "needs_judge"
    if not may_close(newest[1], [c for _, c, _ in rest], memory_path):
        return None, "needs_judge"    # the judge may still keep the person's own words; nothing closes them
    return Decision(item_id, "conflict", "newest_evidence",
                    {"action": "resolve", "option_key": str(newest[0].get("key"))},
                    answer=str(newest[0].get("label") or ""), guard=_guard(memory_path, page[0].stem)), ""


def _value_rule(memory_path: Path, item_id: str, fm: dict, predicate: str, page) -> Decision | None:
    """A value conflict that is not a contradiction: the same value said two ways (question audit A8). Closes no value
    it has not already said again; keeps the fuller wording, or the page's own when it rests on the person's words.
    Two values from one conversation are NOT assumed compatible (a conversation can change its mind): they stay a
    question."""
    from api.services import value_words
    from api.services.claims import MalformedClaimsBlockError, parse_claims

    try:
        claims = {c.id: c for c in parse_claims(page[2], strict=True)}
    except MalformedClaimsBlockError:
        return None
    options = [o for o in inbox_questions.normalize_options(fm.get("options"))
               if str(o.get("key")) not in _GENERIC_KEYS and str(o.get("label") or "").strip()]
    if len(options) < 2:
        return None
    on_page = {str(o.get("key")): claims.get(str(o.get("claim_id") or "")) for o in options}
    if any(c is not None and c.valid_to is not None for c in on_page.values()):
        return None
    labels = [str(o["label"]) for o in options]
    if not value_words.same_value(labels):
        return None
    mine = next((o for o in options if on_page[str(o["key"])] is not None
                 and persons_words(on_page[str(o["key"])], memory_path)), None)
    kept = mine or max(options, key=lambda o: (len(value_words.fold(o["label"])), on_page[str(o["key"])] is not None))
    return Decision(item_id, "conflict", "same_value", {"action": "resolve", "option_key": str(kept["key"])},
                    answer=str(kept["label"]), guard=_guard(memory_path, page[0].stem))


def said_later_decision(memory_path: Path, item_id: str, fm: dict) -> Decision | None:
    """The reconciler's ``said_later`` (G98, #1256) for a question raised before it: both values said on one day in the
    conversation that raised it, and the person's own turn says one of them after everything said there for the other
    (an offered value said before the held one is written as closed history). Stricter than at arrival, because the
    question kept no span for the offered value: it is located whole-word, and a pair whose values interleave stays a
    question. Not part of :func:`policy`, so Sleep never runs it: only a vetted row asks for it."""
    from api.services import evidence
    from api.services.claim_reconciler import said_order
    from api.services.claims import Claim, Evidence, MalformedClaimsBlockError, is_value_predicate, parse_claims

    predicate = str(fm.get("predicate") or "")
    page = _page(memory_path, str(fm.get("entity_id") or ""))
    if str(fm.get("kind") or "") != "conflict" or not is_value_predicate(predicate) or page is None:
        return None
    try:
        claims = {c.id: c for c in parse_claims(page[2], strict=True)}
    except MalformedClaimsBlockError:
        return None
    options = [o for o in inbox_questions.normalize_options(fm.get("options")) if str(o.get("key")) not in _GENERIC_KEYS]
    held = claims.get(str(fm.get("existing_claim_id") or ""))
    offer = next((o for o in options if str(o.get("claim_id") or "") == str(fm.get("claim_id") or "")), None)
    if held is None or offer is None or len(options) != 2 or held.valid_to or held.superseded_by or held.picked:
        return None
    if str(offer["claim_id"]) in claims or {str(o.get("claim_id") or "") for o in options} != {held.id, str(offer["claim_id"])}:
        return None
    label, episode = str(offer.get("label") or "").strip(), str(fm.get("source_episode") or "")
    day = str(offer.get("observed_at") or "")[:10]
    doc = evidence.source_document(memory_path, episode)
    if doc is None or not label or not day or day != str(held.valid_from or "")[:10]:
        return None
    ep_fm, text = doc
    # A span minted before the conversation was rewritten no longer says where anything was said: it orders nothing.
    spans = [ev for ev in held.evidence or [] if ev.is_span() and ev.episode == episode
             and evidence.span_status(text, end=ev.end, hash=ev.hash) != evidence.SPAN_STALE]
    if not spans:
        return None
    gaps = evidence.gap_ranges(ep_fm, text)

    def where(value: str) -> list[Evidence]:
        found = evidence._pattern(value, whole_word=True, flags=re.IGNORECASE).finditer(text) if value else ()
        return [Evidence(episode=episode, start=m.start(), end=m.end(), hash="",
                         kind=evidence.kind_for(episode, text, m.start(), override=authorship.of(ep_fm), gaps=gaps))
                for m in found]

    hits = where(label)
    if not hits:
        return None
    # Every place the conversation shows each value, so the order is read over all of them.
    said = Claim(id=str(offer["claim_id"]), text=label, subject=held.subject, predicate=predicate, object=label,
                 evidence=hits)
    seen = Claim(id=held.id, text=held.text, subject=held.subject, predicate=predicate, object=held.object,
                 evidence=[*spans, *where(str(held.object or "").strip())])
    order = said_order(said, seen)[0]
    last = max(ev.start for ev in spans)
    if order > 0 and hits[0].start < max(ev.end for ev in spans if ev.start == last):
        return None   # the offered value was also said before the held one
    if order < 0 and hits[-1].end > last:
        return None
    if not order:
        return None
    kept = offer if order > 0 else next(o for o in options if o is not offer)
    # The offered value's own span: the person's last words for it when it wins.
    at = [ev for ev in hits if ev.kind == "user"][-1] if order > 0 else hits[-1]
    return Decision(item_id, "conflict", SAID_LATER, {"action": "resolve", "option_key": str(kept["key"])},
                    answer=str(kept.get("label") or ""), guard=_guard(memory_path, page[0].stem),
                    spans=[{"episode": episode, "start": at.start, "end": at.end, "kind": at.kind}])


#: Predicates whose value moves: a part belongs to a new whole when the project moves (question audit A10, owner
#: 2026-11-06 "the latest stays current, older ones close"). Every other multi-valued predicate keeps every value.
MOVES = frozenset({"part-of"})


def _moved_rule(memory_path: Path, item_id: str, fm: dict, predicate: str, page) -> Decision | None:
    """Values said on different days for a predicate that moves: the one said last stays current, the earlier ones are
    written closed (the resolver's pick keeps what only the question held). Values said the same day are a set."""
    if predicate not in MOVES:
        return None
    options = [o for o in inbox_questions.normalize_options(fm.get("options"))
               if str(o.get("key")) not in _GENERIC_KEYS and str(o.get("label") or "").strip()]
    if len(options) < 2:
        return None
    dated = []
    for o in options:
        try:
            dated.append((date.fromisoformat(str(o.get("observed_at") or "")[:10]), o))
        except ValueError:
            return None
    dated.sort(key=lambda row: row[0])
    if dated[-1][0] == dated[-2][0]:
        return None
    latest = dated[-1][1]
    return Decision(item_id, "conflict", "moved_on", {"action": "resolve", "option_key": str(latest["key"])},
                    answer=str(latest["label"]), guard=_guard(memory_path, page[0].stem))


#: The words a Stage 1 reading uses when it does not actually know what a name is, or hedges, or leaves an ask open:
#: then the question is a real one. Read over the item's WHOLE text (its body), not the cut-off classification line.
_ADMITS_NOT_KNOWING = re.compile(
    r"(?i)\b(?:does(?: not|n't) (?:say|state|describe|explain|give|specify|identify|name)|(?:is|are|was|were) not "
    r"(?:stated|named|explained|specified|identified|known)|gives? no|no (?:further |other )?"
    r"(?:detail|context|description|explanation)|unclear|not clear|not known|unknown|unnamed|its nature|"
    r"probably|possibly|perhaps|may be|might be|presumably|"
    r"if (?:rodrigo|he|the user|the person|you) (?:confirms?|wants?|agrees?|asks?)|(?:had|has|have) not answered|"
    r"awaiting (?:his|an|the) (?:answer|confirmation)|login|password|credential|passcode|api key|secret)\b")
_NOT_ASKED_ABOUT_TYPE = frozenset({"person", ""})
_TYPE_QUESTIONS = frozenset({"Insufficient context to classify", "Ambiguous type or role"})


def already_described(memory_path: Path, item_id: str, fm: dict, body: str = "") -> Decision | None:
    """"Who or what is <name>?" asked only because Stage 1 was unsure of a type, on a name it did describe (question
    audit C1, C3). Retired with nothing written: the description stays in the settled record and the pending store, and
    what the name is stays where it was. Never a person, a relation, or a question asked on purpose; never one whose
    own words say it does not know, hedge, or leave an ask to the person (read over the whole text)."""
    from api.services import role_people

    if (str(fm.get("asks") or "") or fm.get("owner_role") or fm.get("why_asked")
            or str(fm.get("uncertainty_type") or "") == role_people.UNCERTAINTY):
        return None
    if str(fm.get("uncertainty_type") or "") not in _TYPE_QUESTIONS:
        return None
    # "type: words"; a question written before 2026-12-01 used an em dash.
    typ, _, words = re.sub("\u2014", ":", str(fm.get("suggested_classification") or ""), count=1).partition(":")
    typ, words = _type_of({}, typ.strip()), words.strip()
    page = _page(memory_path, str(fm.get("entity_id") or ""))
    if page is not None and (_type_of(page[1]) in _NOT_ASKED_ABOUT_TYPE or _is_owner_page(page[1])):
        return None
    text = " ".join(part for part in (words, str(body or "").strip()) if part)
    if typ in _NOT_ASKED_ABOUT_TYPE or not text or _ADMITS_NOT_KNOWING.search(text):
        return None
    return Decision(item_id, "clarification", "already_described", None, answer="Sleep already read what it is",
                    guard=_guard(memory_path, str(fm.get("entity_id") or "")))


def known_already(memory_path: Path, fm: dict) -> str | None:
    """G274: the person page that already answers "Who or what is <name>?", or ``None``. The name is one live page's alone, and
    the person's own words on the record say who they are to them (`role_people.known_relation`), or the page the question was
    about (a relation's, "Partner") has since been folded into that person. Asked on purpose or not: what rests on the answer
    (``why_asked``) does not change that it is already there."""
    from api.services import answered_questions, role_people

    asked = str(fm.get("entity_id") or "")
    if str(fm.get("asks") or "") or not asked:
        return None
    page = _page(memory_path, asked)
    if page is None or _type_of(page[1]) != "person" or _is_owner_page(page[1]):
        return None
    stem = page[0].stem
    if stem == asked and answered_questions._pages_answering(  # noqa: SLF001
            memory_path, answered_questions._key(fm.get("entity_name") or asked)) != [stem]:  # noqa: SLF001
        return None   # two people go by it: which one this is stays a question
    if stem != asked and role_people.already_named(memory_path, asked) == stem:
        return stem
    return stem if role_people.known_relation(memory_path, stem) else None


def policy(memory_path: Path, path: Path, fm: dict, *, today: str | None = None) -> tuple[Decision | None, str]:
    """The engine-free rule for one open question: ``(decision, "")`` or ``(None, why it stays)``. ``needs_judge``
    means a duplicate pair only the judge can read."""
    today = today or date.today().isoformat()
    item_id, kind = path.stem, str(fm.get("kind") or "")
    blocked = _blocked(fm, today)
    if blocked:
        return None, blocked
    if kind == "clarification" and str(fm.get("asks") or "") == "speaker":
        # ROR-142: who a meeting's unnamed voice was is the person's to say — no rule or judge names anyone. Only a
        # question whose meeting is gone is retired.
        from api.services import meeting_speakers

        if meeting_speakers.gone(memory_path, fm):
            return Decision(item_id, kind, "subject_gone", None, answer="Retired", guard=_guard(memory_path, "")), ""
        return None, "needs_person"
    if kind == "clarification" and str(fm.get("asks") or "") == "name":
        # Owner 2026-11-24: someone known only by a description is not asked about on a first mention. One asked before
        # that rule, whose page still rests on one conversation, is retired with nothing written (the page, its
        # claims and its title stay); `role_people.ensure_question` raises it again, new, once they come up again.
        held = _first_mention_name(memory_path, fm)
        if held is not None:
            return Decision(item_id, kind, "name_once", None, answer="Not asked yet: they have come up once",
                            guard=_guard(memory_path, str(fm.get("entity_id") or ""))), ""
        # G274: their name is on the record, on another page. The page folds into the person the answer names, as the
        # person's own answer would fold it; a page already folded leaves only the question to close.
        from api.services import role_people

        asked = str(fm.get("entity_id") or "")
        holder = role_people.already_named(memory_path, asked, str(fm.get("owner_role") or ""))
        if holder is not None:
            page = _page(memory_path, asked)
            folded = page is None or page[0].stem == holder
            name = role_people._page_name(memory_path, holder)  # noqa: SLF001
            return Decision(item_id, kind, "already_named", None if folded else {"action": "answer", "answer": name},
                            answer=name, guard=_guard(memory_path, asked, holder)), ""
    page_state = _page_state(memory_path, fm)
    if page_state == "missing" or _gone(memory_path, fm):
        return Decision(item_id, kind, "subject_gone", None, answer="Retired",
                        guard=_guard(memory_path, str(fm.get("entity_id") or ""))), ""
    if page_state == "unreadable":
        return None, "unreadable_page"   # never retired on a read error: the person (or a repair) looks at it
    if kind == "conflict" and str(fm.get("asks") or "") == "still":
        # "Are you still …?" (`still_questions`) asks the person whether a quiet fact about their own life holds: no
        # rule and no judge may assume it — only their own located words (part 1) settle it.
        return None, "needs_person"
    if kind == "clarification" and str(fm.get("asks") or "") == "sources":
        # G61 "Where to check" (ruling 36 D5): only the person's own located words giving that very link for this page
        # settle it; nothing else (no engine, no other rule) ever reads it.
        from api.services import source_proposals

        return source_proposals.settle_rule(memory_path, item_id, fm)
    from api.services import web_settle

    if kind in ("conflict", "clarification"):
        if web_settle.own_settings(fm):
            # Owner 2026-10-19: Cicada's own engine, schedule or plan switch is the system's to know — never asked.
            # Retired like a question whose subject is gone: moved to its record, no claim touched, one Sleep commit.
            return Decision(item_id, kind, "own_settings", None, answer="Cicada's own settings",
                            guard=_guard(memory_path, str(fm.get("entity_id") or ""))), ""
    if kind == "conflict" and web_settle.own_bookkeeping(str(fm.get("entity_id") or ""), str(fm.get("predicate") or "")):
        # Owner 2026-11-06: Cicada's own counters (a plan's usage, a count of its bank, its test results) are never asked
        # and never lead. Retired as `own_settings` is: no claim touched, one Sleep commit, undoable.
        return Decision(item_id, kind, "own_bookkeeping", None, answer="Cicada's own counters",
                        guard=_guard(memory_path, str(fm.get("entity_id") or ""))), ""
    if kind == "conflict" and prose_compare(fm):
        # G98 (2026-12-06): Stage 3 no longer raises these. Two descriptions of one page set side by side, under labels
        # the model coined with no claim behind either, are not two facts. The person's own newest words on one side
        # still settle it (`newest_words`, engine-free, never on a person's or the owner's page); anything else is
        # retired like `own_settings`, nothing written (the page and its claims stay as they are), one Sleep commit,
        # undoable. No judge picks between coined labels. A real disagreement about a fact is the claim layer's.
        said = _prose_said(memory_path, item_id, fm)
        if said is not None:
            return said, ""
        return Decision(item_id, kind, "prose_compare", None, answer="Not a question: two descriptions of one page",
                        guard=_guard(memory_path, str(fm.get("entity_id") or ""))), ""
    if kind == "followup":
        # Ruling 56 (owner 2026-11-04: "Yeah only projects I started."): one asked before that rule is retired like a
        # question whose subject is gone, moved to its record, no claim touched, one Sleep commit. What it asked stays.
        from api.services import followups

        if not followups.on_started_project(memory_path, fm):
            return Decision(item_id, kind, "not_started", None, answer="Not asked: it is not one of your projects",
                            guard=_guard(memory_path, str(fm.get("entity_id") or ""))), ""
        return None, "needs_person"
    if kind == "merge_suggestion":
        return _merge_rule(memory_path, item_id, fm)
    if kind == "normalization":
        return _normalization_rule(item_id, fm)
    if kind == "decay":
        return _decay_rule(memory_path, item_id, fm, today)
    if kind == "conflict":
        return _conflict_rule(memory_path, item_id, fm)
    if kind == "clarification":
        known = known_already(memory_path, fm)
        if known is not None:
            return Decision(item_id, kind, "already_known", None, answer="Already on record",
                            guard=_guard(memory_path, known)), ""
        decided, why = passing_rule(memory_path, item_id, fm)
        if decided is None:
            described = already_described(memory_path, item_id, fm, markdown_parser.parse(path).body)
            if described is not None:
                return described, ""
            quiet = quiet_name_rule(memory_path, item_id, fm, today)
            if quiet is not None:
                return quiet, ""
        return decided, why
    return None, "needs_person"


# --------------------------------------------------------------------------- part 3: names said in passing


#: Part 3 (owner, 2026-10-17: "little things that are honestly not that big of a deal"). "Who or what is <name>?"
#: about a name with no page, said in ONE conversation and only in passing there — at most this many of its exchanges
#: name it (`promotion.exchanges`, the promotion rule's own unit; more than three would have made a page) — closes as
#: mentioned in passing: nothing is written about who or what it is, the name stays where it was (the index, the
#: pending store), and a later conversation that names it again may raise the question anew.
PASSING_EXCHANGES = 2
#: The person's own things whenever they come up: never assumed in passing.
_OWN_TYPES = frozenset({"project", "skill", "deadline"})
#: A person (or a name of no type) said in any of the person's own turns is never assumed in passing: their words
#: about someone mean that someone may be in their life (review B1: "Alice Example came over yesterday. She is my
#: sister.", "Hablé con Alice Example ayer", "Talked to Alice Example today" — a pronoun dropped, a relation one
#: sentence away). Only a person named in an agent's text, or in a document's metadata, may be.
_PERSON_LIKE = frozenset({"person", ""})
#: A company or a place: the relation and first-person checks read the whole turn that names it and the turns beside
#: it, never only the name's own sentence.
_TURN_CHECKED = frozenset({"company", "location"})
#: First-person words, and the Spanish verb forms that carry the person without a pronoun ("tengo cena en …").
_FIRST_PERSON = frozenset("""i me my mine myself we us our ours ourselves yo mi mis conmigo nosotros nosotras nuestro
nuestra nuestros nuestras tengo voy fui estoy estuve hable trabajo trabaje vivo vivi quiero necesito hice tuve sali
comi llegue visite conoci vamos fuimos estamos tenemos""".split())
#: Relation words beyond `role_people.ROLE_WORDS` (which names one relation each): a group of the person's, and the
#: relations the role list does not name (review B1: "your teammate …").
_GROUP_RELATIONS = frozenset("""family familia parents padres relative relatives pariente parientes in-laws
suegro suegra teammate bandmate labmate officemate cofounder buddy pal mate bro sis bestie partner coworker colleague
boss roommate client intern stepbrother stepsister grandparent fiance girlfriend boyfriend colega socio socia
companero companera jefe jefa novio novia amigo amiga primo prima tio tia cunado cunada sobrino sobrina nieto nieta
vecino vecina compa pareja""".split())
#: Episodes the lexical index is asked for, per spelling, to tell one conversation from several.
PASSING_SEARCH = 8


def _relation_words() -> frozenset[str]:
    from api.services import role_people, text_fold

    out = set()
    for word in role_people.ROLE_WORDS | _GROUP_RELATIONS:
        folded = text_fold.words(word)
        if len(folded) == 1:
            out.add(folded[0])
    return frozenset(out)


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]


def _words(text: str) -> list[str]:
    from api.services import text_fold

    return text_fold.words(text)


#: A relation counts only when it is someone's (review, 2026-10-17: "a decades-old family spot" is no relation): a
#: possessive right before it, or one word before ("my older sister", "your teammate", "con mi primo", "X is my …").
_POSSESSIVES = frozenset("""my your our his her their mi mis tu tus su sus nuestro nuestra nuestros nuestras vuestro
vuestra vuestros vuestras""".split())
#: What a saved page carries that is no one's words: links, and its metadata lines (``url: …``, ``folder: …``).
_URL = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
_META_LINE = re.compile(r"(?im)^\s*(?:url|link|links|folder|origin|source|saved|saved_at|added|date|tags?|domain|site|"
                        r"query|search|channel|playlist|id|guid|feed|visited|visit_count|author|byline)\s*:.*$")


def _prose(text: str) -> str:
    """Words someone wrote: links and metadata lines dropped (review: ``…&client=safari`` is no client)."""
    return _URL.sub(" ", _META_LINE.sub(" ", text or ""))


def _relation_in(text: str, own: set[str]) -> bool:
    """A relation word tied to someone by a possessive (right before it, or one word before) — never one of the
    name's own words ("Example Teacher" is no teacher), never a link or a metadata line."""
    rel = _relation_words()
    words = _words(_prose(text))
    for i, w in enumerate(words):
        if w in own or not (w in rel or (w.endswith("s") and w[:-1] in rel)):
            continue
        if (i >= 1 and words[i - 1] in _POSSESSIVES) or (i >= 2 and words[i - 2] in _POSSESSIVES):
            return True
    return False


def _about_self(text: str) -> bool:
    return bool(set(_words(_prose(text))) & _FIRST_PERSON)


def _saved_item(ep_fm: dict, spans) -> bool:
    """A saved item, not a conversation: no turn marker anywhere (nothing a person typed as a turn), and its own
    record says a saving door wrote it (``authorship.is_saved``)."""
    if any(getattr(t, "marker", None) is not None for t in spans):
        return False
    return authorship.is_saved(ep_fm)


#: The saving doors — one list, `authorship`'s, which also makes a save's text the page's words for every reader.
saved_origin = authorship.saved_origin


#: Calendar entries: an event's title is the calendar's words (``entity_resolver.CARD_REFUSED_SOURCES``' rule).
_CALENDAR_ORIGINS = frozenset({"calendar", "calendar-local", "google-calendar"})
#: G219: a reminder is the person's own words but a list entry, not a conversation an agent can pick up or a skill's
#: grounding — a record like a calendar entry.
_RECORD_ORIGINS = _CALENDAR_ORIGINS | {"reminders-local"}


def record_origin(tag) -> bool:
    """A record, not a conversation: a saved item (:func:`saved_origin`), a calendar entry or a reminder. Neither grounds a skill
    nor is a conversation an agent can pick up (benchmarks/newuser, 2026-10-22)."""
    return str(tag or "").strip().lower() in _RECORD_ORIGINS or saved_origin(tag)


_CODE_SHAPE = re.compile(r"\w_\w|::|\(\)|->|^[$@]\w|^--?\w|^`.+`$")


def code_identifier(name: str) -> bool:
    """A name shaped like code — one token with an underscore, ``::``, ``()``, ``->``, a sigil or a flag dash, or
    wrapped in backticks (``<field_id>``, ``parse_rows()``). Never a capitalised brand ("GitHub", "iPhone"): case
    alone is never code."""
    raw = str(name or "").strip()
    return bool(raw) and not any(c.isspace() for c in raw.strip("`")) and bool(_CODE_SHAPE.search(raw))


#: ``realpath → (entities stamp, folded names and aliases of every page)``: one listing per change of the folder.
_PAGE_NAMES: dict[str, tuple[Any, frozenset[str]]] = {}


def _page_names(memory_path: Path) -> frozenset[str]:
    key = os.path.realpath(memory_path)
    stamp = bank_index.dir_stamp(Path(memory_path), "entities")
    hit = _PAGE_NAMES.get(key)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    names: set[str] = set()
    for entry in bank_index.files(Path(memory_path), "entities"):
        names |= _names(entry.frontmatter or {})
        names.add(_fold_name(entry.stem.replace("-", " ")))
    out = frozenset(n for n in names if n)
    _PAGE_NAMES[key] = (stamp, out)
    return out


def _owner_pages_name(memory_path: Path, full: dict) -> bool:
    from api.services import inbox_ask_gate

    for entry in bank_index.files(Path(memory_path), "entities"):
        if _is_owner_page(entry.frontmatter):
            try:
                if inbox_ask_gate.named_in(full, entry.body()):
                    return True
            except Exception:  # noqa: BLE001 — an unreadable owner page: nothing is assumed
                return True
    return False


def _from_messages(ep_fm: dict) -> bool:
    """A texted conversation — Messages, WhatsApp or Telegram (`chat_live.CHAT_ORIGINS`)."""
    from api.services import chat_live

    return bool(chat_live.CHAT_ORIGINS & {str(ep_fm.get("source") or ""), str(ep_fm.get("origin") or "")})


def _search(memory_path: Path, names: list[str], per_name: int) -> list[str] | None:
    """The bank's conversations the lexical index finds by these spellings (words only, no model); ``None`` when the
    index cannot be read."""
    from api.services import search_index, search_service

    try:
        # Read fresh, inline: a conversation this batch just committed counts ("said again" must never be missed).
        search_index.ensure_fresh(memory_path, wait=True, max_age_s=0)
    except Exception as exc:  # noqa: BLE001
        logger.info(f"inbox tend: record index unavailable ({type(exc).__name__})")
    out: list[str] = []
    for name in names[:3]:
        try:
            hits = search_service.search(memory_path, name, kinds=("episode",), mode="prefix",
                                         per_kind=per_name).results
        except Exception as exc:  # noqa: BLE001 — a derived index never fails a settle
            logger.info(f"inbox tend: record search unavailable ({type(exc).__name__})")
            return None
        out += [str(h.episode_id or h.id) for h in hits if str(h.episode_id or h.id or "").startswith("ep_")]
    return out


def _other_conversations(memory_path: Path, full: dict, source: str) -> list[str] | None:
    """The bank's other conversations whose own text names it (each confirmed on its text, whole words); ``None``
    when the index cannot be read — nothing is assumed then."""
    from api.services import evidence, inbox_ask_gate

    found = _search(memory_path, inbox_ask_gate.names(full), PASSING_SEARCH)
    if found is None:
        return None
    out = []
    for eid in dict.fromkeys(found):
        if eid != source and inbox_ask_gate.named_in(full, evidence.source_text(Path(memory_path), eid) or ""):
            out.append(eid)
    return out


def passing_rule(memory_path: Path, item_id: str, fm: dict) -> tuple[Decision | None, str]:
    """``in_passing`` for a clarification about a name said once in passing, or ``(None, why it stays)``. Engine-free:
    the item, the raising conversation's own text, the page names and the lexical index. Never a name with a page,
    one of the person's own things (a project, a skill, a deadline), a relation question ("What's the name of your
    <relation>?"), a person said in any of the person's own turns, a relation word in the turn that names a person,
    company or place or the turns beside it ("your teammate …"), a company or place beside the person's words about
    themselves, a name on the owner's page, or anything from a Messages chat.
    A code identifier (``<field_id>``) is assumed however many conversations name it: who or what it is is the code."""
    from api.services import evidence, inbox_ask_gate, promotion, role_people

    if (str(fm.get("asks") or "") or fm.get("owner_role") or fm.get("why_asked")
            or str(fm.get("uncertainty_type") or "") == role_people.UNCERTAINTY):
        return None, "needs_person"   # a relation's name, or a question asked on purpose (G239): only the person knows it
    name = str(fm.get("entity_name") or fm.get("entity_mention") or "").strip()
    if not name:
        return None, "needs_person"
    typ = _type_of({}, str(fm.get("suggested_classification") or ""))
    if typ in _OWN_TYPES:
        return None, "own_type"
    full = inbox_ask_gate.with_page_names(memory_path, fm)
    entity_id = str(fm.get("entity_id") or "")
    if _page(memory_path, entity_id) is not None or set(inbox_ask_gate.names(full)) & _page_names(memory_path):
        return None, "needs_person"   # a page holds it: what it is belongs to the page (and move 3)
    source = str(fm.get("source_episode") or "")
    doc = evidence.source_document(Path(memory_path), source) if source else None
    if doc is None:
        return None, "unmeasured"     # the conversation that raised it cannot be read: nothing to judge "passing" by
    ep_fm, text = doc
    if _from_messages(ep_fm):
        return None, "messages"
    if not inbox_ask_gate.named_in(full, text):
        return None, "unmeasured"
    gaps = evidence.gap_ranges(ep_fm, text)
    spans = evidence.turns(text, override=authorship.of(ep_fm), gaps=gaps)
    saved = _saved_item(ep_fm, spans)    # a saved page's title, link or byline is no one's own words
    turns: list[tuple[bool, str]] = []   # (the person's own turn, its words), in order
    for t in spans:
        mine = t.role in promotion.person_kinds(ep_fm) and not saved   # an agent's note is `assistant` (ruling 50)
        turns.append((mine, text[t.content_start:t.end]))
    named = [i for i, (_mine, words) in enumerate(turns) if inbox_ask_gate.named_in(full, words)]
    code = code_identifier(name) and typ not in _PERSON_LIKE
    if typ in _PERSON_LIKE and any(turns[i][0] for i in named):
        return None, "persons_words"   # someone the person named in their own words may be in their life
    own = {w for n in inbox_ask_gate.names(full) for w in n.split()}
    if typ in _PERSON_LIKE | _TURN_CHECKED:
        window = sorted({j for i in named for j in (i - 1, i, i + 1) if 0 <= j < len(turns)})
        if any(_relation_in(turns[j][1], own) for j in window):
            return None, "relation"
        if typ in _TURN_CHECKED and not code and any(turns[j][0] and _about_self(turns[j][1]) for j in window):
            return None, "about_self"
    elif any(_relation_in(s, own) for i in named for s in _sentences(turns[i][1])
             if inbox_ask_gate.named_in(full, s)):
        return None, "relation"
    if _owner_pages_name(memory_path, full):
        return None, "owners_page"
    if not code:
        units = promotion.exchanges(text, override=authorship.of(ep_fm), gaps=gaps, persons=promotion.person_kinds(ep_fm))
        if sum(1 for _p, whole in units if inbox_ask_gate.named_in(full, whole)) > PASSING_EXCHANGES:
            return None, "said_more"
    others = _other_conversations(memory_path, full, source)
    if others is None:
        return None, "unmeasured"
    if others and not code:
        return None, "named_again"
    for eid in others:
        doc = evidence.source_document(Path(memory_path), eid)
        if doc is not None and _from_messages(doc[0]):
            return None, "messages"
    return Decision(item_id, "clarification", "in_passing", {"action": "dismiss"},
                    answer="Code, mentioned in passing" if code else "Mentioned in passing",
                    guard=_guard(memory_path, entity_id)), ""


def quiet_name_rule(memory_path: Path, item_id: str, fm: dict, today: str | None = None) -> Decision | None:
    """Ruling 105 (3) (owner 2026-12-07): a "what is X?" about a name with no page, asked
    :data:`fading_close.QUIET_DAYS` ago or more, that no conversation has said for as long, is dropped (``name_quiet``,
    the person's own dismiss: nothing is written about who or what it is, the name stays in its conversations and the
    pending store, where recall finds it). Stage 2 raises it again when a conversation names it. Never a relation's
    name, a meeting voice or any other ``asks`` question, and never a name a page holds. Engine-free: the item, the
    page names and the lexical index; a name its own conversation does not say (a label made for it), an index that
    cannot be read, or a name said in too many conversations to date them all, drops nothing."""
    from api.services import episode_ids, evidence, fading_close, inbox_ask_gate, role_people

    if (str(fm.get("asks") or "") or fm.get("owner_role") or fm.get("why_asked")
            or str(fm.get("uncertainty_type") or "") == role_people.UNCERTAINTY):
        return None
    if not str(fm.get("entity_name") or fm.get("entity_mention") or "").strip():
        return None
    now = date.fromisoformat(today) if today else date.today()
    waited = fading_close.days_since(str(fm.get("created_date") or ""), now)
    if waited is None or waited < fading_close.QUIET_DAYS:
        return None
    full = inbox_ask_gate.with_page_names(memory_path, fm)
    entity_id = str(fm.get("entity_id") or "")
    if _page(memory_path, entity_id) is not None or set(inbox_ask_gate.names(full)) & _page_names(memory_path):
        return None
    source = str(fm.get("source_episode") or "")
    if not source or not inbox_ask_gate.named_in(full, evidence.source_text(Path(memory_path), source) or ""):
        return None   # its own conversation does not say it (a label made for it): nothing would find it once dropped
    others = _other_conversations(memory_path, full, source)
    if others is None or len(others) >= PASSING_SEARCH:
        return None
    days = [parsed[0] for eid in [source, *others] if (parsed := episode_ids.parse_episode_id(eid)) is not None]
    if not days or episode_ids.parse_episode_id(source) is None:
        return None   # no dated conversation it was raised in: nothing to measure the quiet from
    quiet = fading_close.days_since(max(days), now)
    if quiet is None or quiet < fading_close.QUIET_DAYS:
        return None
    return Decision(item_id, "clarification", fading_close.NAME_QUIET, {"action": "dismiss"},
                    answer="Not said since", guard=_guard(memory_path, entity_id))


# --------------------------------------------------------------------------- part 3: a label conflict's newest words


#: A sentence carrying one of these is not a plain statement of one side ("no longer on …", "from … to …",
#: "should we use … or …"): never read mechanically — the judge may read it.
_HEDGES = _NEGATIONS | frozenset("""instead rather off from than vs versus or either whether maybe might perhaps
considering thinking consider should could would if unless until planning plan""".split())
#: Read on the RAW sentence (``text_fold.words`` splits "can't" into "can t"): a negation, a modal or an avoidance makes
#: a sentence no plain statement of a side (review B2: "Alpha Project can't use cluster-b", "Avoid cluster-b for …").
_RAW_UNCLEAR = re.compile(
    r"(?i)(?<!\w)(?:\w+n't|can|cannot|could|would|should|must|may|might|will|not|never|no longer|no|none|stop\w*|"
    r"avoid\w*|instead of|except|without|unless|nunca|ya no|sin|en vez de|en lugar de|evit\w*|dej\w* de|tampoco)(?!\w)")


def _plain(sentence: str) -> bool:
    return not _RAW_UNCLEAR.search(sentence.replace("\u2019", "'").replace("\u2018", "'"))


#: The plain placements a label may follow for the mechanical path (re-review, 2026-10-17: a blocklist keeps leaking —
#: "dropped", "ditched", "abandoned", "shut down" — so only these say "it is on X now"); anything else is the judge's.
_PLACEMENTS = tuple(tuple(p.split()) for p in (
    "is on", "runs on", "is running on", "uses", "is using", "moved to", "switched to", "migrated to", "now on",
    "lives on", "is at", "corre en", "esta en", "usa", "se movio a", "paso a", "ahora en"))


def _placed(folded: str, phrases: list[str]) -> bool:
    """Does a phrase of the label directly follow a plain placement ("is on cluster-b", "corre en cluster-b")?"""
    words = folded.split()
    for phrase in phrases:
        pw = phrase.split()
        if any(tuple(pw[:len(p)]) == p for p in _PLACEMENTS):
            starts = [i for i in range(len(words) - len(pw) + 1) if words[i:i + len(pw)] == pw]
            if starts:
                return True   # the label says its own placement ("Runs on alpha-os")
        for i in range(len(words) - len(pw) + 1):
            if words[i:i + len(pw)] == pw and any(tuple(words[max(0, i - len(p)):i]) == p for p in _PLACEMENTS):
                return True
    return False


#: How many conversations naming the subject are read for a label conflict, newest first.
MAX_LABEL_EPISODES = 24


@dataclass
class LabelLine:
    day: str
    episode: str
    order: int
    text: str
    keys: frozenset
    clear: bool


def _label_phrases(options: list[dict], subject: set[str]) -> dict[str, list[str]]:
    """``{option key: [folded phrases that state it]}`` — the whole label, and its distinctive run: from its first
    word no other label has (not a stop word, not the subject's own name) through the words after it, three
    characters or more ("Runs on alpha-os" vs "Runs on beta-os" → ``alpha os``)."""
    from api.services import text_fold

    words = {str(o.get("key")): _words(str(o.get("label") or "")) for o in options}
    out: dict[str, list[str]] = {}
    for key, ws in words.items():
        phrases = [" ".join(ws)] if ws else []
        others = set().union(*(set(w) for k, w in words.items() if k != key)) if len(words) > 1 else set()
        start = next((i for i, w in enumerate(ws) if w not in others and w not in text_fold.SUBJECT_STOPWORDS
                      and w not in subject), None)
        if start is not None:
            end = start + 1
            while end < len(ws) and ws[end] not in text_fold.SUBJECT_STOPWORDS:
                end += 1
            core = " ".join(ws[start:end])
            if len(core) >= 3 and core not in phrases:
                phrases.append(core)
        out[key] = [p for p in phrases if p]
    return out


def _phrases_for(subject_names: list[str], options: list[dict]) -> dict[str, list[str]]:
    return _label_phrases(options, {w for n in subject_names for w in n.split()})


def _states(phrases: dict[str, list[str]], folded: str) -> frozenset:
    """The option keys a folded sentence states, by whole-word phrase."""
    return frozenset(k for k, ps in phrases.items() if any(_phrase_in(p, folded) for p in ps))


def label_lines(memory_path: Path, fm: dict, options: list[dict]) -> list[LabelLine]:
    """Every sentence of the person's own (``kind: user`` turns, never an agent's saved note) that states a label of
    this conflict, in a turn that names its subject — across the conversations the page points at, the one that
    raised it and the ones the lexical index finds by the subject's spellings; newest conversation first, at most
    :data:`MAX_LABEL_EPISODES`. Engine-free."""
    from api.services import evidence, inbox_ask_gate

    full = inbox_ask_gate.with_page_names(memory_path, fm)
    subject_names = inbox_ask_gate.names(full)
    phrases = _phrases_for(subject_names, options)
    found = _search(memory_path, subject_names, RECORD_SEARCH_PER_NAME) or []
    candidates = [e for e in dict.fromkeys([str(fm.get("source_episode") or ""), *_pointed(memory_path, fm), *found])
                  if e and _day(e)]
    candidates.sort(key=lambda e: (_day(e), e), reverse=True)
    out: list[LabelLine] = []
    for eid in candidates[:MAX_LABEL_EPISODES]:
        doc = evidence.source_document(Path(memory_path), eid)
        if doc is None:
            continue
        ep_fm, text = doc
        turns = person_turns({"content": text, authorship.KEY: authorship.of(ep_fm),
                              "gaps": evidence.gap_ranges(ep_fm, text), "source": ep_fm.get("source")})
        order = 0
        for turn in turns:
            if not inbox_ask_gate.named_in(full, turn):
                continue
            for sentence in _sentences(turn):
                order += 1
                folded = " ".join(_words(sentence))
                keys = _states(phrases, folded)
                if not keys:
                    continue
                # Mechanical only when the sentence itself names the subject and says one side plainly (review B2:
                # "Alpha Project is wrapped up. Beta Example moved to cluster-b." never settles Alpha).
                clear = (len(keys) == 1 and not sentence.rstrip().endswith("?")
                         and not set(folded.split()) & _HEDGES and len(sentence) <= MAX_LINE_CHARS
                         and inbox_ask_gate.named_in(full, sentence) and _plain(sentence)
                         and _placed(folded, phrases[next(iter(keys))]))
                out.append(LabelLine(_day(eid), eid, order, sentence, keys, clear))
    return out


def _other_side_days(tied: dict[str, list], key: str) -> list[str]:
    return [_said(c) for k, found in tied.items() if k != key for c in found]


def newest_words(memory_path: Path, item_id: str, options: list[dict], tied: dict[str, list],
                 lines: list[LabelLine]) -> tuple[Decision | None, str]:
    """A label-only conflict settled by the person's newest words (part 3): the newest day any line of theirs states
    a side has only plain statements of ONE side; an older line of theirs (or a belief tied to another label) states
    another side, and nothing for another side is as new; the line is located exactly in their own turn. The winner
    rests on the person's own words, so the owner's-words rail (:func:`may_close`) holds by construction.
    ``needs_judge`` when lines exist but are not mechanical; ``labels_not_on_record`` when none state a side."""
    from api.services import evidence

    if not lines:
        return None, "labels_not_on_record"
    newest = max(ln.day for ln in lines)
    top = sorted((ln for ln in lines if ln.day == newest), key=lambda ln: (ln.episode, ln.order))
    keys = {k for ln in top for k in ln.keys}
    if len(keys) != 1 or not all(ln.clear for ln in top):
        return None, "needs_judge"
    key = next(iter(keys))
    other_days = _other_side_days(tied, key)
    if any(not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d or "") or d >= newest for d in other_days):
        return None, "needs_judge"   # a belief for another side is as new, or undated: not "newer than every other"
    if not (any(ln.day < newest and ln.keys - {key} for ln in lines) or other_days):
        return None, "needs_judge"   # nothing on the record ever said another side: no change to read
    pick = top[-1]
    quote = pick.text[:evidence.MAX_QUOTE_CHARS]
    if persons_span(memory_path, pick.episode, quote) is None:
        return None, "needs_judge"
    label = next((str(o.get("label") or "") for o in options if str(o.get("key")) == key), "")
    return Decision(item_id, "conflict", "newest_words", {"action": "resolve", "option_key": key}, answer=label,
                    quote={"episode": pick.episode, "quote": quote}), ""


# --------------------------------------------------------------------------- the engine


def _content(resp: Any) -> str:
    try:
        return str(resp["choices"][0]["message"]["content"] or "")
    except (TypeError, KeyError, IndexError):
        pass
    try:
        return str(resp.choices[0].message.content or "")
    except Exception:  # noqa: BLE001
        return ""


def _model_of(resp: Any) -> str | None:
    model = None
    try:
        model = resp["model"]
    except (TypeError, KeyError):
        model = getattr(resp, "model", None)
    return str(model) if model else None


def default_llm_fn(settings, *, sink: Callable[..., None] | None = None) -> Callable[..., Any]:
    """The engine Sleep resolved (or the person's chosen one, for the tidy): a blocking call, run off the loop.
    ``sink`` replaces the usage ledger (a dry run passes a no-op: it writes nothing)."""
    from api.services import providers

    model = (getattr(settings, "litellm_disambiguation_model", "") or None)
    from api.services.engine_select import CLI_MODES

    if str(getattr(settings, "llm_mode", "")).lower() in CLI_MODES:
        return providers.resolve_llm_fn(settings, stage=STAGE, is_async=False, sink=sink)
    from api.services.price_supplement import load_litellm
    litellm = load_litellm()

    return providers.resolve_llm_fn(settings, model=model, stage=STAGE, completion=litellm.completion, sink=sink)


async def _off_loop(fn: Callable[..., Any], *args, **kwargs) -> Any:
    """A judge or a record read (an ``async`` function here) on a worker thread, with a loop of its own for its one
    engine call. Around that call each is searches over the whole record and page parses: on the backend's loop, an
    inbox of 400 questions held every request for most of three minutes (2026-12-11). The caller still awaits one at a
    time, so nothing is decided in another order."""
    return await asyncio.to_thread(lambda: asyncio.run(fn(*args, **kwargs)))


async def _ask(llm_fn: Callable[..., Any], prompt: str) -> tuple[dict, str | None]:
    from api.services import json_parse

    resp = await asyncio.to_thread(llm_fn, messages=[{"role": "user", "content": prompt}],
                                   response_format={"type": "json_object"})
    return json_parse.parse_json_object_or(_content(resp), {}), _model_of(resp)


def _page_text(page: tuple[Path, dict, str] | None, fallback: str = "") -> str:
    from api.services.claims import strip_claims_block

    if page is None:
        return fallback[:MAX_PAGE_CHARS]
    _path, fm, body = page
    head = f"name: {fm.get('name') or _path.stem}\ntype: {fm.get('type') or ''}\n"
    return (head + strip_claims_block(body))[:MAX_PAGE_CHARS]


_SCEPTIC_TWO = ("You are the sceptical reader. A first reader called these two things (a part, a version, a product, an "
                "alternative, or unrelated). Look for any reason they are ONE thing before you answer: an abbreviation and "
                "its full name, a name with and without a suffix, two descriptions of the same thing. Say \"related\" or "
                "\"different\" only if you find none.\n\n")


async def judge_merge(memory_path: Path, path: Path, fm: dict, body: str, llm_fn) -> tuple[Decision | None, str]:
    """G21's judge, on one duplicate question: both pages' context, same / different / related / unsure.

    2026-12-06 (G21): the judge speaks Stage 2's vocabulary (`entity_relations`). Told only "a part is different", it read
    a feature beside its product, a version beside its line, a stage beside its project as ``unsure`` and named the
    relation in its own reason (111 of the owner's 133 judged questions stayed open that way), and two parts came back
    ``same`` (a stay inside a trip). Now:

    * ``same`` >= 0.9 joins (``judged_same``), never across two types; ``different`` >= 0.9 keeps them apart
      (``judged_different``), as before.
    * Two PAGES ``related`` >= 0.9 are kept apart as the person's "No, different" keeps them (``judged_related``).
    * A name with NO page that the judge reads as two things (``related`` or ``different``, >= ``TWO_READS_BAR``), and
      a second, sceptical read (looking for why they are one thing) reads as two things too, is retired with nothing
      written (``judged_two``): no join, nothing kept apart, its held lines as they were, so a later mention can still
      land on the whole through Stage 2's confirmed part reading (`_settle_unborn`). Stage 2 raises no question at all
      once its judge says related, and asks no confidence; two reads are the alias tending's standard
      (`alias_collisions`, measured 0 wrong on the owner's battery).
    * A relation the names contradict (`entity_relations.plausible`: "<x>" a part of "<x> Head") is unsure."""
    from api.services import entity_relations

    target = _page(memory_path, str(fm.get("merge_target_hint") or ""))
    if target is None:
        return None, "no_target"
    guard = _guard(memory_path, str(fm.get("entity_id") or ""), target[0].stem)   # what the judge reads, as read
    mention = _page(memory_path, str(fm.get("entity_id") or ""))
    if mention is not None and _split_apart(memory_path, mention[0].stem, target[0].stem):
        return None, "kept_apart"   # never a judge call on two pages the person split
    mention_text = _page_text(mention, f"name: {fm.get('entity_name') or ''}\n"
                                       f"type: {fm.get('suggested_classification') or ''}\n{body}")
    prompt = (
        "Two entries in one person's memory may name the SAME real-world thing. Entry A is a page of the memory; "
        "entry B is the name asked about. Read both and decide. Say \"same\" only when they are clearly one thing, "
        "\"different\" only when they are clearly two unrelated things, and \"related\" when they are two things and "
        "B stands to A in one of these ways, naming it as \"relation\":\n" + entity_relations.PROMPT_LINES +
        "A part is never the same as its whole, a product never the same as its maker, an alternative never the same "
        "as the original, one version never the same as the line it belongs to: those are \"related\", never "
        "\"same\" and never \"unsure\". Say \"unsure\" otherwise. Reply JSON {\"verdict\":\"same|different|related|"
        "unsure\",\"relation\":\"<one of the relations, only with related>\",\"confidence\":0..1,"
        "\"reason\":\"<one short line>\"}.\n\n"
        f"ENTRY A:\n{_page_text(target)}\n\nENTRY B:\n{mention_text}"
    )
    verdict, model = await _ask(llm_fn, prompt)
    word, confidence = _verdict(verdict)
    name = str(target[1].get("name") or target[0].stem)
    asked = str(fm.get("entity_name") or fm.get("entity_mention") or (mention[1].get("name") if mention else "") or "")
    reason = _reason(verdict)
    relation = None
    if word == "related":
        relation = entity_relations.relation_of(entity_relations.parse(word, verdict.get("relation")))
        if relation is not None and not entity_relations.plausible(relation, asked, name):
            return None, "unsure"   # read backwards: no verdict to act on
    if word == "same" and confidence >= JUDGE_THRESHOLD:
        mention_type = _type_of(mention[1] if mention else None, str(fm.get("suggested_classification") or ""))
        target_type = _type_of(target[1])
        if mention_type and target_type and mention_type != target_type:
            return None, "unsure"   # two types never join on a judge's word
        if mention is None and str(target[1].get("status") or "").lower() in ("archived", "dropped"):
            # A held name joined to a faded page leaves its lines on a page nobody sees (`name_revisit`'s rule too).
            return None, "unsure"
        return Decision(path.stem, "merge_suggestion", "judged_same",
                        {"action": "merge", "merge_target": target[0].stem}, answer=f"Same as {name}",
                        model=model, guard=guard, reason=reason), ""
    reject = {"action": "reject", "merge_target": target[0].stem}
    if word == "different" and confidence >= JUDGE_THRESHOLD:
        return Decision(path.stem, "merge_suggestion", "judged_different", reject, answer=f"Not the same as {name}",
                        model=model, guard=guard, reason=reason), ""
    if mention is not None:
        if word == "related" and confidence >= JUDGE_THRESHOLD:
            # The answer names no direction: the small judge reads "a part of" backwards often enough (a project "part
            # of" its own pull request, measured 2026-12-06) that the settled list would state it wrongly.
            rule = RELATED_RULE if relation is not None else "judged_different"
            return Decision(path.stem, "merge_suggestion", rule, reject, answer=f"Not the same as {name}",
                            model=model, guard=guard, reason=reason), ""
        return None, "unsure"
    if word not in ("related", "different") or confidence < TWO_READS_BAR:
        return None, "unsure"
    second, model_two = await _ask(llm_fn, _SCEPTIC_TWO + prompt)
    word_two, confidence_two = _verdict(second)
    if word_two not in ("related", "different") or confidence_two < TWO_READS_BAR:
        return None, "reads_disagree"
    return Decision(path.stem, "merge_suggestion", TWO_READS_RULE, None, answer=f"Not the same as {name}",
                    model=model if model == model_two else None, guard=guard, reason=reason), ""


def _reason(verdict: dict) -> str:
    from api.services import episode_scrub

    text = " ".join(str(verdict.get("reason") or "").split())[:MAX_REASON_CHARS]
    return episode_scrub.scrub(text)[0] if text else ""


def _verdict(verdict: dict) -> tuple[str, float]:
    word = str(verdict.get("verdict") or "").strip().lower()
    try:
        confidence = float(verdict.get("confidence") or 0)
    except (TypeError, ValueError):
        confidence = 0.0
    return word, confidence


def _evidence_lines(memory_path: Path, claim, limit: int = MAX_EVIDENCE_LINES) -> list[str]:
    """What a claim rests on, read through its spans (never a copy kept anywhere): at most two short lines."""
    from api.services import evidence

    out = []
    for ev in claim.evidence or []:
        if len(out) >= limit or not ev.is_span():
            continue
        text = evidence.source_text(Path(memory_path), ev.episode) or ""
        line = " ".join(text[ev.start:ev.end].split())[:240]
        if line:
            out.append(f"{evidence.whose_now(Path(memory_path), ev) or 'text'} said: {line}")
    return out


async def judge_conflict(memory_path: Path, path: Path, fm: dict, llm_fn) -> tuple[Decision | None, str]:
    """Owner, 2026-10-17: a conflict settles when the record clearly supports one side or one is clearly newer — never
    a machine's reading over the person's own words, never what only the person knows. A label-only conflict (no
    option carries a claim) is read through the claims its labels are tied to (:func:`label_claims`)."""
    from api.services.claims import parse_claims

    page = _page(memory_path, str(fm.get("entity_id") or ""))
    if page is None:
        return None, "judgement"
    guard = _guard(memory_path, page[0].stem)   # what the judge reads, as read
    all_claims = parse_claims(page[2])
    claims = {c.id: c for c in all_claims}
    options = [o for o in inbox_questions.normalize_options(fm.get("options")) if str(o.get("key")) not in _GENERIC_KEYS]
    label_only = len(options) >= 2 and not any(o.get("claim_id") for o in options)
    rows: list[tuple[str, str, list]] = []
    words: list[LabelLine] = []
    tied: dict[str, list] = {}
    if label_only:
        tied = label_claims(options, all_claims, str(fm.get("predicate") or "description"))
        rows = [(str(o.get("key")), str(o.get("label") or ""), tied.get(str(o.get("key")), [])) for o in options]
        words = label_lines(memory_path, fm, options)
        if not any(found for _, _, found in rows) and not words:
            return None, "labels_not_on_record"
    else:
        for o in options:
            claim = claims.get(str(o.get("claim_id") or ""))
            if claim is not None:
                rows.append((str(o.get("key")), str(o.get("label") or ""), [claim]))
    if len(rows) < 2:
        return None, "judgement"
    lines = []
    for key, label, found in rows:
        if not label_only:
            claim = found[0]
            who = "the person's own words" if persons_words(claim, memory_path) else "read from elsewhere"
            lines.append(f"- option {key}: {label} (first said {claim.valid_from or 'unknown'}, last said "
                         f"{_said(claim) or 'unknown'}; {who})")
            lines += [f"    {ln}" for ln in _evidence_lines(memory_path, claim)]
            continue
        lines.append(f"- option {key}: {label}")
        if not found:
            lines.append("    (no belief on the record states this option)")
        for claim in found[:MAX_EVIDENCE_LINES]:
            who = "the person's own words" if persons_words(claim, memory_path) else "read from elsewhere"
            lines.append(f"    belief: {' '.join(str(claim.text or claim.object or '').split())[:240]} (first said "
                         f"{claim.valid_from or 'unknown'}, last said {_said(claim) or 'unknown'}; {who})")
            lines += [f"      {ln}" for ln in _evidence_lines(memory_path, claim)]
    tags: dict[str, str] = {}
    said_lines: list[str] = []
    for ln in sorted(words, key=lambda w: (w.day, w.episode, w.order), reverse=True)[:MAX_RECORD_LINES]:
        tag = next((t for t, e in tags.items() if e == ln.episode), None)
        if tag is None:
            tag = f"C{len(tags) + 1}"
            tags[tag] = ln.episode
        said_lines.append(f"[{tag}, {ln.day}] {' '.join(ln.text.split())}")
    said = ("\n\nThe person's own words that name an option (newest first, each tagged with its conversation and "
            "the day it was said):\n" + "\n".join(said_lines)) if said_lines else ""
    reply = ("{\"verdict\":\"<option key>|unsure\",\"confidence\":0..1,\"reason\":\"<one short line>\""
             + (",\"conversation\":\"<the tag of the person's line your pick rests on, or null>\","
                "\"quote\":\"<that line's words, copied character for character, or null>\"" if said_lines else "")
             + "}")
    prompt = (
        "A person's memory holds two or more beliefs that cannot all be true now. Decide which one the record "
        "supports, from the dates and what was said. Pick an option only when it is CLEARLY better supported or "
        "clearly the newer statement of something that changes over time. If the answer depends on something only "
        "the person can know (their plans, feelings, relationships, private life), or the record is thin, say unsure."
        f" Reply JSON {reply}.\n\n"
        f"Subject: {page[1].get('name') or page[0].stem} ({page[1].get('type') or 'unknown'})\n"
        f"Question: {fm.get('question') or fm.get('title') or ''}\n" + "\n".join(lines) + said
    )
    verdict, model = await _ask(llm_fn, prompt)
    word, confidence = _verdict(verdict)
    chosen = next((r for r in rows if r[0] == word), None)
    if chosen is None or confidence < JUDGE_THRESHOLD:
        return None, "unsure"
    quote = _judged_words(memory_path, fm, options, tied, words, tags, verdict, chosen[0]) if said_lines else None
    if not chosen[2] and quote is None:
        return None, "unsure"     # a side nothing on the record states is never picked
    losers = [c for k, _, found in rows if k != chosen[0] for c in found]
    if quote is None and not any(may_close(w, losers, memory_path) for w in chosen[2]):
        return None, "person"     # nothing but the person's own words overrules the person's own words
    return Decision(path.stem, "conflict", "judged_conflict", {"action": "resolve", "option_key": chosen[0]},
                    answer=chosen[1], quote=quote, model=model, guard=guard, reason=_reason(verdict)), ""


def _judged_words(memory_path: Path, fm: dict, options: list[dict], tied: dict[str, list], words: list[LabelLine],
                  tags: dict[str, str], verdict: dict, key: str) -> dict | None:
    """The person's line a judged label pick rests on, ``{"episode", "quote"}``, or ``None``: the judge named one of
    the tagged conversations, its words are located exactly in one of the person's own turns there, they state the
    picked label, and nothing for another side is as new — no line of theirs stating only another side on that day
    or later, no belief tied to another label said that day or later (or undated)."""
    from api.services import evidence, inbox_ask_gate

    eid = tags.get(str(verdict.get("conversation") or "").strip().strip("[]").split(",")[0].strip(), "")
    quote = inbox_ask_gate.clean_quote(str(verdict.get("quote") or ""), limit=evidence.MAX_QUOTE_CHARS)
    if not eid or not quote or persons_span(memory_path, eid, quote) is None:
        return None
    full = inbox_ask_gate.with_page_names(memory_path, fm)
    if key not in _states(_phrases_for(inbox_ask_gate.names(full), options), " ".join(_words(quote))):
        return None
    day = _day(eid)
    if any(ln.day >= day and key not in ln.keys for ln in words):
        return None
    if any(not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d or "") or d >= day for d in _other_side_days(tied, key)):
        return None
    return {"episode": eid, "quote": quote}


async def judge_fold(memory_path: Path, path: Path, fm: dict, llm_fn) -> tuple[Decision | None, str]:
    """A predicate fold settles only when the two labels mean the same; a changed meaning stays for the person."""
    from api.services.claims import parse_claims

    raw, canonical = str(fm.get("raw_predicate") or ""), str(fm.get("canonical_predicate") or "")
    guard = _guard(memory_path, str(fm.get("entity_id") or ""))   # what the judge reads, as read
    page = _page(memory_path, str(fm.get("entity_id") or ""))
    example = ""
    if page is not None:
        claim = next((c for c in parse_claims(page[2]) if c.id == str(fm.get("claim_id") or "")), None)
        example = f"\nAn example belief it was used in: {claim.text}" if claim is not None else ""
    prompt = (
        "A memory files relationships under labels. One label was filed under another. Say \"same\" only when the two "
        "labels mean the same relationship, so every belief under the first reads true under the second; "
        "\"different\" when the meaning changes; \"unsure\" otherwise. Reply JSON {\"verdict\":\"same|different|unsure\","
        f"\"confidence\":0..1,\"reason\":\"<one short line>\"}}.\n\nLabel: {raw}\nFiled under: {canonical}{example}"
    )
    verdict, model = await _ask(llm_fn, prompt)
    word, confidence = _verdict(verdict)
    if word != "same" or confidence < JUDGE_THRESHOLD:
        return None, "unsure" if word != "different" else "meaning_changes"
    return Decision(path.stem, "normalization", "judged_fold", {"action": "resolve", "option_key": "0"},
                    answer=f"{raw} is {canonical}", model=model, guard=guard, reason=_reason(verdict)), ""


async def judge_item(memory_path: Path, path: Path, fm: dict, body: str, llm_fn) -> tuple[Decision | None, str]:
    kind = str(fm.get("kind") or "")
    if kind == "merge_suggestion":
        return await judge_merge(memory_path, path, fm, body, llm_fn)
    if kind == "conflict":
        return await judge_conflict(memory_path, path, fm, llm_fn)
    if kind == "normalization":
        return await judge_fold(memory_path, path, fm, llm_fn)
    return None, "needs_person"   # a fading check is never judged (ruling 105): a rule settles it, or the person


# --------------------------------------------------------------------------- move 1: answered in conversation


def person_turns(episode: dict) -> list[str]:
    """The person's own turns of one conversation (``kind: user``), never an agent's, someone else's, or an agent's
    saved note (ruling 50: its turns are ``assistant``, ``authorship.of``)."""
    from api.services import evidence

    text = str(episode.get("content") or "")
    if not text:
        return []
    out = []
    for t in evidence.turns(text, override=authorship.of_episode(episode), gaps=episode.get("gaps") or ()):
        if t.role == "user":
            line = text[t.content_start:t.end].strip()
            if line:
                out.append(line)
    return out


def _cited_episodes(memory_path: Path, fm: dict) -> set[str]:
    """The conversations a question already rests on: the one that raised it and each option claim's evidence."""
    out = {str(fm.get("source_episode") or ""), *(str(e) for e in fm.get("source_episodes") or [])}   # a folded which-one question's too
    ids = {str(o.get("claim_id")) for o in inbox_questions.normalize_options(fm.get("options")) if o.get("claim_id")}
    if ids:
        for c in _claims_of(memory_path, fm):
            if c.id in ids:
                out |= {str(e.episode) for e in c.evidence or []}
    return {e for e in out if e}


def _claims_of(memory_path: Path, fm: dict) -> list:
    """The claims of the page a question is about, parsed once per version of the page (`claim_reads`): a memory asks a
    hundred questions about the page it says most about. Empty when there is no page, or none a parse can read."""
    from api.services import claim_reads
    from api.services.id_utils import resolve_entity_file

    page_id = str(fm.get("entity_id") or "")
    path = resolve_entity_file(Path(memory_path), page_id) if page_id else None
    try:
        return (claim_reads.page_claims(path) or []) if path is not None else []
    except Exception:  # noqa: BLE001
        return []


def _may_answer(memory_path: Path, fm: dict) -> Callable[[str], bool]:
    """Which of the person's lines could settle this question at all: a call is made only over those (2026-12-25; the first
    batch of a real night touched 137 open questions, and no line of 126 of them could have closed one).

    * a conflict: the line says one of the options, and a bare one beside its matter: the checks its answer has to pass
      anyway, over a part of the same line (:func:`answer_supported`, :func:`_says_the_matter`), so nothing that would have
      settled is left out;
    * a "same as?": the line names the other one too, by a name the two do not share ("Alex moved" says nothing about
      whether Alex is Alex Example);
    * "who or what is X?": the line, as it is shown, names X: words that do not are refused anyway (`subject_not_named`);
    * anything else: every line about it."""
    from api.services import inbox_ask_gate

    kind = str(fm.get("kind") or "")
    if kind == "conflict":
        choices = _conflict_choices(fm)
        options = [(choices[key], says) for key, says in _option_words(memory_path, fm, choices).items()]
        return lambda line: any(_says_option(said, *says) and _says_the_matter(fm, label, line)
                                for said in [_fold_name(line)] for label, says in options)
    if kind == "merge_suggestion":
        target = str(fm.get("merge_target_hint") or "")
        page = _page(memory_path, target)
        name = str((page[1].get("name") if page else "") or target)
        other = {"entity_id": target, "entity_name": name,
                 "aliases": [re.sub(r"\s*\([^)]*\)", "", name), *((page[1].get("aliases") or []) if page else [])]}
        if _fold_name(name) == _fold_name(fm.get("entity_name") or fm.get("entity_mention") or fm.get("entity_id")):
            return lambda line: False   # two of one name: no words of that name settle it (`same_name`)
        own = set(inbox_ask_gate.names(inbox_ask_gate.with_page_names(memory_path, fm)))
        apart = [n for n in inbox_ask_gate.names(other) if n not in own]
        if apart:
            return lambda line: inbox_ask_gate.named_in({"aliases": apart}, line)
    if kind == "clarification" and str(fm.get("asks") or "") != "name":
        full = inbox_ask_gate.with_page_names(memory_path, fm)
        return lambda line: inbox_ask_gate.named_in(full, line)
    return lambda line: True


def _conflict_choices(fm: dict) -> dict[str, str]:
    return {str(o.get("key")): str(o.get("label") or "") for o in inbox_questions.normalize_options(fm.get("options"))
            if str(o.get("key")) not in _GENERIC_KEYS}


def touched(memory_path: Path, episodes: list[dict], items: list[tuple[Path, dict, str]],
            *, today: str | None = None) -> list[tuple[Path, dict, str, list[str]]]:
    """``(item path, frontmatter, episode id, the person's lines about it)`` for each open question one of these
    conversations is about — by the ask gate's rule, over the person's own words."""
    from api.services import inbox_ask_gate

    today = today or date.today().isoformat()
    out = []
    convos = [(str(ep.get("id") or ""), person_turns(ep)) for ep in episodes]
    convos = [(eid, lines) for eid, lines in convos if eid and lines]
    for path, fm, _body in items:
        kind = str(fm.get("kind") or "")
        if kind not in CONVERSATION_KINDS or _blocked(fm, today) or str(fm.get("asks") or "") in ("sources", "speaker"):
            continue   # taken back, or put off by the person (a where-to-check question: its own rule only)
        full = inbox_ask_gate.with_page_names(memory_path, fm)
        cited = may = None
        for eid, lines in convos:
            ok, _why = inbox_ask_gate.relevant(full, "\n".join(lines))
            if not ok:
                continue
            cited = _cited_episodes(memory_path, fm) if cited is None else cited
            if eid in cited:
                continue   # the conversation that raised it never answers it
            may = may or _may_answer(memory_path, fm)
            about = [ln for ln in lines if inbox_ask_gate.named_in(full, ln)] or lines
            about = [ln for ln in (ln[:MAX_LINE_CHARS] for ln in about) if may(ln)]
            if about:
                out.append((path, fm, eid, about[-MAX_LINES:]))
                break
    return out


def _followup_choices(memory_path: Path, fm: dict) -> tuple[dict[str, str], str, str]:
    """``(choices, question, last heard day)`` for a follow-up, served as the app serves it — only the answers Sleep
    may take (:data:`FOLLOWUP_KEYS`). Empty choices when its claim is gone or settled."""
    from api.services import inbox_service
    from api.services.claims import parse_claims

    page = _page(memory_path, str(fm.get("entity_id") or ""))
    if page is None:
        return {}, "", ""
    try:
        claims = parse_claims(page[2])
        served, _human = inbox_service.followup_synthesis(fm, claims, date.today().isoformat())
    except Exception:  # noqa: BLE001 — a gone claim: nothing to answer
        return {}, "", ""
    allowed = FOLLOWUP_KEYS.get(str(fm.get("predicate") or ""), ())
    choices = {str(o.get("key")): str(o.get("label") or "") for o in served.get("options") or []
               if str(o.get("key")) in allowed}
    claim = next((c for c in claims if c.id == str(fm.get("claim_id") or "")), None)
    return choices, str(served.get("question") or ""), (_said(claim) if claim is not None else "")


def _question_prompt(memory_path: Path, fm: dict, lines: list[str], *,
                     tagged: bool = False, latest: bool = False, held: str = "") -> tuple[str, dict[str, str]]:
    """The engine's prompt for one question over the person's own lines, and the option keys it may answer with.
    ``tagged``: each line starts with its conversation's tag (``[C1, <day>]``) and the reply names the tag. ``latest``: the
    lines are in the order said, and where two disagree the later one is the answer. ``held``: what a "who or what is it?"
    was asked with (:func:`_already_held`)."""
    kind = str(fm.get("kind") or "")
    name = str(fm.get("entity_name") or fm.get("entity_mention") or fm.get("entity_id") or "")
    choices: dict[str, str] = {}
    question = str(fm.get("question") or fm.get("title") or f"About {name}")
    if kind == "conflict":
        choices = _conflict_choices(fm)
        how = ("Pick the option their words state. Options:\n"
               + "\n".join(f"- {k}: {v}" for k, v in choices.items()))
    elif kind == "followup":
        choices, served, _heard = _followup_choices(memory_path, fm)
        question = served or question
        how = ("Pick the option their words state about how it went. Options:\n"
               + "\n".join(f"- {k}: {v}" for k, v in choices.items()))
    elif kind == "merge_suggestion":
        target = _page(memory_path, str(fm.get("merge_target_hint") or ""))
        other = str((target[1].get("name") if target else "") or fm.get("merge_target_hint") or "")
        choices = {"merge": f"{name} is {other}", "different": f"{name} is not {other}"}
        how = "Options:\n" + "\n".join(f"- {k}: {v}" for k, v in choices.items())
    elif str(fm.get("asks") or "") == "name":
        how = ("Give only the person's name, exactly as they wrote it, in \"answer\". If their words call the person "
               "only by a nickname or pet name, give that in \"answer\" and add \"nickname\": true.")
    else:
        # The answer is checked against the quote by the person's own words (`answer_supported`): so it is the quote's
        # own words, in the person's language, never a rewording of them (audit 2026-11-24: "Their sister, who is moving
        # to Valencia" from "Mi hermana Lucía se muda …" was refused, the question stayed for the person).
        how = (f"What the memory already holds about it: {held or 'nothing'}\n"
               "An answer adds to that: who or what it is (a role or a job, the kind of thing, whose it is), what they are to "
               "the person, or how the two know each other.\n"
               f"Give the answer in \"answer\": the words of that same line that say it, copied character for "
               f"character, in the person's own language and not reworded or translated (at most "
               f"{MAX_ANSWER_CHARS} characters).")
    numbered = "\n".join(lines if tagged else [f"{i + 1}. {ln}" for i, ln in enumerate(lines)])
    where = ("one line per turn, each tagged with its conversation and the day it was said"
             if tagged else "one line per turn")
    if latest:
        where += ", oldest first; where two disagree, answer from the later one"
    reply = ("{\"answered\": true|false, \"option\": \"<key>\"|null, \"answer\": \"<short>\"|null, "
             + ("\"conversation\": \"<the tag of the line you quote, e.g. C1>\", " if tagged else "")
             + "\"quote\": \"<the exact words from one line that answer it, copied character for character, at most "
               "200 characters>\"}")
    prompt = (
        "You read what a person said in their own conversations and decide whether THEIR OWN WORDS already answer "
        "one open question their memory holds. Answer only from their words: never infer, never guess, never use "
        "what you know. If the words do not plainly answer it, say answered=false.\n\n"
        f"Question: {question}\n{how}\n\nThe person's own words ({where}):\n{numbered}\n\n"
        f"Reply JSON {reply}."
    )
    return prompt, choices


def _already_held(path: Path, fm: dict) -> str:
    """What was known of X when "who or what is X?" was asked: the question's own text, never the page as it reads now. A
    run writes what it read before it reads the questions, so the page may hold the answer from the very line that gives it."""
    try:
        text = markdown_parser.parse(path).body
    except Exception:  # noqa: BLE001 - gone or unreadable: what its header kept
        text = ""
    return " ".join((text or str(fm.get("suggested_classification") or "")).split())[:MAX_HELD_CHARS] or "nothing"


def persons_span(memory_path: Path, episode_id: str, quote: str):
    """The person's own words, located: ``evidence.verify`` exact → whitespace → case (never fuzzy), in a ``user``
    turn — never an agent's saved note, whose turns are ``assistant`` (ruling 50, ``authorship.of``). ``None``
    otherwise."""
    from api.services import evidence

    if not quote or not episode_id:
        return None
    ev = evidence.verify(memory_path, episode_id, quote)
    if ev is None or not ev.is_span() or ev.kind != "user":
        return None
    return ev


#: Words an answer may carry that its quote need not ("a soldering station" ← "the soldering station on the desk").
_ANSWER_FILLER = frozenset("""a an the is are was were it its my our your his her their of to in on at
un una unos unas el la los las lo es son era fue mi mis su sus de del al en""".split())
#: A follow-up's answers are states, not values: the person's words must say the state, in one of these words (folded,
#: English and Spanish — the languages the bank is read in), or the option's own label.
_FOLLOWUP_WORDS = {
    "done": frozenset("""done finished finish completed complete shipped launched submitted delivered published passed
                      happened went terminado terminada termine hecho hecha listo lista acabe complete entregue""".split()),
    "still": frozenset("""still ongoing continuing continue keep keeping going sigo seguimos todavia aun
                       continuo continua""".split()),
    "stopped": frozenset("""stopped stop quit dropped abandoned paused ended deje dejamos pare paramos
                         abandone""".split()),
    "missed": frozenset("""missed late overdue slipped postponed delayed perdi tarde retrasado atrasado""".split()),
    "dropped": frozenset("""dropped cancelled canceled abandoned scrapped cancele cancelado cancelada
                         abandonado""".split()),
}


#: A name question answered only by a nickname (owner ruling 2026-10-27): not a settle — the page is titled by the
#: nickname and the question stays open (`_nickname`).
NICKNAME_RULE = "nickname_in_conversation"
NICKNAME_ACTION = "nickname"


def _nickname_known(memory_path: Path, fm: dict, nickname: str) -> bool:
    page = _page(memory_path, str(fm.get("entity_id") or ""))
    if page is None:
        return True   # nothing to title
    names = {_fold_name(page[1].get("name")), *(_fold_name(a) for a in page[1].get("aliases") or [])}
    return _fold_name(nickname) in names


def written_as_name(answer, quote: str) -> bool:
    """Did the person WRITE the answer as a name where they said it (2026-10-27)? A name question ("What's the name of
    your partner?") is answered by a name, and a word the person only calls someone by in passing — a nickname, a pet
    name, "send it to <nickname>" — is their word for the person but not the name the question asks. The rule, no
    model: in the quote, the answer starts with a capital letter, unless the person wrote nothing in that quote with a
    capital at all (someone who types everything lowercase). A name settle that fails it stays a question."""
    def bare(s) -> str:   # accents off, case kept: "José" is written as "Jose" is
        return "".join(c for c in unicodedata.normalize("NFD", str(s or "")) if not unicodedata.combining(c))

    text = bare(quote)
    if not any(ch.isupper() for ch in text):
        return True
    words = [w for w in bare(answer).split() if w]
    if not words:
        return False
    pattern = r"(?<!\w)" + r"\s+".join(re.escape(w) for w in words) + r"(?!\w)"
    return any(m.group(0)[:1].isupper() for m in re.finditer(pattern, text, flags=re.IGNORECASE))


def answer_supported(memory_path: Path, fm: dict, request: dict, quote: str, *, label: str = "") -> bool:
    """Do the person's own words SAY the answer taken from them? Located words that say something else never settle
    a question (review of #393: a run in the morning never named anyone's sister). No model — folded whole words:

    * a free ``answer``: every word of it but fillers is in the quote; a name question's (``asks: name``) answer as
      one whole phrase;
    * a conflict's option: its label's words are in the quote, or the object of the claim it stands for is;
    * a follow-up's option: the quote says that state (:data:`_FOLLOWUP_WORDS`) or the option's label.
    A merge or keep-apart answer from the person's words is left to its own rules (move 1 only)."""
    said = _fold_name(quote)
    if not said:
        return False
    words = set(said.split())
    action = str((request or {}).get("action") or "")
    if action == "answer":
        wanted = [w for w in _fold_name(request.get("answer")).split() if w not in _ANSWER_FILLER]
        if not wanted:
            return False   # an answer of fillers alone ("the") says nothing
        if str(fm.get("asks") or "") == "name":
            return (_phrase_in(" ".join(wanted), said) and written_as_name(request.get("answer"), quote)
                    and not name_or_thing.names_a_thing(memory_path, str(request.get("answer") or ""), quote))
        return all(w in words for w in wanted)
    if action != "resolve":
        return True
    kind, key = str(fm.get("kind") or ""), str(request.get("option_key") or "")
    if kind == "followup" and words & _FOLLOWUP_WORDS.get(key, frozenset()):
        return True
    return _says_option(said, *_option_words(memory_path, fm, {key: label})[key])


def _option_words(memory_path: Path, fm: dict, choices: dict[str, str]) -> dict[str, tuple[frozenset[str], str]]:
    """``{option key: (its label's words but fillers, the value of the claim it stands for)}``, folded: what a line has to
    say to state that option (:func:`_says_option`)."""
    held: dict[str, str] = {}
    if str(fm.get("kind") or "") == "conflict":
        ids = {str(o.get("key")): str(o.get("claim_id")) for o in inbox_questions.normalize_options(fm.get("options"))
               if o.get("claim_id")}
        if ids.keys() & choices.keys():
            wanted = set(ids.values())
            objects = {c.id: _fold_name(getattr(c, "object", "")) for c in _claims_of(memory_path, fm) if c.id in wanted}
            held = {key: objects.get(claim, "") for key, claim in ids.items()}
    return {key: (frozenset(w for w in _fold_name(label).split() if w not in _ANSWER_FILLER), held.get(key, ""))
            for key, label in choices.items()}


def _says_option(said: str, label: frozenset[str], held: str) -> bool:
    return bool(label and label <= set(said.split())) or bool(held and _phrase_in(held, said))


#: Words of a ``value-of-…`` label that name no matter by themselves.
_PLAIN_MATTER = frozenset("state status value current latest new number count total amount date time name type".split())


def _says_the_matter(fm: dict, label: str, quote: str) -> bool:
    """Is a bare option said of the thing asked about? "off", "live", "7" are said of anything: "theirs is off" closed what
    the state of another switch is (2026-12-25), and a model asked whether it does says yes one time in three. So for a
    ``value-of-<matter>`` conflict, an option of one or two words counts only in words that also name the matter. A longer
    option says what it is about."""
    from api.services import inbox_ask_gate

    predicate = str(fm.get("predicate") or "")
    if str(fm.get("kind") or "") != "conflict" or not predicate.startswith("value-of-") or len(_fold_name(label).split()) > 2:
        return True
    plain = {inbox_ask_gate.stem(w) for w in _PLAIN_MATTER}
    own = {inbox_ask_gate.stem(w) for name in inbox_ask_gate.names(fm) for w in name.split()}
    matter = {inbox_ask_gate.stem(w) for w in _fold_name(predicate[len("value-of-"):].replace("-", " ")).split()} - plain - own
    return not matter or bool(matter & {inbox_ask_gate.stem(w) for w in _fold_name(quote).split()})


def _answer_decision(memory_path: Path, path: Path, fm: dict, reply: dict, choices: dict[str, str],
                     episode_id: str, model: str | None, rule: str) -> tuple[Decision | None, str]:
    """The engine's reply → a decision, only on the person's own words located exactly in ``episode_id``."""
    from api.services import evidence, inbox_ask_gate

    if reply.get("answered") is not True:
        return None, "not_answered"
    quote = inbox_ask_gate.clean_quote(str(reply.get("quote") or ""), limit=evidence.MAX_QUOTE_CHARS)
    if persons_span(memory_path, episode_id, quote) is None:
        return None, "quote_not_found"   # the person's own spans, never a guess, never an agent's note
    kind = str(fm.get("kind") or "")
    words = {"episode": episode_id, "quote": quote}
    if kind in ("conflict", "followup"):
        key = str(reply.get("option") or "").strip()
        if key not in choices:
            return None, "no_option"
        request = {"action": "resolve", "option_key": key}
        if not answer_supported(memory_path, fm, request, quote, label=choices[key]):
            return None, "quote_says_otherwise"
        if not _says_the_matter(fm, choices[key], quote):
            return None, "matter_not_said"
        return Decision(path.stem, kind, rule, request, answer=choices[key], quote=words, model=model), ""
    if kind == "merge_suggestion":
        key = str(reply.get("option") or "").strip()
        target = str(fm.get("merge_target_hint") or "")
        if key not in choices or not target:
            return None, "no_option"
        if len({_fold_name(n) for n in choices["merge"].split(" is ", 1)}) == 1:
            return None, "same_name"   # "Alex is Alex": two of one name, which no words of that name tell apart
        request = ({"action": "merge", "merge_target": target} if key == "merge"
                   else {"action": "reject", "merge_target": target})
        return Decision(path.stem, kind, rule, request, answer=choices[key], quote=words, model=model), ""
    answer = " ".join(str(reply.get("answer") or "").split())[:MAX_ANSWER_CHARS]
    if not answer:
        return None, "no_answer"
    if str(fm.get("asks") or "") != "name" and not inbox_ask_gate.named_in(
            inbox_ask_gate.with_page_names(memory_path, fm), quote):
        return None, "subject_not_named"   # words that do not say X cannot, by themselves, say who or what X is
    if str(fm.get("asks") or "") == "name" and name_or_thing.names_a_thing(memory_path, answer, quote):
        return None, "names_a_thing"   # a company's or a product's name is nobody's: the question stays open
    if str(fm.get("asks") or "") == "name" and answer_supported(
            memory_path, {**fm, "asks": ""}, {"action": "answer", "answer": answer}, quote) and (
            reply.get("nickname") is True or not written_as_name(answer, quote)):
        # Owner ruling 2026-10-27: a nickname the person uses titles a page that has no name and stays its alias; the
        # name question stays open, so a name, when it comes, still takes the title.
        if _nickname_known(memory_path, fm, answer):
            return None, "nickname_known"
        return Decision(path.stem, kind, NICKNAME_RULE, {"action": NICKNAME_ACTION, "answer": answer},
                        answer=answer, quote=words, model=model), ""
    if not answer_supported(memory_path, fm, {"action": "answer", "answer": answer}, quote):
        return None, "quote_says_otherwise"   # the person's words, but not saying this answer
    return Decision(path.stem, kind, rule, {"action": "answer", "answer": answer},
                    answer=answer, quote=words, model=model), ""


async def read_answer(memory_path: Path, path: Path, fm: dict, episode_id: str, lines: list[str],
                      llm_fn) -> tuple[Decision | None, str]:
    """Ask the engine whether the person's lines answer the question; a decision only on their located words."""
    prompt, choices = _question_prompt(memory_path, fm, lines, held=_already_held(path, fm))
    reply, model = await _ask(llm_fn, prompt)
    d, why = _answer_decision(memory_path, path, fm, reply, choices, episode_id, model, "said_in_conversation")
    return await _confirmed(memory_path, path, llm_fn, fm, d, why)


async def _confirmed(memory_path: Path, path: Path, llm_fn, fm: dict, d: Decision | None,
                     why: str) -> tuple[Decision | None, str]:
    """An answer taken from the person's words is read twice (ruling 74a: a read is added where it buys accuracy). The
    first read copies the words and the code finds them; this one sees only the line, the question and the answer, and says
    what the line does. The code's own check cannot tell a line that answers from one that merely holds the words.

    * "who or what is X?": the line has to say who or what it is, of this X, and something not held already. Asked as one
      yes or no, "had a call with him, he sent me the exercise" passed as who somebody is (a real night, 2026-12-25), and
      "you run the X team" as what X is; so what the line does is asked for by name.
    * a picked option (a conflict, a "same as?", how something went), since 2026-12-25: that the line states that option of
      this very thing. "Theirs is off" had closed what the state of another switch is.

    A name question's nickname passes: it settles nothing."""
    action = str((d.request or {}).get("action") or "") if d is not None else ""
    if d is None or d.quote is None or action == NICKNAME_ACTION:
        return d, why
    head = ("A person wrote this line in one of their own conversations:\n\n"
            f"\"{d.quote.get('quote') or ''}\"\n\nOpen question about their memory: {_asked(memory_path, fm)}\n")
    if d.kind == "clarification" and str(fm.get("asks") or "") != "name":
        prompt = (
            f"{head}What the memory already holds about it: {_already_held(path, fm)}\n"
            f"Proposed answer: {d.answer}\n\n"
            "Judge the line by itself.\n"
            "\"says\": what it does with the subject of the question. \"what_it_is\": it states who or what the subject is: "
            "their role or job, what kind of thing it is, whose it is, what they are to the person or how the two know each "
            "other. \"what_happened\": it tells something the subject did, sent or said, or that was done with it. "
            "\"its_name\": it only gives or repeats what it is called, also with a word around it (\"the X team\" for X). "
            "\"mention\": the subject only comes up.\n"
            "\"same\": true only when nothing suggests the line may mean another one of that name.\n"
            "\"new\": false when what the memory already holds states that already, or the line does not say who or what the "
            "subject is; what it only leads one to expect is still new.\n"
            "Reply JSON {\"says\": \"what_it_is\"|\"what_happened\"|\"its_name\"|\"mention\", \"same\": true|false, "
            "\"new\": true|false}.")
        reply, _model = await _ask(llm_fn, prompt)
        ok = reply.get("says") == "what_it_is" and reply.get("same") is True and reply.get("new") is True
        return (d, why) if ok else (None, "answer_not_stated")
    named = str(fm.get("asks") or "") == "name"
    prompt = (
        f"{head}{_option_facts(memory_path, fm)}Proposed answer: {d.answer}\n\n"
        "Judge the line by itself.\n"
        "\"of\": in a few words, what the line says this of: which thing or person, and which matter.\n"
        "\"same\": true only when that is the very thing and the very matter the question asks about. False when it is "
        "another one, or when the line leaves open which one it means.\n"
        "\"states\": true only when the line plainly states the proposed answer. False when it only mentions the subject, or "
        "when the answer would have to be guessed. "
        + ("The question asks for a person's own name: the name of a company, a product, a project or a place, or of "
           "somebody else in the line, does not answer it. " if named else "") +
        "\nReply JSON {\"of\": \"<words>\", \"same\": true|false, \"states\": true|false}.")
    reply, _model = await _ask(llm_fn, prompt)
    return (d, why) if reply.get("states") is True and reply.get("same") is True else (None, "answer_not_stated")


def _option_facts(memory_path: Path, fm: dict) -> str:
    """The facts a conflict's options stand for, whole: its question may name the matter by a label nobody said."""
    ids = [str(o.get("claim_id")) for o in inbox_questions.normalize_options(fm.get("options")) if o.get("claim_id")]
    held = {c.id: c.text for c in _claims_of(memory_path, fm)} if ids and str(fm.get("kind") or "") == "conflict" else {}
    facts = [" ".join(str(held[i]).split())[:MAX_LINE_CHARS] for i in ids if held.get(i)]
    return "What the memory holds, one of which is true:\n" + "\n".join(f"- {f}" for f in facts) + "\n" if facts else ""


def _asked(memory_path: Path, fm: dict) -> str:
    """The question in the words it is put to the person in (a follow-up's are made when it is served, never stored)."""
    if str(fm.get("kind") or "") == "followup":
        return _followup_choices(memory_path, fm)[1]
    return str(fm.get("question") or fm.get("title") or f"About {fm.get('entity_name') or fm.get('entity_id') or ''}")


# --------------------------------------------------------------------------- move 3: answered anywhere in the record


def _day(episode_id: str) -> str:
    from api.services import episode_ids

    parsed = episode_ids.parse_episode_id(str(episode_id or ""))
    return parsed[0] if parsed else ""


def _record_floor(memory_path: Path, fm: dict) -> str | None:
    """The day the answering words must come strictly after: every side of a conflict (its option claims, or the
    claims its labels are tied to; the day it was raised when a side has none), a follow-up's last heard day; ``""``
    for a clarification (who or what something is does not go stale). ``None``: nothing can answer it."""
    from api.services.claims import parse_claims

    kind = str(fm.get("kind") or "")
    if kind == "clarification":
        return ""
    if kind == "followup":
        choices, _q, heard = _followup_choices(memory_path, fm)
        return heard or None if choices else None
    page = _page(memory_path, str(fm.get("entity_id") or ""))
    if page is None:
        return None
    try:
        claims = parse_claims(page[2])
    except Exception:  # noqa: BLE001
        return None
    by_id = {c.id: c for c in claims}
    options = [o for o in inbox_questions.normalize_options(fm.get("options")) if str(o.get("key")) not in _GENERIC_KEYS]
    if len(options) < 2:
        return None
    if any(o.get("claim_id") for o in options):
        sides = [[by_id[str(o.get("claim_id"))]] if str(o.get("claim_id") or "") in by_id else [] for o in options]
    else:
        tied = label_claims(options, claims, str(fm.get("predicate") or "description"))
        sides = [tied.get(str(o.get("key")), []) for o in options]
    def dated(day: str) -> bool:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", day or ""))

    days = [_said(c) for side in sides for c in side]
    if any(not side for side in sides):
        days.append(str(fm.get("created_date") or "")[:10])
    if not days or not all(dated(d) for d in days):
        return None   # a side with no date: "newer than every side" cannot be told, so the record never answers it
    return max(days)


def _record_cited(memory_path: Path, fm: dict) -> set[str]:
    """The conversations the question already rests on — the one that raised it, its option claims' evidence, a
    follow-up's thread, a label-only conflict's tied claims: never the answer to it."""
    from api.services.claims import parse_claims

    out = _cited_episodes(memory_path, fm)
    kind = str(fm.get("kind") or "")
    page = _page(memory_path, str(fm.get("entity_id") or "")) if kind in ("followup", "conflict") else None
    if page is None:
        return out
    try:
        claims = parse_claims(page[2])
    except Exception:  # noqa: BLE001
        return out
    if kind == "followup":
        claim = next((c for c in claims if c.id == str(fm.get("claim_id") or "")), None)
        found = [claim] if claim is not None else []
    else:
        options = [o for o in inbox_questions.normalize_options(fm.get("options"))
                   if str(o.get("key")) not in _GENERIC_KEYS]
        if any(o.get("claim_id") for o in options):
            return out   # a claim-backed conflict: its option claims' evidence is already counted above
        found = [c for side in label_claims(options, claims, str(fm.get("predicate") or "")).values() for c in side]
    for c in found:
        out |= {str(e.episode) for e in c.evidence or [] if getattr(e, "episode", "")}
        out |= {str(e) for e in (getattr(c, "source_episodes", None) or [])}
    return {e for e in out if e}


def _record_search(memory_path: Path, names: list[str]) -> list[str]:
    """The bank's conversations that say one of the subject's spellings, through the lexical index (the derived FTS
    index ``search_service`` serves recall and Ask from; words only — no embedding model inside Sleep)."""
    return _search(memory_path, names, RECORD_SEARCH_PER_NAME) or []


def _pointed(memory_path: Path, fm: dict) -> list[str]:
    """The conversations the subject's page points at — its claims' evidence and its ``source_episodes`` (the pointers
    Ask's source words follow, G118)."""
    from api.services.claims import parse_claims

    page = _page(memory_path, str(fm.get("entity_id") or ""))
    if page is None:
        return []
    out = [str(e) for e in (page[1].get("source_episodes") or [])]
    try:
        for c in parse_claims(page[2]):
            out += [str(e.episode) for e in c.evidence or [] if getattr(e, "episode", "")]
    except Exception:  # noqa: BLE001
        pass
    return out


def _served_fm(memory_path: Path, fm: dict) -> dict:
    """The question as the ask gate reads it: a follow-up's question and options are served at read, never stored."""
    if str(fm.get("kind") or "") != "followup":
        return fm
    choices, question, _heard = _followup_choices(memory_path, fm)
    return {**fm, "question": question,
            "options": [{"key": k, "label": v} for k, v in choices.items()]}


def record_lines(memory_path: Path, fm: dict) -> list[tuple[str, str, str]]:
    """``(tag, episode id, line)`` — the person's own lines that name the question's subject, across the whole record,
    newest conversation first; only conversations the ask gate finds about the question (``relevant``), never one the
    question rests on, never one said on or before :func:`_record_floor`. Empty: nothing to read (no engine call)."""
    from api.services import evidence, inbox_ask_gate

    floor = _record_floor(memory_path, fm)
    if floor is None:
        return []
    full = inbox_ask_gate.with_page_names(memory_path, _served_fm(memory_path, fm))
    cited = _record_cited(memory_path, fm)
    candidates = [e for e in dict.fromkeys(_pointed(memory_path, fm)
                                           + _record_search(memory_path, inbox_ask_gate.names(full)))
                  if e and e not in cited and _day(e) and _day(e) > floor]
    candidates.sort(key=lambda e: (_day(e), e), reverse=True)
    out: list[tuple[str, str, str]] = []
    may = _may_answer(memory_path, fm)
    convos = 0
    for eid in candidates:
        if convos >= MAX_RECORD_EPISODES or len(out) >= MAX_RECORD_LINES:
            break
        doc = evidence.source_document(Path(memory_path), eid)
        if doc is None:
            continue
        ep_fm, text = doc
        lines = person_turns({"content": text, authorship.KEY: authorship.of(ep_fm),
                              "gaps": evidence.gap_ranges(ep_fm, text), "source": ep_fm.get("source")})
        about = [ln for ln in lines if inbox_ask_gate.named_in(full, ln)]
        if not about or not inbox_ask_gate.relevant(full, "\n".join(about))[0]:
            continue
        about = [ln for ln in (" ".join(ln.split())[:MAX_LINE_CHARS] for ln in about) if may(ln)]
        if not about:
            continue
        convos += 1
        tag = f"C{convos}"
        for ln in about[-MAX_RECORD_LINES_PER_EPISODE:]:
            if len(out) < MAX_RECORD_LINES:
                out.append((tag, eid, ln))
    return out


#: ``(bank, question) → what move 3 last read for it and found no answer in``: the same lines are never sent to the
#: engine twice, so a drain's few reads move on to questions with something new on the record. In this process only
#: (ids and a hash; a restart reads each once more).
_RECORD_READ: dict[tuple[str, str], str] = {}
_NOT_ANSWERED = frozenset({"not_answered", "quote_not_found", "no_option", "no_answer", "quote_says_otherwise",
                           "answer_not_stated", "same_name", "subject_not_named", "matter_not_said"})


#: ``(bank, question) → (its file, the reader, {(conversation, line)})``: the lines `run_pass` read and found no answer
#: in, so neither move 3 nor the re-read of open questions (`question_revisit`, ruling 82), which come after it, reads
#: those alone again. In this process only, like the one above.
_LINES_READ: dict[tuple[str, str], tuple[bytes, str, frozenset]] = {}


def reader_of(settings) -> str:
    """Which engine and model :func:`default_llm_fn` reads with, so a later step can tell it would ask the same one."""
    from api.services import engine_select

    label = engine_select.engine_label(settings)
    small = str(getattr(settings, "litellm_disambiguation_model", "") or "") if label == "litellm" else ""
    return f"{label}:{small or engine_select.shown_model(settings)}"


def _all_read(memory_path: Path, path: Path, found: list, reader: str | None = None) -> bool:
    """Was every line of ``found`` already read for this question as it stands (and by ``reader``, when given)?"""
    question, by, lines = _LINES_READ.get(_record_key(memory_path, path), (b"", "", frozenset()))
    try:
        return (bool(lines) and (reader is None or by == reader) and question == path.read_bytes()
                and all((eid, line) in lines for _tag, eid, line in found))
    except OSError:
        return False


def _record_key(memory_path: Path, path: Path) -> tuple[str, str]:
    return os.path.realpath(memory_path), path.stem


async def read_record_answer(memory_path: Path, path: Path, fm: dict, llm_fn, *, lines: list | None = None,
                              memory: dict | None = _RECORD_READ, rule: str = "said_on_record",
                              latest: bool = False) -> tuple[Decision | None, str]:
    """Move 3 for one question: the person's own lines about it across the record, one engine call, and a decision
    only on their words located exactly in the conversation the reply names. ``not_on_record``: no engine call
    (nothing names it, or the same lines were already read without an answer)."""
    import hashlib

    guard = _guard(memory_path, str(fm.get("entity_id") or ""))   # the page whose claims and dates it reads, as read
    # ``lines``: the caller already searched (`question_revisit` keeps its own memory, outside every bank, and passes
    # ``memory=None`` so the in-process one never hides a read the stronger model should make).
    found = lines if lines is not None else await asyncio.to_thread(record_lines, memory_path, fm)   # off the loop
    if not found or (memory is not None and _all_read(memory_path, path, found)):
        return None, "not_on_record"
    if str(fm.get("kind") or "") == "followup" and not _followup_choices(memory_path, fm)[0]:
        return None, "not_on_record"
    episodes = {tag: eid for tag, eid, _ in found}
    lines = [f"[{tag}, {_day(eid)}] {line}" for tag, eid, line in found]
    seen = hashlib.sha256("\n".join([str(fm.get("kind") or ""), str(fm.get("question") or ""), *lines])
                          .encode("utf-8")).hexdigest()
    key = _record_key(memory_path, path)
    if memory is not None and memory.get(key) == seen:
        return None, "not_on_record"
    prompt, choices = _question_prompt(memory_path, fm, lines, tagged=True, latest=latest,
                                       held=_already_held(path, fm))
    reply, model = await _ask(llm_fn, prompt)
    d, why = None, "not_answered"
    if reply.get("answered") is True:
        episode_id = episodes.get(str(reply.get("conversation") or "").strip().strip("[]").split(",")[0].strip(), "")
        d, why = ((None, "quote_not_found") if not episode_id else
                  _answer_decision(memory_path, path, fm, reply, choices, episode_id, model, rule))
        d, why = await _confirmed(memory_path, path, llm_fn, fm, d, why)
    if d is not None:
        d.guard = guard
        if memory is not None:
            memory.pop(key, None)
    elif why in _NOT_ANSWERED and memory is not None:
        memory[key] = seen
    return d, why


# --------------------------------------------------------------------------- the one writer


def _head(memory_path: Path) -> str:
    proc = subprocess.run(["git", "-C", str(memory_path), "rev-parse", "-q", "--verify", "HEAD"],
                          capture_output=True, text=True, encoding="utf-8")
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _record(fm: dict, d: Decision, by: str, evidence_span: dict | None, engine: str | None = None) -> dict:
    rec = {
        "group": GROUP, "at": _now(), "by": by, "by_kind": GROUP, "rule": d.rule,
        "reason": d.reason or RULES.get(d.rule, ""), "answer": d.answer, "entity_id": str(fm.get("entity_id") or ""),
        "entity_name": str(fm.get("entity_name") or fm.get("entity_mention") or ""),
        "predicate": str(fm.get("predicate") or ""),
    }
    if evidence_span:
        rec["evidence"] = evidence_span
    if d.spans:
        rec["evidence_spans"] = [dict(s) for s in d.spans]
    if d.found:
        rec["found"] = [dict(e) for e in d.found.get("evidence") or []]
        rec["trail"] = [dict(t) for t in d.found.get("trail") or []]
    why = decision_why_of(d, engine=engine)
    if why:
        rec["why"] = why
    return rec


def decision_why_of(d: Decision, *, engine: str | None = None) -> dict | None:
    """G118 slice 4: why Sleep decided, and which model — only when a model decided (``d.model``): its own line
    (``d.why``), else its ``reason``. An engine-free rule's fixed sentence is already the record's ``reason``."""
    from api.services import decision_why

    if d.rule == SAID_LATER:
        # The same ``closed_why`` Stage 3 leaves when it closes a value this way, the conversation as ``ref``.
        return decision_why.make(RULES[SAID_LATER], by=decision_why.RULE, at=date.today().isoformat(), rule=SAID_LATER,
                                 what="close", ref=d.spans[0]["episode"])
    if d.rule == silence_close.NEWEST:
        return decision_why.make(d.reason or RULES[d.rule], by=decision_why.RULE, at=date.today().isoformat(), rule=d.rule,
                                 what="close")
    if not d.model:
        return None
    return decision_why.make(d.why or d.reason, by=d.model, at=_now(), rule=d.rule, engine=engine)


def _now() -> str:
    from api.services import episode_ids

    return episode_ids.utc_now_iso()


def still_holds(memory_path: Path, d: Decision) -> bool:
    """Is the decision still what the bank says, now? Every page it read is as it was (``guard``), and an engine-free
    rule decides the same again. Asked inside the settle's own hold (Sleep's window or the tidy's admission)."""
    if not guard_holds(memory_path, d):
        return False
    if d.rule in silence_close.RULES:
        return silence_close.still_holds(memory_path, d)
    if d.rule == "full_name_one":
        # Ruling 74b (2026-11-24): a model read twice; what is re-checked here is everything that is not a reading.
        from api.services import full_name_join

        return full_name_join.still_holds(memory_path, d)
    if d.rule == "typo_one":
        # Ruling 74c (2026-11-24): the same, for one name spelled two ways.
        from api.services import typo_join

        return typo_join.still_holds(memory_path, d)
    if d.rule == "revisit_one":
        # Ruling 82 (2026-11-24): the same, for two pages the question revisit read against the whole record.
        from api.services import question_revisit

        return question_revisit.still_holds(memory_path, d)
    if d.rule in ("two_names_one", "two_names_apart"):
        from api.services import two_names

        return two_names.still_holds(memory_path, d)
    if d.rule == "which_one_read":
        # Ruling 83 (2026-11-26): the conversation where the name was said, read twice by the main model; the same question, the
        # same conversations and the picked page still a candidate.
        from api.services import which_one_reader

        return which_one_reader.still_holds(memory_path, d)
    if d.rule in ("revisit_same", "revisit_apart", "target_faded", "name_not_said"):
        # Ruling 82 (2026-11-24): the same, for a name with no page read against the page it was asked about.
        from api.services import name_revisit

        return name_revisit.still_holds(memory_path, d)
    if d.rule not in ENGINE_FREE and d.rule != SAID_LATER:
        return True
    path = _inbox(Path(memory_path)) / f"{d.item_id}.md"
    try:
        fm = markdown_parser.parse(path).frontmatter
    except Exception:  # noqa: BLE001
        return False
    if d.rule == "source_corrected":
        from api.services import revision_cascade

        return bool(d.basis) and revision_cascade.question_withdrawal(Path(memory_path), dict(fm), d.basis) is not None
    again = (said_later_decision(Path(memory_path), d.item_id, dict(fm)) if d.rule == SAID_LATER
             else policy(Path(memory_path), path, fm)[0])
    return again is not None and (again.rule, again.request) == (d.rule, d.request)


async def apply(memory_path: Path, settings, d: Decision, *, engine: str | None = None,
                decided_now: bool = False) -> bool:
    """Settle one question through the person's own resolver, as Sleep. The caller holds the bank (Sleep's window,
    or the tidy's per-item admission). True when it settled and committed; False leaves the question as it was.

    Inside a Sleep pass's :func:`batch`, a retire (nothing written but the question's move to its record) and an engine-free
    archive or dismiss whose files no other settle of the batch wrote are written now and committed with the pass's others
    (:func:`flush_sync`); any other settle commits the batch first, then alone.
    ``decided_now``: the caller decided ``d`` a moment ago inside the same hold, with nothing written in between (Sleep's
    policy pass), so an engine-free rule is not derived a second time; the pages it read are still checked (``guard``)."""
    from api.models.schemas import InboxResolveRequest
    from api.services import evidence, inbox_service

    memory_path = Path(memory_path)
    path = _inbox(memory_path) / f"{d.item_id}.md"
    if not path.exists() or not (memory_path / ".git").exists():
        return False
    raw = path.read_bytes()
    if d.fingerprint and raw != d.fingerprint:
        return False   # the question changed since it was read: it is read again next time
    if not (guard_holds(memory_path, d) if decided_now and d.rule in ENGINE_FREE else still_holds(memory_path, d)):
        return False   # a page it read changed since (a conversation, an edit, a Sleep batch): read again next time
    parsed = markdown_parser.parse(path)
    fm, body = dict(parsed.frontmatter), parsed.body
    span = None
    if d.quote:
        ev = persons_span(memory_path, d.quote["episode"], d.quote["quote"])
        if ev is None:
            return False
        span = {"episode": ev.episode, "start": ev.start, "end": ev.end}
    authors = [d.model] if d.model else ["cicada"]
    record_rel = f"inbox/{SETTLED_DIR}/{d.item_id}.md"
    record_path = memory_path / record_rel
    if record_path.exists():
        return False   # a settled question of this number already waits for its undo
    line = f"{record_rel}: created (source: {d.item_id}, trigger: {TRIGGER}:{d.rule})"
    # The record is written by the commit itself (after the resolver's dirty snapshot), so it rides in that commit.
    # A "same" merge folds the duplicate's page into the target (`fold_pages`): never a question gone, both pages left.
    found_rel = private_store.rel(d.found['episode']) if d.found else ""
    actor = inbox_actor.Actor(rule=d.rule, authors=authors, engine=engine if d.model else None,
                              extra_paths=[record_rel, *([found_rel] if found_rel else [])],
                              extra_lines=[line, *([f"{found_rel}: created (source: {d.item_id}, trigger: {TRIGGER}:{d.rule})"]
                                                   if found_rel else [])],
                              record=(record_path, {**fm, "settled": _record(fm, d, authors[0], span,
                                                                             engine if d.model else None)}, body),
                              fold_pages=bool(d.request and d.request.get("action") == "merge"), unsure=d.unsure,
                              why=decision_why_of(d, engine=engine if d.model else None))
    held = _BATCH.get()
    joins = False
    if held is not None and held.memory_path == memory_path:
        if d.request is None and not d.found:
            return await asyncio.to_thread(_retire_batched, held, path, fm, d, actor)
        joins = _joins(held, d, fm, actor)
        if not joins and not await asyncio.to_thread(flush_sync, held):
            return False   # the batch did not land (its retires were put back): nothing more is settled on top of it
    if d.request and d.request.get("action") == NICKNAME_ACTION:
        # Not a settle (ruling 41): no record, no Sleep actor, no answer quote set — its own commit (`_nickname`).
        try:
            return await asyncio.to_thread(_nickname, memory_path, path, d, settings)
        except Exception as exc:  # noqa: BLE001 — one question that will not settle never stops the others
            logger.info(f"inbox tend: {d.item_id} left for the person ({type(exc).__name__})")
            return False   # the guard put back what the title wrote (or could not read the tree: nothing was done)
    token = inbox_actor.set_actor(actor)
    found_quote = ([{"episode": d.found["episode"], "quote": d.found["evidence"][0]["quote"]}]
                   if d.found and d.found.get("evidence") else None)
    if d.rule in (SAID_LATER, silence_close.NEWEST) and d.spans:
        # Where the kept value was said: the kept claim's evidence span, and the day the earlier one closes.
        said = d.spans[0]
        text = evidence.source_document(memory_path, said["episode"])[1]
        found_quote = [{"episode": said["episode"], "quote": text[said["start"]:said["end"]],
                        "window": [said["start"], said["end"]]}]
    quote_token = inbox_service._ANSWER_QUOTE.set([d.quote] if d.quote else found_quote)
    try:
        # One picture of the tree, taken before the first file is touched and inside the same admitted write; every writer
        # of the settle reports what it wrote and a settle that does not commit puts back that and only that
        # (`settle_guard`). Nothing of the guard runs on the event loop: mark and restore are one worker thread's work.
        mine = [f"inbox/{d.item_id}.md", record_rel]
        if d.request is None:
            await asyncio.to_thread(_guarded_thread, memory_path, actor, mine, lambda: _retire(memory_path, path, fm, d, actor))
        elif joins and await asyncio.to_thread(_resolve_batched, held, actor, mine, fm, d, settings) != "apart":
            pass   # written, its commit the batch's (or skipped by its resolver and put back)
        elif joins:
            # It wrote a file another settle of the batch wrote: put back, so the batch lands first and it commits alone.
            if not await asyncio.to_thread(flush_sync, held):
                return False
            await asyncio.to_thread(_guarded_thread, memory_path, actor, mine, lambda: _resolve_page_locked(memory_path, d, settings))
        elif d.kind == "normalization":
            # Its resolver takes the page lock itself, in a thread of its own, so the resolver cannot run inside one
            # locked thread (the lock is a thread's). It awaits here, and the restore is a worker thread that takes the same
            # lock, so a task cancelled meanwhile waits out the resolver's thread before it puts anything back.
            mark = await asyncio.to_thread(_take_locked, memory_path, mine)
            with settle_guard.activate(mark):
                try:
                    await inbox_service._resolve_admitted(d.item_id, InboxResolveRequest(**d.request), settings, None)
                except BaseException as exc:
                    if mark.landed or actor.committed:
                        actor.committed = True   # the commit is a fact: a step after it that failed does not undo it
                        settle_guard.after_landing(exc)
                    else:
                        await asyncio.to_thread(_put_back_locked, memory_path, mark, actor)
                        raise
            if not (actor.committed or mark.landed):
                await asyncio.to_thread(_put_back_locked, memory_path, mark, actor)
            actor.committed = actor.committed or mark.landed
        else:
            await asyncio.to_thread(_guarded_thread, memory_path, actor, mine, lambda: _resolve_page_locked(memory_path, d, settings))
    except Exception as exc:  # noqa: BLE001 — one question that will not settle never stops the others
        logger.info(f"inbox tend: {d.item_id} left for the person ({type(exc).__name__})")
        return False   # the guard put back what the settle wrote (`settle_guard`); never a file it did not write
    finally:
        inbox_service._ANSWER_QUOTE.reset(quote_token)
        inbox_actor.reset(token)
    if not actor.committed or path.exists():
        return False   # skipped by its resolver: the guard has put back anything it wrote
    return True   # the resolver committed under Sleep's name (`git_service.commit_resolution_sync`)


def _take_locked(memory_path: Path, mine: list[str]) -> settle_guard.Mark:
    """The picture of the tree, under the bank's page lock, with the settle's own question and record declared."""
    from api.services import page_lock

    with page_lock.page_lock(memory_path):
        mark = settle_guard.take(memory_path)
        settle_guard.declare(mark, *mine)
        return mark


def _put_back_locked(memory_path: Path, mark: settle_guard.Mark, actor: inbox_actor.Actor) -> None:
    """Put back what a settle wrote that did not commit, under the page lock: a resolver's thread still writing (its task was
    cancelled) holds the lock, so this waits for it, and only then judges whether its commit landed."""
    from api.services import page_lock

    with page_lock.page_lock(memory_path):
        if not (actor.committed or mark.landed):
            settle_guard.put_back(mark)


def _guarded_thread(memory_path: Path, actor: inbox_actor.Actor, mine: list[str], work: Callable[[], Any]) -> None:
    """Run one settle's writes and commit in a worker thread under the bank's page lock (so an agent's page write waits
    for it), with the tree's picture taken inside that lock before the first write and what the settle wrote put back if it
    does not commit: it raised, it was told to stop, or its resolver skipped. Mark and restore are in the one thread, so a
    task that is cancelled meanwhile cannot restore under a write still running. A commit that landed is never taken back."""
    from api.services import page_lock

    with page_lock.page_lock(memory_path):
        mark = settle_guard.take(memory_path)
        settle_guard.declare(mark, *mine)
        with settle_guard.activate(mark):
            try:
                work()
            except BaseException as exc:
                if mark.landed or actor.committed:
                    actor.committed = True   # the commit is a fact: a step after it that failed does not undo it
                    settle_guard.after_landing(exc)
                    return
                settle_guard.put_back(mark)
                raise
            if not (actor.committed or mark.landed):
                settle_guard.put_back(mark)
            actor.committed = actor.committed or mark.landed


def _resolve_page_locked(memory_path: Path, d: Decision, settings) -> None:
    """The resolver, from its first page read through its own commit, under the bank's page lock (as the dedup sweep
    holds it across each merge): an agent's claim write admitted between the tidy's settles waits for it, and a merge
    never overwrites what that write put on either page. Runs in a worker thread with its own loop — the lock is a
    thread's, never held across the event loop's awaits; the actor and the person's words ride in the copied context."""
    from api.models.schemas import InboxResolveRequest
    from api.services import inbox_service, page_lock

    with page_lock.page_lock(memory_path):
        asyncio.run(inbox_service._resolve_admitted(d.item_id, InboxResolveRequest(**d.request), settings, None))


def _nickname(memory_path: Path, path: Path, d: Decision, settings) -> bool:
    """Title the question's page by the nickname the person's own words call them (owner ruling 2026-10-27), as one
    Sleep commit, under the page lock. The name question stays open and follows the page; a nickname exactly one other
    person page answers to raises "Is <A> the same as <B>?" — never a merge. Returns False when nothing changed."""
    from api.services import git_service, page_lock, role_people

    with page_lock.page_lock(memory_path):
        parsed = markdown_parser.parse(path)
        qfm = dict(parsed.frontmatter)
        page_id = str(qfm.get("entity_id") or "")
        if not (memory_path / "entities" / f"{page_id}.md").is_file() or _nickname_known(memory_path, qfm, d.answer):
            return False
        with settle_guard.guarded(memory_path):   # a commit that does not land puts every file back
            before = git_service.snapshot_dirty_sync(memory_path)
            owner_fm = role_people.owner_frontmatter(memory_path, settings)
            outcome = role_people.title_by_nickname(memory_path, page_id, d.answer, owner_fm)
            qfm["entity_id"], qfm["entity_name"] = outcome.page_id, d.answer
            markdown_parser.write(path, qfm, parsed.body)
            rel = path.relative_to(memory_path).as_posix()
            paths = [*outcome.paths, rel]
            others = role_people.same_name(memory_path, d.answer, exclude=outcome.page_id)
            if len(others) == 1:
                asked = role_people.ask_same(
                    memory_path, outcome.page_id, others[0],
                    f"You call this person {d.answer}, a name another person in this memory also goes by.")
                if asked:
                    paths.append(asked)
            bank_index.invalidate(memory_path)
            lines = [f"{p}: updated (source: {d.item_id}, trigger: {TRIGGER}:{d.rule})" for p in dict.fromkeys(paths)]
            message = git_service.build_commit_message(
                f"Titled by a nickname by Sleep {date.today().isoformat()}", lines,
                authors=[d.model] if d.model else ["cicada"])
            git_service.commit_touched_sync(memory_path, message, list(dict.fromkeys(paths)), before=before,
                                            kept_subject=f"Uncommitted edit kept apart {date.today().isoformat()}",
                                            kept_trigger="inbox/kept-apart")
    return True


def _retire(memory_path: Path, path: Path, fm: dict, d: Decision, actor: inbox_actor.Actor) -> None:
    """A question whose subject is gone: moved to its settled record, nothing else touched, one Sleep commit."""
    from api.services import git_service, telemetry

    rel = path.relative_to(memory_path).as_posix()
    before = git_service.snapshot_dirty_sync(memory_path)
    settle_guard.writing(path)
    path.unlink()
    settle_guard.wrote(path, None)
    inbox_actor.write_record(actor)
    bank_index.invalidate(memory_path, INBOX_SUBDIRS)   # only the question and its record moved
    lines = [f"{rel}: settled (source: {d.item_id}, trigger: {TRIGGER}:{d.rule})", *actor.extra_lines]
    message = git_service.build_commit_message(
        f"Inbox settled by Sleep ({d.kind}) {date.today().isoformat()}", lines, authors=actor.authors)
    git_service.commit_touched_sync(memory_path, message, [rel, *actor.extra_paths], before=before,
                                    kept_subject=f"Uncommitted edit kept apart {date.today().isoformat()}",
                                    kept_trigger="inbox/kept-apart")
    actor.committed = True
    _retire_row(memory_path, fm, d)


def _retire_row(memory_path: Path, fm: dict, d: Decision) -> None:
    """The G113 ledger row of a retire that landed: ids and enums only."""
    from api.services import telemetry

    try:
        telemetry.record(telemetry.UsageEvent(
            kind="resolution", stage="feedback", bank=Path(memory_path).name, invocations=0, billing="free",
            refs={"item_id": d.item_id, "kind": d.kind, "entity_id": str(fm.get("entity_id") or "") or None,
                  "action": "retire", "verdict": "neutral", "by": GROUP, "rule": d.rule}))
    except Exception:  # noqa: BLE001 — a ledger row never fails a settle
        pass


# --------------------------------------------------------------------------- one commit per pass

#: What a retire writes: the question and its record. Nothing else in the bank's header cache is forgotten for it.
INBOX_SUBDIRS = ("inbox", f"inbox/{SETTLED_DIR}")
#: The manifest line every settle writes for each of its files names the question it is for (``source: <id>``): in a
#: commit that carries several settles, an undo takes back only the files of its own question.
_BATCH_SUBJECT = re.compile(r"Inbox settled by Sleep \(\d+ questions\) ")
_SOURCE_RE = re.compile(r"^(?P<path>[^\n]+?): [a-z_ -]+ \(source: (?P<item>inbox-\d{3,})[,)]", re.M)


@dataclass
class _Batch:
    """The retires one Sleep pass decided, each written when decided (so every later decision reads the inbox exactly as
    it would have) and committed together by :func:`flush` (G113, 2026-12-07: a commit, a git status and a re-parse
    of every header per settled question made the drain's last batch spend 8 of its 10 minutes here). One settle guard
    covers them all: a batch whose commit does not land puts back every file it wrote, and its retires count as left."""
    memory_path: Path
    report: Report | None = None
    mark: settle_guard.Mark | None = None
    before: dict | None = None
    paths: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    authors: list[str] = field(default_factory=list)
    #: ``(decision, question frontmatter, retired)``: a retire's telemetry row is written when the batch lands; a resolver's
    #: was written by the resolver.
    items: list[tuple[Decision, dict, bool]] = field(default_factory=list)
    commits: int = 0


_BATCH: "contextvars.ContextVar[_Batch | None]" = contextvars.ContextVar("inbox_tend_batch", default=None)


@contextlib.asynccontextmanager
async def batch(memory_path: Path, report: Report | None = None):
    """Within this block (Sleep's own window: nothing else writes the bank), :func:`apply`'s retires share one commit,
    made when the block ends or before any other settle. Nested: the outer batch holds."""
    if _BATCH.get() is not None:
        yield _BATCH.get()
        return
    held = _Batch(Path(memory_path), report=report)
    token = _BATCH.set(held)
    try:
        yield held
    finally:
        _BATCH.reset(token)
        if held.items:
            await asyncio.shield(asyncio.to_thread(flush_sync, held))


def _retire_batched(held: _Batch, path: Path, fm: dict, d: Decision, actor: inbox_actor.Actor) -> bool:
    """:func:`_retire`'s writes, no commit: the question moves to its record under the page lock, inside the batch's guard."""
    from api.services import page_lock

    memory_path = held.memory_path
    rel = path.relative_to(memory_path).as_posix()
    with page_lock.page_lock(memory_path):
        _start(held)
        settle_guard.declare(held.mark, rel, *actor.extra_paths)
        with settle_guard.activate(held.mark):
            settle_guard.writing(path)
            path.unlink()
            settle_guard.wrote(path, None)
            inbox_actor.write_record(actor)
    bank_index.invalidate(memory_path, INBOX_SUBDIRS)
    held.paths += [rel, *actor.extra_paths]
    held.lines += [f"{rel}: settled (source: {d.item_id}, trigger: {TRIGGER}:{d.rule})", *actor.extra_lines]
    held.authors += [a for a in actor.authors if a not in held.authors]
    held.items.append((d, fm, True))
    return True


#: The settles that may ride in a pass's commit besides retires: engine-free, one page at most (an archive, a dismissal).
_JOIN_ACTIONS = frozenset({("decay", "archive"), ("decay", "keep_active"), ("clarification", "dismiss")})


def _joins(held: _Batch, d: Decision, fm: dict, actor: inbox_actor.Actor) -> bool:
    """Whether ``d`` is written into the batch rather than committed alone: an archive or dismissal no model decided,
    whose page no settle of the batch has written yet (one file, one question: an undo takes back only its own)."""
    if d.found or d.model or actor.engine or not d.request or (d.kind, d.request.get("action")) not in _JOIN_ACTIONS:
        return False
    page = str(fm.get("entity_id") or "")
    return not page or not (set(page_ledgers.files(page)) & set(held.paths))


def _resolve_batched(held: _Batch, actor: inbox_actor.Actor, mine: list[str], fm: dict, d: Decision, settings) -> str:
    """The resolver's writes under the page lock, its commit handed to the batch (``Actor.defer``). Its own guard (a child
    of the batch's) puts back what it wrote when its resolver skips, raises, or wrote a file the batch already holds
    (``"apart"``: the caller lands the batch, then settles it alone). ``"joined"`` or ``"skipped"`` otherwise."""
    from api.models.schemas import InboxResolveRequest
    from api.services import inbox_service, page_lock

    memory_path = held.memory_path
    got: dict = {}
    actor.defer = lambda lines, paths, authors: got.update(lines=list(lines), paths=list(dict.fromkeys(paths)),
                                                           authors=list(authors))
    try:
        with page_lock.page_lock(memory_path):
            _start(held)
            mark = settle_guard.child(held.mark)
            settle_guard.declare(mark, *mine)
            with settle_guard.activate(mark):
                try:
                    asyncio.run(inbox_service._resolve_admitted(d.item_id, InboxResolveRequest(**d.request), settings, None))
                except BaseException:
                    settle_guard.put_back(mark)
                    raise
            ours = set(got.get("paths") or ()) | set(mark.recs)
            if not got or ours & (set(held.paths) | set(held.mark.recs)):
                settle_guard.put_back(mark)
                actor.committed = False
                return "apart" if got else "skipped"
            settle_guard.adopt(held.mark, mark)
    finally:
        actor.defer = None
    tag = f" (source: {d.item_id}, trigger: "
    held.paths += got["paths"]
    held.lines += [line if "(source: " in line else line.replace(" (trigger: ", tag, 1) for line in got["lines"]]
    held.authors += [a for a in got["authors"] if a not in held.authors]
    held.items.append((d, fm, False))
    return "joined"


def _start(held: _Batch) -> None:
    """The batch's picture of the tree and of the uncommitted edits before its first write (the caller holds the page lock)."""
    from api.services import git_service

    if held.mark is None:
        held.before = git_service.snapshot_dirty_sync(held.memory_path)
        held.mark = settle_guard.take(held.memory_path)


def flush_sync(held: _Batch) -> bool:
    """Commit the batch's retires as one Sleep commit: one manifest line per file naming its question, the authors of
    every settle in it. One retire alone keeps the single settle's subject; several say how many (:data:`_BATCH_SUBJECT`,
    which tells :func:`undo` to take back only its own question's files). True when it landed (or there was nothing);
    False puts back every file it wrote."""
    from api.services import git_service, page_lock

    if not held.items:
        return True
    memory_path, items = held.memory_path, list(held.items)
    kinds = sorted({d.kind for d, _fm, _retired in items})
    what = kinds[0] if len(items) == 1 else f"{len(items)} questions"
    message = git_service.build_commit_message(f"Inbox settled by Sleep ({what}) {date.today().isoformat()}",
                                               held.lines, authors=held.authors or ["cicada"])
    mark = held.mark
    landed = False
    with page_lock.page_lock(memory_path):
        with settle_guard.activate(mark) if mark is not None else contextlib.nullcontext():
            try:
                git_service.commit_touched_sync(memory_path, message, held.paths, before=held.before,
                                                kept_subject=f"Uncommitted edit kept apart {date.today().isoformat()}",
                                                kept_trigger="inbox/kept-apart")
                landed = True
            except BaseException as exc:
                if mark is not None and mark.landed:
                    landed = True
                    settle_guard.after_landing(exc)
                else:
                    if mark is not None:
                        settle_guard.put_back(mark)
                    logger.info(f"inbox tend: {len(items)} settle(s) left for the person ({type(exc).__name__})")
                    if not isinstance(exc, Exception):
                        _reset(held)
                        raise
    _reset(held)
    if landed:
        held.commits += 1
        for d, fm, retired in items:
            if retired:
                _retire_row(memory_path, fm, d)
    elif held.report is not None:
        for d, _fm, _retired in items:
            held.report.settled -= 1
            held.report.asked += 1
            held.report.count(d.kind, "left:changed")
            row = held.report.by_kind.get(d.kind or "unknown", {})
            if row.get(d.rule):
                row[d.rule] -= 1
    return landed


def _reset(held: _Batch) -> None:
    held.mark, held.before = None, None
    held.paths, held.lines, held.authors, held.items = [], [], [], []


def own_paths(memory_path: Path, sha: str, item_id: str) -> set[str] | None:
    """The files of ``item_id`` in a commit that carries several questions' settles (its manifest names more than one
    ``source``); ``None`` for a commit of one question's settle, whose every file is that question's."""
    proc = subprocess.run(["git", "-C", str(memory_path), "log", "-1", "--format=%B", sha], capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise NotUndoable("The settle's commit could not be read; nothing was changed.")
    if not _BATCH_SUBJECT.match(proc.stdout):
        return None
    return {m.group("path") for m in _SOURCE_RE.finditer(proc.stdout) if m.group("item") == item_id}


# --------------------------------------------------------------------------- the passes


class _SleepStarted(Exception):
    pass


async def _settle_one(memory_path: Path, settings, d: Decision, report: Report, *, engine: str | None,
                      admitted: bool, decided_now: bool = False) -> bool:
    """Settle ``d`` now — right after it was decided — inside Sleep's own window, or (the tidy) under the bank's write
    admission, refused while Sleep holds the pages. False when the pass must stop."""
    from api.services import write_admission

    if admitted:
        try:
            ok = await write_admission.run_admitted(
                memory_path, lambda: apply(memory_path, settings, d, engine=engine), refuse=_SleepStarted)
        except _SleepStarted:
            report.stopped = "sleep_running"
            return False
    else:
        ok = await apply(memory_path, settings, d, engine=engine, decided_now=decided_now)
    if ok:
        report.settled += 1
        report.count(d.kind, d.rule)
    else:
        report.asked += 1
        report.count(d.kind, "left:changed")
    return True


def _plan_paused(exc: BaseException) -> str | None:
    """A plan limit (or a sign-out) stops the pass — a pause, never a failure."""
    from api.services import agent_engine

    reason = agent_engine.breaker_reason()
    if reason:
        return "plan_limit"
    name = type(exc).__name__.lower()
    return "plan_limit" if "limit" in name or "throttl" in name else None


def _sleep_holds(admitted: bool) -> bool:
    if not admitted:
        return False   # Sleep itself is the one tending
    from api.services import write_admission

    return write_admission.probe()


#: Sleep's judge memory, outside every bank (`inbox_judged/<bank>.json`): ``id → {"d": digest of the question and the pages
#: the judge read, "at": day}`` for a question the judge read and found unclear. Ids, a digest and a day, never a word.
JUDGED_DIR = "inbox_judged"
#: A question judged unclear is judged again after this many days even when nothing it read changed (a stronger engine,
#: a better prompt), so it is never shut out for good.
JUDGE_AGAIN_DAYS = 30


def _judged_file(memory_path: Path) -> Path:
    from api.services import auth, continuity_sessions

    return auth.cicada_home() / JUDGED_DIR / f"{continuity_sessions.bank_file_id(Path(memory_path))}.json"


def _load_judged(memory_path: Path) -> dict[str, dict]:
    import json

    try:
        data = json.loads(_judged_file(memory_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): dict(v) for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def _save_judged(memory_path: Path, data: dict[str, dict]) -> None:
    """A file that cannot be written only means a question is judged again."""
    import json

    try:
        open_ids = {p.stem for p in _inbox(Path(memory_path)).glob("inbox-*.md")}
        path = _judged_file(memory_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_bytes(path, json.dumps({k: v for k, v in data.items() if k in open_ids}, sort_keys=True).encode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        logger.info(f"inbox tend: judge memory not saved ({type(exc).__name__})")


def _judge_mark(memory_path: Path, fm: dict, fingerprint: bytes) -> str:
    """The question as it stands and every page the judge reads, as hashes: any change is a reason to judge again."""
    import hashlib
    import json

    pages = _guard(memory_path, str(fm.get("entity_id") or ""), str(fm.get("merge_target_hint") or ""))
    return hashlib.sha256(fingerprint + json.dumps(pages, sort_keys=True).encode("utf-8")).hexdigest()[:20]


def _judged_already(seen: dict[str, dict], item_id: str, mark: str) -> bool:
    entry = seen.get(item_id)
    if not entry or entry.get("d") != mark:
        return False
    try:
        return (date.today() - date.fromisoformat(str(entry.get("at") or ""))).days < JUDGE_AGAIN_DAYS
    except ValueError:
        return False


async def policy_pass(memory_path: Path, settings, report: Report, *, llm_fn=None, judge_cap: int | None = JUDGE_CAP,
                      limit: int | None = None, dry_run: bool = False, judge: bool = True,
                      admitted: bool = False, engine: str | None = None, record_cap: int | None = 0,
                      progress: Callable[[], None] | None = None, kinds: frozenset[str] | None = None,
                      trace: Callable[[dict], None] | None = None) -> None:
    """Move 2 over every open question, one at a time: decide (the engine-free rules, then the judge on up to
    ``judge_cap`` questions — ``None``: no cap) and settle it at once, so nothing decided waits while the bank moves.
    A clarification, follow-up or conflict still open is then looked for across the whole record (move 3) on up to
    ``record_cap`` questions (``None``: no cap; 0: never). ``dry_run`` decides and counts, writing nothing.
    ``admitted`` (the tidy) stops the moment Sleep holds the pages — before an engine call and before a settle.
    ``kinds`` reads only questions of those kinds (``limit`` counts only them). ``trace`` (the coordinator's dry run)
    is handed one :func:`trace_row` per question read — the decision, its rule, the judge's own confidence and
    reason — and is the caller's to keep: nothing here logs or stores it."""
    today = date.today().isoformat()
    judged = 0
    searched = 0
    seen = 0
    judge_seen = _load_judged(memory_path) if judge_cap is not None and not dry_run else {}
    silence = silence_close.Pass(memory_path, today=today, dry_run=dry_run)
    rows = await asyncio.to_thread(pending, memory_path)
    silent = await asyncio.to_thread(silence.start, rows)
    judge_dirty = False
    verdicts: list[dict] = []
    call_fn = llm_fn
    if trace is not None and llm_fn is not None:
        def call_fn(*args, **kwargs):   # the judge's own reply, kept for the trace row of the question being read
            from api.services import json_parse

            resp = llm_fn(*args, **kwargs)
            verdicts.append(json_parse.parse_json_object_or(_content(resp), {}))
            return resp
    for path, _fm, _body in rows:
        if kinds is not None and str(_fm.get("kind") or "") not in kinds:
            continue
        if limit is not None and seen >= limit:
            break
        if report.stopped:
            break
        if _sleep_holds(admitted):
            report.stopped = "sleep_running"
            break
        try:   # read it again now: an earlier settle may have moved it
            fingerprint = path.read_bytes()
            parsed = markdown_parser.parse(path)
        except Exception:  # noqa: BLE001 — gone or unreadable: nothing to settle
            continue
        seen += 1
        verdicts.clear()
        fm, body = dict(parsed.frontmatter), parsed.body
        kind = str(fm.get("kind") or "")
        d, why = await asyncio.to_thread(policy, memory_path, path, fm, today=today)
        if d is None and why == "needs_judge" and kind in JUDGED_KINDS:
            # A capped drain (Sleep's) skips what the judge already read and found unclear while nothing it read has
            # changed, so its few judgements move on through the inbox (G113, 2026-12-06: six October questions took the
            # whole cap of every drain and 376 others were never judged). The person's tidy (no cap) judges every one.
            mark = await asyncio.to_thread(_judge_mark, memory_path, fm, fingerprint) if judge_cap is not None else ""
            if mark and _judged_already(judge_seen, path.stem, mark):
                why = "judged_already"
            elif judge and llm_fn is not None and (judge_cap is None or judged < judge_cap):
                judged += 1
                report.judged += 1
                try:
                    with training_record.about(questions=[path.stem]):
                        d, why = await _off_loop(judge_item, memory_path, path, fm, body, call_fn)
                except Exception as exc:  # noqa: BLE001
                    paused = _plan_paused(exc)
                    if paused:
                        report.stopped = paused
                    logger.info(f"inbox tend: judge failed ({type(exc).__name__}: {exc})")
                    d, why = None, "judge_failed"
                if mark and d is None and why in ("unsure", "meaning_changes", "judgement", "reads_disagree"):
                    judge_seen[path.stem] = {"d": mark, "at": today}
                    judge_dirty = True
        if (d is None and kind in RECORD_KINDS and why not in _RECORD_SKIP and llm_fn is not None
                and not report.stopped and (record_cap is None or searched < record_cap)):
            if _sleep_holds(admitted):
                report.stopped = "sleep_running"
                break
            try:
                with training_record.about(questions=[path.stem]):
                    found, rwhy = await _off_loop(read_record_answer, memory_path, path, fm, call_fn)
            except Exception as exc:  # noqa: BLE001
                paused = _plan_paused(exc)
                if paused:
                    report.stopped = paused
                logger.info(f"inbox tend: record read failed ({type(exc).__name__})")
                found, rwhy = None, "record_failed"
            if rwhy != "not_on_record":
                searched += 1    # an engine call was made (no lines on the record costs nothing)
                report.read += 1
            if found is not None:
                d, why = found, ""
            elif rwhy not in ("not_on_record",):
                why = f"{why}+record:{rwhy}" if why else f"record:{rwhy}"
        owed = judge and llm_fn is not None and any(w in why for w in ("needs_judge", "judge_failed", "record_failed"))
        if d is None and silent and kind in silence_close.KINDS and not report.stopped and not owed:
            # Ruling 105 amended (2026-12-21): last, once nothing on the record could close it. A question the judge has not
            # come to yet, or failed on, waits for it.
            d, quiet = await asyncio.to_thread(silence.decide, path, fm)
            if d is not None and not silence.listed(fingerprint, d):
                d, quiet = None, "not_listed"   # the go was for the questions somebody read: not this one, or not as it is now
            why = "" if d is not None else why if quiet == "waiting" else f"{why}+silence:{quiet}"
        if trace is not None:
            trace(trace_row(memory_path, path.stem, fm, d, why, verdicts, fingerprint, engine=engine))
        if d is None:
            report.asked += 1
            report.count(kind, f"ask:{why}")
            if progress is not None:
                progress()
            continue
        d.fingerprint = fingerprint
        if dry_run:
            report.settled += 1
            report.count(kind, d.rule)
            continue
        # Sleep's window: decided this moment with nothing written since, so the rule is not derived again (the tidy is
        # admitted per question, and another write may come between its decision and its settle).
        ok = await _settle_one(memory_path, settings, d, report, engine=engine, admitted=admitted,
                               decided_now=not admitted)
        if progress is not None:
            progress()    # the counts so far survive a restart (the tidy's own file, outside the bank)
        if not ok:
            break
    if judge_dirty:
        _save_judged(memory_path, judge_seen)


async def conversation_pass(memory_path: Path, settings, episodes: list[dict], report: Report, *, llm_fn,
                            cap: int = CONVERSATION_CAP, engine: str | None = None, dry_run: bool = False) -> None:
    """Move 1: questions the batch's conversations touched, answered only by the person's own located words."""
    if llm_fn is None:
        return

    def _touched():
        return touched(memory_path, episodes, pending(memory_path))[:max(0, cap)]
    for path, fm, eid, lines in await asyncio.to_thread(_touched):
        kind = str(fm.get("kind") or "")
        report.read += 1
        try:
            fingerprint = path.read_bytes()
            with training_record.about(questions=[path.stem], episodes=[eid]):
                d, why = await _off_loop(read_answer, memory_path, path, fm, eid, lines, llm_fn)
        except Exception as exc:  # noqa: BLE001
            paused = _plan_paused(exc)
            if paused:
                report.stopped = paused
                break
            d, why = None, "read_failed"
        if d is None:
            report.count(kind, f"conversation:{why}")
            continue
        d.fingerprint = fingerprint
        if dry_run:
            report.settled += 1
            report.count(kind, d.rule)
        else:
            await _settle_one(memory_path, settings, d, report, engine=engine, admitted=False)


#: The person's lines one question is read over when a whole run is read at once: the newest that fit.
MAX_RUN_LINES = 48


def touched_in_run(memory_path: Path, batches: list[list[str]], items: list[tuple[Path, dict, str]],
                   *, today: str | None = None) -> list[tuple[Path, dict, list[tuple[str, str, str]]]]:
    """:func:`touched` over a whole run (`run_finish`): ``(item path, frontmatter, [(tag, conversation, line)])`` once per
    question, with the person's lines about it from every conversation of the run, in the order said.

    A conflict is answered only by a conversation read after the batch that raised it, as when each batch was read alone:
    an earlier one holds the older side, not the answer. Who or what something is does not go stale."""
    from api.services import evidence, inbox_ask_gate

    today = today or date.today().isoformat()
    batch_of = {eid: at for at, ids in enumerate(batches) for eid in ids}
    convos = []
    for eid in sorted(batch_of, key=lambda e: (_day(e), e)):
        doc = evidence.source_document(Path(memory_path), eid)
        if doc is None:
            continue
        ep_fm, text = doc
        lines = person_turns({"content": text, authorship.KEY: authorship.of(ep_fm),
                              "gaps": evidence.gap_ranges(ep_fm, text), "source": ep_fm.get("source")})
        if lines:
            convos.append((eid, lines))
    out = []
    for path, fm, _body in items:
        kind = str(fm.get("kind") or "")
        if kind not in CONVERSATION_KINDS or _blocked(fm, today) or str(fm.get("asks") or "") in ("sources", "speaker"):
            continue
        full = inbox_ask_gate.with_page_names(memory_path, fm)
        cited = may = None
        found: list[list[tuple[str, str, str]]] = []
        for eid, lines in convos:
            if not inbox_ask_gate.relevant(full, "\n".join(lines))[0]:
                continue
            cited = _cited_episodes(memory_path, fm) if cited is None else cited
            if eid in cited or (kind == "conflict"
                                and batch_of[eid] <= max((batch_of[c] for c in cited if c in batch_of), default=-1)):
                continue
            may = may or _may_answer(memory_path, fm)
            about = [ln for ln in lines if inbox_ask_gate.named_in(full, ln)] or lines
            about = [ln for ln in (" ".join(ln.split())[:MAX_LINE_CHARS] for ln in about) if may(ln)]
            if about:
                tag = f"C{len(found) + 1}"
                found.append([(tag, eid, ln) for ln in about[-MAX_LINES:]])
        rows = [row for convo in found for row in convo][-MAX_RUN_LINES:]
        if rows:
            out.append((path, fm, rows))
    return out


async def run_pass(memory_path: Path, settings, batches: list[list[str]], report: Report, *, llm_fn,
                   engine: str | None = None) -> None:
    """Move 1 once for a whole run: each question its conversations touched is read once, over all of them, and only when a
    line could settle it (:func:`_may_answer`). ``report.run_read`` says it got to the end, so what is still owed is known.
    A pass that was stopped, had a call fail or came to its cap goes on where it was: a line read for a question is not
    read for it again unless the question changed (`run_finish.note_asked`), and what was not reached is read next time."""
    from api.services import run_finish

    if llm_fn is None:
        return
    asked = await asyncio.to_thread(run_finish.asked, memory_path)
    reader = reader_of(settings)

    def _touched():
        return touched_in_run(memory_path, batches, pending(memory_path))
    left, whole = CONVERSATION_CAP * len(batches), True
    for path, fm, rows in await asyncio.to_thread(_touched):
        kind = str(fm.get("kind") or "")
        try:
            fingerprint = path.read_bytes()
        except OSError:
            continue   # answered since
        try:
            rows = run_finish.not_read_yet(asked.get(path.stem), fingerprint, rows)
            if not rows:
                continue
            if left <= 0:
                return
            left -= 1
            report.read += 1
            with training_record.about(questions=[path.stem], episodes=list(dict.fromkeys(eid for _t, eid, _l in rows))):
                d, why = await _off_loop(_read_rows, memory_path, path, fm, rows, llm_fn)
        except Exception as exc:  # noqa: BLE001
            paused = _plan_paused(exc)
            if paused:
                report.stopped = paused
                return
            d, why, whole = None, "read_failed", False
        if d is None:
            report.count(kind, f"conversation:{why}")
            if why != "read_failed":
                was, by, lines = _LINES_READ.get(_record_key(memory_path, path), (b"", "", frozenset()))
                _LINES_READ[_record_key(memory_path, path)] = (
                    fingerprint, reader, (lines if (was, by) == (fingerprint, reader) else frozenset())
                    | {(eid, line) for _t, eid, line in rows})
                await asyncio.to_thread(run_finish.note_asked, memory_path, path.stem, fingerprint, rows)
            continue
        d.fingerprint = fingerprint
        await _settle_one(memory_path, settings, d, report, engine=engine, admitted=False)
    report.run_read = whole


async def _read_rows(memory_path: Path, path: Path, fm: dict, rows, llm_fn) -> tuple[Decision | None, str]:
    return await read_record_answer(memory_path, path, fm, llm_fn, lines=rows, memory=None, rule="said_in_conversation",
                                    latest=True)


async def corrected_pass(memory_path: Path, settings, corrected: dict[str, str], report: Report, *,
                         engine: str | None = None) -> None:
    """G104 slice 3 (T3): the open questions a corrected conversation made moot (``revision_cascade``'s report:
    ``{inbox item id: the corrected episode}``), withdrawn through the person's own resolver as Sleep's commit, one each,
    undoable. Engine-free: the rule re-derives from the bank (`revision_cascade.question_withdrawal`) and a question
    that no longer holds, changed since, or was undone stays for the person."""
    from api.services import revision_cascade

    today = date.today().isoformat()
    for item_id, basis in sorted(corrected.items()):
        if report.stopped:
            break
        path = _inbox(memory_path) / f"{item_id}.md"
        try:
            fingerprint = path.read_bytes()
            fm = dict(markdown_parser.parse(path).frontmatter)
        except Exception:  # noqa: BLE001 - gone or unreadable: nothing to settle
            continue
        if _blocked(fm, today) or revision_cascade.question_withdrawal(memory_path, fm, basis) is None:
            report.count(str(fm.get("kind") or ""), "left:not_corrected")
            continue
        kind = str(fm.get("kind") or "")
        d = Decision(item_id, kind, "source_corrected", None, answer="Withdrawn: the words it asked about were corrected",
                     fingerprint=fingerprint, basis=basis, guard=_guard(memory_path, str(fm.get("entity_id") or "")))
        if not await _settle_one(memory_path, settings, d, report, engine=engine, admitted=False):
            break


async def tend(memory_path: Path, settings, *, episodes: list[dict], run_policy: bool, llm_fn=None,
               engine: str | None = None, corrected: dict[str, str] | None = None,
               batches: list[list[str]] | None = None) -> Report:
    """One Sleep batch's tending, inside Sleep's own write window, after the batch's commit: move 1 for what its
    conversations touched, and (once per drain) move 2 over the whole inbox. The retires share one commit
    (:func:`batch`); a settle that writes pages commits alone. ``batches`` (`run_finish`): a whole run's conversations, by
    the batch they were read in, each question read once over all of them. The state projection is left to the run's tail."""
    memory_path = Path(memory_path)
    report = Report(engine=engine)
    if not (memory_path / ".git").exists() or not _inbox(memory_path).is_dir():
        return report
    if llm_fn is None:
        try:
            llm_fn = default_llm_fn(settings)
        except Exception as exc:  # noqa: BLE001 — no engine: the engine-free rules still run
            logger.info(f"inbox tend: no engine ({type(exc).__name__}); engine-free rules only")
            llm_fn = None
    async with batch(memory_path, report):   # the passes' retires share one commit (G113, 2026-12-07)
        if corrected:
            await corrected_pass(memory_path, settings, corrected, report, engine=engine)
        await conversation_pass(memory_path, settings, episodes, report, llm_fn=llm_fn, engine=engine)
        if batches and not report.stopped:
            await run_pass(memory_path, settings, batches, report, llm_fn=llm_fn, engine=engine)
        if run_policy and not report.stopped:
            await policy_pass(memory_path, settings, report, llm_fn=llm_fn, engine=engine, record_cap=RECORD_CAP)
    # The state projection is refreshed by Sleep's own tail at the end of the run, once.
    return report


# --------------------------------------------------------------------------- the one-time tidy

_TIDY: dict[str, Any] = {"running": False, "report": None, "task": None, "bank": None, "started_at": None}
#: The tidy's counts survive a restart (2026-10-17: an update restarted the backend 285 settles into a real tidy, and
#: ``GET /inbox/tidy`` answered null): one small JSON per bank OUTSIDE every bank — counts and enums only, never an id
#: or a word — written as the run goes. A file still saying ``running`` that no live run owns was cut short:
#: ``interrupted``.
TIDY_DIR = "inbox_tidy"


def _tidy_file(memory_path: Path) -> Path:
    from api.services import auth, continuity_sessions

    return auth.cicada_home() / TIDY_DIR / f"{continuity_sessions.bank_file_id(Path(memory_path))}.json"


def _save_tidy(memory_path: Path, report: Report, *, running: bool, started_at: str | None) -> None:
    import json

    try:
        body = {"running": running, "started_at": started_at, "updated_at": _now(), "report": report.as_dict()}
        path = _tidy_file(memory_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_bytes(path, json.dumps(body, sort_keys=True).encode("utf-8"))
    except Exception as exc:  # noqa: BLE001 — the counts are a convenience: never a reason to stop settling
        logger.info(f"inbox tidy: report not saved ({type(exc).__name__})")


def _load_tidy(memory_path: Path) -> dict | None:
    import json

    try:
        body = json.loads(_tidy_file(memory_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return body if isinstance(body, dict) else None


def tidy_running() -> bool:
    """Is a real tidy settling questions in this process now? (``/sleep/status`` → ``inboxTidy``: an updater that
    restarts the backend waits for it, as it waits for Sleep.)"""
    return bool(_TIDY.get("running"))


def tidy_status(memory_path: Path | None = None) -> dict:
    """The running (or last) real tidy's counts. With ``memory_path``, a run this process no longer holds is read
    back from its saved counts — ``interrupted: true`` when it was cut short (a restart mid-run)."""
    report = _TIDY.get("report")
    same_bank = memory_path is None or _TIDY.get("bank") in (None, os.path.realpath(memory_path))
    if report is not None and same_bank:
        return {"running": bool(_TIDY.get("running")), "report": report.as_dict(),
                "started_at": _TIDY.get("started_at")}
    if memory_path is not None:
        saved = _load_tidy(memory_path)
        if saved is not None:
            out = {"running": False, "report": saved.get("report"), "started_at": saved.get("started_at"),
                   "updated_at": saved.get("updated_at")}
            if saved.get("running"):
                out["interrupted"] = True
            return out
    return {"running": bool(_TIDY.get("running")), "report": None}


def start_tidy(memory_path: Path, settings, *, limit: int | None = None, judge: bool = False) -> bool:
    """Start a real tidy in the background; False when one is already running. The flag is set here, synchronously,
    so two quick requests can never start two, and the task is kept so it is never collected mid-run."""
    if _TIDY.get("running"):
        return False
    _TIDY["running"] = True
    _TIDY["task"] = asyncio.get_running_loop().create_task(
        tidy(memory_path, settings, dry_run=False, limit=limit, judge=judge))
    return True


async def tidy(memory_path: Path, settings, *, dry_run: bool = True, limit: int | None = None, judge: bool = False,
               llm_fn=None, engine: str | None = None, kinds: frozenset[str] | None = None,
               trace: Callable[[dict], None] | None = None) -> dict:
    """The one-time tidy of the existing backlog: the same policy (move 2) over every open question. ``dry_run``
    writes nothing and prints counts per kind and per decision — never a title, a name or any text. ``judge`` lets
    the judge read duplicates, conflicts, label folds and fading pages with the person's chosen engine (their Claude
    plan included, owner 2026-10-17); a plan limit pauses it (``stopped: plan_limit``) and what it settled stays
    settled. A real run decides and settles one question at a time under the bank's write admission, one commit
    each, and stops the moment Sleep holds the pages.

    A given ``llm_fn`` (with its ``engine`` label) replaces the person's chosen engine, which is then never resolved:
    the coordinator's trace judges on the Claude plan this way, never on the engine the bank is set to. ``trace``
    (:func:`trace_row`, one row per question read) is a dry run's only; ``kinds`` reads only those kinds."""
    from api.services import engine_select

    if trace is not None and not dry_run:
        raise ValueError("a trace is a dry run's: a real tidy reports counts only")
    memory_path = Path(memory_path)
    report = Report()
    started_at = _now()
    progress = None
    try:
        if not dry_run:
            _TIDY.update(running=True, report=report, bank=os.path.realpath(memory_path), started_at=started_at)
            _save_tidy(memory_path, report, running=True, started_at=started_at)

            def progress() -> None:
                _save_tidy(memory_path, report, running=True, started_at=started_at)
        if not _inbox(memory_path).is_dir():
            return report.as_dict()
        if not dry_run and not (memory_path / ".git").exists():
            report.stopped = "no_git"
            return report.as_dict()
        if judge and llm_fn is None:
            resolved, _why = await engine_select.resolve_settings(settings, user_triggered=True)
            engine = engine_select.engine_label(resolved)
            llm_fn = default_llm_fn(resolved, sink=(lambda _event: None) if dry_run else None)
        report.engine = engine
        from api.services import agent_engine

        with agent_engine.use_scope(f"inbox-tidy:{memory_path.name}"):
            await policy_pass(memory_path, settings, report, llm_fn=llm_fn if judge else None, judge_cap=None,
                              limit=limit, dry_run=dry_run, judge=judge, admitted=True, engine=engine,
                              record_cap=None if judge else 0, progress=progress, kinds=kinds, trace=trace)
        if report.settled and not dry_run:
            from api.services import state_dictionary

            # Admitted, and skipped while Sleep holds the pages: it could otherwise ride Sleep's batch commit.
            await state_dictionary.refresh_admitted(memory_path, settings)
    finally:
        if not dry_run:
            _TIDY["running"] = False
            _save_tidy(memory_path, report, running=False, started_at=started_at)
    out = report.as_dict()
    out["dry_run"] = dry_run
    return out


# --------------------------------------------------------------------------- the coordinator's trace and vetted apply
#
# Owner rule, 2026-10-20: read every proposed answer before any bulk write (a counts-only dry run once let 8 wrong
# conflict settles reach a bank). The trace is a dry run that hands its caller one row per question — the names, the
# decision, the judge's confidence and reason — for the caller to keep outside every bank; the vetted apply settles
# only the rows the caller kept, exactly as decided, through the same resolvers and as Sleep's undoable commit.

#: The words a trace row says its decision in.
TRACE_DECISIONS = ("merge", "keep_apart", "settle", "leave")
#: What a vetted row may settle, rule by rule: ``(kinds, actions)`` — exactly what the rules and judges above produce
#: (``None`` as an action: the question retired with no resolver). ``said_in_conversation`` is move 1's, made inside a
#: Sleep batch and never in a trace, so it is never vetted. An ``answer`` is never vetted outside ``said_on_record``.
VETTED_RULES: dict[str, tuple[frozenset[str] | None, frozenset]] = {
    "subject_gone": (None, frozenset({None})),            # any kind but a proposed edit (``NEVER``)
    "own_settings": (frozenset({"conflict", "clarification"}), frozenset({None})),
    "same_spelling": (frozenset({"merge_suggestion"}), frozenset({"merge"})),
    "spelling_fold": (frozenset({"normalization"}), frozenset({"resolve"})),
    "seed_fold": (frozenset({"normalization"}), frozenset({"resolve"})),
    "one_off": (frozenset({"decay"}), frozenset({"archive"})),
    "unanswered": (frozenset({"decay"}), frozenset({"archive"})),
    "fading_archived": (frozenset({"decay"}), frozenset({"archive"})),
    "fading_closed": (frozenset({"decay"}), frozenset({None})),
    "name_quiet": (frozenset({"clarification"}), frozenset({"dismiss"})),
    "newest_evidence": (frozenset({"conflict"}), frozenset({"resolve"})),
    "multi_valued": (frozenset({"conflict"}), frozenset({"dismiss"})),
    "in_passing": (frozenset({"clarification"}), frozenset({"dismiss"})),
    "newest_words": (frozenset({"conflict"}), frozenset({"resolve"})),
    "judged_same": (frozenset({"merge_suggestion"}), frozenset({"merge"})),
    "judged_different": (frozenset({"merge_suggestion"}), frozenset({"reject"})),
    "judged_related": (frozenset({"merge_suggestion"}), frozenset({"reject"})),
    "judged_two": (frozenset({"merge_suggestion"}), frozenset({None})),
    "judged_fold": (frozenset({"normalization"}), frozenset({"resolve"})),
    "judged_conflict": (frozenset({"conflict"}), frozenset({"resolve"})),
    "judged_archive": (frozenset({"decay"}), frozenset({"archive"})),
    "judged_keep": (frozenset({"decay"}), frozenset({"keep_active"})),
    "said_on_record": (RECORD_KINDS, frozenset({"resolve", "answer"})),
    "named_account": (frozenset({"clarification"}), frozenset({"resolve"})),
    "owner_unsaid": (frozenset({"merge_suggestion"}), frozenset({None})),
    "no_pair_evidence": (frozenset({"merge_suggestion"}), frozenset({None})),
    "two_signals": (frozenset({"merge_suggestion"}), frozenset({"merge"})),
    "not_started": (frozenset({"followup"}), frozenset({None})),
    "name_once": (frozenset({"clarification"}), frozenset({None})),
    "same_value": (frozenset({"conflict"}), frozenset({"resolve"})),
    "said_later": (frozenset({"conflict"}), frozenset({"resolve"})),
    "moved_on": (frozenset({"conflict"}), frozenset({"resolve"})),
    "own_bookkeeping": (frozenset({"conflict"}), frozenset({None})),
    "prose_compare": (frozenset({"conflict"}), frozenset({None})),
    "already_described": (frozenset({"clarification"}), frozenset({None})),
    "not_fading": (frozenset({"decay"}), frozenset({None})),
}
#: The rules an engine read: only these may carry the judging model and its engine as the commit's author.
VETTED_ENGINE_RULES = frozenset({"judged_same", "judged_different", "judged_related", "judged_two", "judged_fold", "judged_conflict",
                                 "judged_archive", "judged_keep", "said_on_record"})
#: The model ids each engine may name as author (the CLI aliases, or a provider's own id shape).
_ENGINE_MODELS = {
    "claude-cli": re.compile(r"(?:haiku|sonnet|opus|claude-[a-z0-9.-]{1,60}(?:\[1m\])?)"),
    "codex-cli": re.compile(r"(?:gpt-[a-z0-9.-]{1,40}|o[0-9][a-z0-9-]{0,30}|codex-[a-z0-9.-]{1,40})"),
    "litellm": re.compile(r"(?:(?:openrouter|anthropic|openai|gemini|groq|mistral)/)?[a-z0-9][a-z0-9._:/-]{1,100}"),
    "ollama": re.compile(r"(?:ollama/)?[a-z0-9][a-z0-9._:-]{0,60}"),
    # G49/G50: the id the tool itself reported (Cursor's, OpenCode's `provider/model`, Grok's).
    "cursor-cli": re.compile(r"[a-z0-9][a-z0-9._:-]{0,80}"),
    "opencode-cli": re.compile(r"[a-z0-9][a-z0-9._-]{0,40}/[a-z0-9][a-z0-9._:/-]{0,80}"),
    "grok-cli": re.compile(r"[a-z0-9][a-z0-9._:-]{0,80}"),
    "antigravity-cli": re.compile(r"[a-z0-9][a-z0-9._:-]{0,80}"),
}
MAX_VETTED = 500
_VETTED_ID = re.compile(r"inbox-[A-Za-z0-9_-]{1,96}")
_EPISODE_ID = re.compile(r"ep_[A-Za-z0-9_-]{1,96}")


def _sha256(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def _decision_word(d: Decision | None) -> str:
    if d is None:
        return "leave"
    action = str((d.request or {}).get("action") or "")
    return {"merge": "merge", "reject": "keep_apart"}.get(action, "settle")


def _trace_names(memory_path: Path, kind: str, fm: dict) -> list[str]:
    """The two names a question is about (a duplicate's mention and its page; a fold's two labels), or its subject."""
    def page_name(entity_id: str) -> str:
        page = _page(memory_path, entity_id)
        return str(page[1].get("name") or page[0].stem) if page else ""

    entity_id = str(fm.get("entity_id") or "")
    subject = str(fm.get("entity_name") or fm.get("entity_mention") or "") or page_name(entity_id) or entity_id
    if kind == "merge_suggestion":
        hint = str(fm.get("merge_target_hint") or "")
        return [subject, page_name(hint) or hint]
    if kind == "normalization":
        return [str(fm.get("raw_predicate") or ""), str(fm.get("canonical_predicate") or "")]
    return [subject]


def _trace_confidence(verdicts: list[dict]) -> float | None:
    for verdict in reversed(verdicts):
        try:
            return float(verdict["confidence"])
        except (KeyError, TypeError, ValueError):
            continue
    return None


def trace_row(memory_path: Path, item_id: str, fm: dict, d: Decision | None, why: str, verdicts: list[dict],
              fingerprint: bytes, *, engine: str | None = None) -> dict:
    """One question as the dry run decided it, for the coordinator to read before anything is applied. ``decision``
    is ``merge`` / ``keep_apart`` / ``settle`` / ``leave``; ``confidence`` is the judge's own (``None`` for an
    engine-free rule, which has no confidence to give); ``reason`` is one line. A decided row carries ``apply`` —
    the decision exactly as made, with a hash of the question file and of every page it read — which
    :func:`vetted_decision` takes back only while all of them are unchanged."""
    kind = str(fm.get("kind") or "")
    judge_reason = next((_reason(v) for v in reversed(verdicts) if _reason(v)), "")
    if d is not None:
        reason = d.reason or judge_reason or RULES.get(d.rule, "")
    else:
        reason = judge_reason or why
    row: dict = {"id": item_id, "kind": kind, "names": _trace_names(memory_path, kind, fm),
                 "decision": _decision_word(d), "rule": d.rule if d is not None else why,
                 "confidence": _trace_confidence(verdicts), "judged": bool(verdicts), "reason": reason,
                 "answer": d.answer if d is not None else ""}
    options = fm.get("options")
    if isinstance(options, list) and options:
        row["options"] = [str(o.get("label") or o.get("key") or "") if isinstance(o, dict) else str(o)
                          for o in options]
    if d is not None:
        row["apply"] = {"rule": d.rule, "request": d.request, "answer": d.answer, "reason": d.reason,
                        "model": d.model, "engine": engine if d.model else None, "quote": d.quote,
                        "guard": d.guard, "item_sha256": _sha256(fingerprint)}
    return row


class Unvetted(ValueError):
    """A vetted row that cannot be applied as written; the message is a short code, never the row's text."""


def _strict(request, shape: dict) -> dict:
    """The request, only when it is exactly ``shape``'s keys, each a non-empty string the shape allows."""
    if not isinstance(request, dict) or set(request) != set(shape):
        raise Unvetted("bad_request")
    for key, allowed in shape.items():
        value = request.get(key)
        if not isinstance(value, str) or not value.strip() or (allowed is not None and value not in allowed):
            raise Unvetted("bad_request")
    return dict(request)


def _option_keys(fm: dict) -> frozenset[str]:
    return frozenset(str(o.get("key")) for o in inbox_questions.normalize_options(fm.get("options"))
                     if str(o.get("key") or "") and str(o.get("key")) not in _GENERIC_KEYS)


def _vetted_request(memory_path: Path, kind: str, fm: dict, rule: str, request) -> dict:
    """A judged or record rule's request, held to the one shape that rule produces for this question."""
    action = str(request.get("action") or "") if isinstance(request, dict) else ""
    if action not in VETTED_RULES[rule][1]:
        raise Unvetted("bad_action")
    if action in ("merge", "reject"):
        from api.services.id_utils import resolve_entity_file

        out = _strict(request, {"action": {action}, "merge_target": None})
        wanted = resolve_entity_file(Path(memory_path), out["merge_target"])
        hinted = resolve_entity_file(Path(memory_path), str(fm.get("merge_target_hint") or ""))
        if wanted is None or hinted is None or wanted != hinted:
            raise Unvetted("other_target")   # only the page the question itself names
        return out
    if action == "resolve":
        if kind == "normalization":
            return _strict(request, {"action": {"resolve"}, "option_key": {"0"}})
        if kind == "followup":
            return _strict(request, {"action": {"resolve"}, "option_key": set(_followup_choices(memory_path, fm)[0])})
        return _strict(request, {"action": {"resolve"}, "option_key": set(_option_keys(fm))})
    if action == "answer":
        out = _strict(request, {"action": {"answer"}, "answer": None})
        if len(out["answer"]) > MAX_ANSWER_CHARS:
            raise Unvetted("bad_request")
        return out
    return _strict(request, {"action": {action}})


def _vetted_quote(memory_path: Path, quote) -> dict:
    """The person's own words, located again in their own turn (``persons_span``) — or refused."""
    if (not isinstance(quote, dict) or not _EPISODE_ID.fullmatch(str(quote.get("episode") or ""))
            or not isinstance(quote.get("quote"), str) or not quote["quote"].strip()):
        raise Unvetted("bad_quote")
    if persons_span(memory_path, quote["episode"], quote["quote"]) is None:
        raise Unvetted("not_the_persons_words")
    return {"episode": quote["episode"], "quote": quote["quote"]}


def _vetted_guard(memory_path: Path, guard, required: dict) -> dict:
    """The row's page hashes: at least every page the decision reads (``required``, as :func:`_guard` names them), each
    still as the trace read it."""
    if not isinstance(guard, dict) or any(not isinstance(k, str) or (v is not None and not isinstance(v, str))
                                          for k, v in guard.items()):
        raise Unvetted("bad_guard")
    if not set(required) <= set(guard):
        raise Unvetted("thin_guard")
    for rel, digest in guard.items():
        if not rel.startswith("entities/") or ".." in rel.split("/"):
            raise Unvetted("bad_guard")
        if _hash(Path(memory_path) / rel) != digest:
            raise Unvetted("changed")
    return dict(guard)


def _vetted_author(rule: str, plan: dict) -> tuple[str | None, str | None]:
    """``(model, engine)`` for the commit's author: only a rule an engine read may name them, and only a model id the
    named engine uses; any other rule is authored as Sleep's own (``cicada``)."""
    if rule not in VETTED_ENGINE_RULES:
        return None, None
    model, engine = plan.get("model"), plan.get("engine")
    if model is None and engine is None:
        return None, None
    pattern = _ENGINE_MODELS.get(engine) if isinstance(engine, str) else None
    if pattern is None or not isinstance(model, str) or not pattern.fullmatch(model):
        raise Unvetted("bad_model")
    return model, engine


def vetted_decision(memory_path: Path, row: dict) -> tuple[Decision, str | None]:
    """A trace row the coordinator kept → ``(decision, engine label)``. The row only CHOOSES a question; the server
    decides whether that answer may still be given, against the bank as it is now, whatever the body says:

    * the question file is byte-for-byte what was traced, its kind is the row's, and the person has not put it off,
      taken a settle back or kept it as theirs; a name question (``asks: name``) settles only on the person's words;
    * the rule is one :data:`VETTED_RULES` knows, for this kind, with exactly the request shape it produces;
    * an engine-free rule is decided again now and must give the same answer (that decision is the one applied);
    * a judged rule needs ``policy()`` to still say ``needs_judge`` — so the person, type-mismatch and same-page
      refusals hold again — and a guard over at least every page the judge reads, each unchanged;
    * ``said_on_record`` needs the person's own words, located again in their own turn of a conversation that does not
      raise the question, said after every side of it; it alone may carry an ``answer``;
    * the model and engine name the author only for a rule an engine read, and only as an id that engine uses.

    Refused (:class:`Unvetted`, a short code) otherwise. The settle checks the pages again under admission."""
    memory_path = Path(memory_path)
    if not isinstance(row, dict):
        raise Unvetted("bad_row")
    item_id = str(row.get("id") or "")
    if not _VETTED_ID.fullmatch(item_id):
        raise Unvetted("bad_id")
    plan = row.get("apply")
    if not isinstance(plan, dict):
        raise Unvetted("not_decided")
    path = _inbox(memory_path) / f"{item_id}.md"
    try:
        raw = path.read_bytes()
        fm = dict(markdown_parser.parse(path).frontmatter)
    except Exception:  # noqa: BLE001 — gone or unreadable
        raise Unvetted("gone") from None
    if str(plan.get("item_sha256") or "") != _sha256(raw):
        raise Unvetted("changed")
    kind = str(fm.get("kind") or "")
    if str(row.get("kind") or "") != kind:
        raise Unvetted("changed")
    today = date.today().isoformat()
    if _blocked(fm, today):
        raise Unvetted("the_persons")
    rule = str(plan.get("rule") or "")
    if rule not in VETTED_RULES:
        raise Unvetted("bad_rule")
    kinds, _actions = VETTED_RULES[rule]
    if (kinds is not None and kind not in kinds) or kind in NEVER:
        raise Unvetted("bad_rule")
    if str(fm.get("asks") or "") == "name" and rule != "said_on_record":
        raise Unvetted("the_persons")   # who someone is: only the person's own words (ruling 29, role_people)
    if (str(fm.get("asks") or "") == "sources") != (rule == "named_account") and rule != "subject_gone":
        # Where to check (ruling 36 D5): only its own rule settles it, and its rule settles nothing else.
        raise Unvetted("the_persons" if str(fm.get("asks") or "") == "sources" else "bad_rule")
    request = plan.get("request")
    if request is not None and not isinstance(request, dict):
        raise Unvetted("bad_request")
    fresh, why = policy(memory_path, path, fm, today=today)
    entity_id = str(fm.get("entity_id") or "")

    if rule == SAID_LATER:
        fresh = said_later_decision(memory_path, item_id, fm)
    if rule in silence_close.RULES and fresh is None:
        fresh = silence_close.Pass(memory_path, today=today).decide(path, fm)[0]
    if rule in ENGINE_FREE or rule == SAID_LATER:
        if fresh is None or fresh.rule != rule or fresh.request != request:
            raise Unvetted("changed")
        _vetted_guard(memory_path, plan.get("guard") or {}, fresh.guard)
        fresh.fingerprint = raw
        return fresh, None

    if rule == "said_on_record":
        if fresh is not None or why in _RECORD_SKIP:
            raise Unvetted("changed")
        if plan.get("quote") is None:
            raise Unvetted("bad_quote")
        quote = _vetted_quote(memory_path, plan.get("quote"))
        floor = _record_floor(memory_path, fm)
        if floor is None or (floor and _day(quote["episode"]) <= floor):
            raise Unvetted("not_after_the_question")
        if quote["episode"] in _record_cited(memory_path, fm):
            raise Unvetted("not_after_the_question")   # the conversation a question rests on never answers it
        request = _vetted_request(memory_path, kind, fm, rule, request)
        label = ""
        if request.get("action") == "resolve":
            labels = (_followup_choices(memory_path, fm)[0] if kind == "followup" else
                      {str(o.get("key")): str(o.get("label") or "")
                       for o in inbox_questions.normalize_options(fm.get("options"))})
            label = labels.get(request["option_key"], "")
        if not answer_supported(memory_path, fm, request, quote["quote"], label=label):
            raise Unvetted("quote_says_otherwise")   # the person's words, but not saying this answer
        required = _guard(memory_path, entity_id)
    else:   # a judge's rule
        if fresh is not None or why != "needs_judge" or kind not in JUDGED_KINDS:
            raise Unvetted("not_judged")
        quote = _vetted_quote(memory_path, plan["quote"]) if plan.get("quote") is not None else None
        if quote is not None and rule != "judged_conflict":
            raise Unvetted("bad_quote")
        required = _guard(memory_path, entity_id, *([str(fm.get("merge_target_hint") or "")]
                                                     if kind == "merge_suggestion" else []))
    request = _vetted_request(memory_path, kind, fm, rule, request)
    guard = _vetted_guard(memory_path, plan.get("guard") or {}, required)
    model, engine = _vetted_author(rule, plan)
    reason = _reason({"reason": plan.get("reason")}) if isinstance(plan.get("reason"), str) else ""
    answer = " ".join(str(plan.get("answer") or "").split())[:MAX_REASON_CHARS]
    return Decision(item_id, kind, rule, request, answer=answer, quote=quote, model=model, fingerprint=raw,
                    guard=guard, reason=reason), engine


async def apply_vetted(memory_path: Path, settings, rows: list[dict]) -> dict:
    """Settle exactly the rows the coordinator kept from a trace, one at a time, each under the bank's write admission
    through the person's own resolver as Sleep's undoable commit (:func:`apply`), stopping once Sleep holds the pages.
    Busy for an updater while it runs, like the tidy. Answers per id: ``settled``, ``changed`` (the question or a page
    it read moved since the trace: left as it is), ``refused`` (with a code) or ``not_reached`` (the run stopped)."""
    memory_path = Path(memory_path)
    report = Report()
    started_at = _now()
    results: list[dict] = []
    seen: set[str] = set()
    _TIDY.update(running=True, report=report, bank=os.path.realpath(memory_path), started_at=started_at)
    try:
        if not (memory_path / ".git").exists():
            report.stopped = "no_git"
        for row in rows:
            item_id = str(row.get("id") or "")[:120] if isinstance(row, dict) else ""
            if report.stopped:
                results.append({"id": item_id, "outcome": "not_reached"})
                continue
            if item_id in seen:
                results.append({"id": item_id, "outcome": "refused", "why": "duplicate"})
                continue
            seen.add(item_id)
            try:
                d, engine = vetted_decision(memory_path, row)
            except Unvetted as exc:
                report.asked += 1
                report.count(str(row.get("kind") or "") if isinstance(row, dict) else "", f"refused:{exc}")
                results.append({"id": item_id, "outcome": "refused", "why": str(exc)})
                continue
            if _sleep_holds(True):
                report.stopped = "sleep_running"
                results.append({"id": item_id, "outcome": "not_reached"})
                continue
            before = report.settled
            if not await _settle_one(memory_path, settings, d, report, engine=engine, admitted=True):
                results.append({"id": item_id, "outcome": "not_reached"})
                continue
            results.append({"id": item_id, "outcome": "settled" if report.settled > before else "changed"})
        if report.settled:
            from api.services import state_dictionary

            await state_dictionary.refresh_admitted(memory_path, settings)
    finally:
        _TIDY["running"] = False
        _save_tidy(memory_path, report, running=False, started_at=started_at)
    out = report.as_dict()
    out["results"] = results
    return out


# --------------------------------------------------------------------------- the list and the undo


def quote_for(memory_path: Path, rec: dict) -> tuple[str, str]:
    """``(quote, episode)`` for a Sleep record that rests on the person's words, read through its span."""
    from api.services import evidence

    span = rec.get("evidence") if isinstance(rec.get("evidence"), dict) else None
    if not span:
        return "", ""
    episode = str(span.get("episode") or "")
    text = evidence.source_text(Path(memory_path), episode) or ""
    try:
        start, end = int(span.get("start")), int(span.get("end"))
    except (TypeError, ValueError):
        return "", episode
    return " ".join(text[start:end].split())[:240], episode


def _git_bytes(memory_path: Path, rev_path: str) -> bytes | None:
    proc = subprocess.run(["git", "-C", str(memory_path), "cat-file", "blob", rev_path], capture_output=True)
    return proc.stdout if proc.returncode == 0 else None


def _commit_of(memory_path: Path, record_rel: str) -> str:
    proc = subprocess.run(["git", "-C", str(memory_path), "log", "-1", "--diff-filter=A", "--format=%H", "--",
                           record_rel], capture_output=True, text=True, encoding="utf-8")
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _changed(memory_path: Path, sha: str) -> list[str]:
    proc = subprocess.run(["git", "-C", str(memory_path), "diff-tree", "-r", "-z", "--no-commit-id", "--name-only",
                           "--no-renames", f"{sha}^", sha], capture_output=True)
    if proc.returncode != 0:
        raise NotUndoable("The settle's commit could not be read; nothing was changed.")
    return [p for p in proc.stdout.decode("utf-8", "replace").split("\0") if p]


def _reverse(memory_path: Path, current: bytes, after: bytes, before: bytes) -> bytes | None:
    """``current`` with the change ``before → after`` taken back (three-way; ``None`` on a conflict)."""
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for name, data in (("current", current), ("after", after), ("before", before)):
            p = os.path.join(tmp, name)
            with open(p, "wb") as fh:
                fh.write(data)
            files.append(p)
        proc = subprocess.run(["git", "merge-file", "-p", "-q", *files], capture_output=True)
    return proc.stdout if proc.returncode == 0 else None


#: What a night's fading rewrites on a page: a fact's confidence and how far it is charged, and the page's own beside its
#: count of writes. None of it is anybody's word about the fact.
_FADED = ("confidence", "decayed_through", "faded_by_age")
_FADED_HEAD = re.compile(r"^(confidence|decayed_through|version): .*$", re.M)


def _fact_lines(text: str) -> dict[str, tuple[str, dict]]:
    """``{claim id: (its line, parsed)}`` of a page's or a ledger's one-JSON-line-a-claim block."""
    import json

    out = {}
    for line in text.split("\n"):
        if line.startswith("{") and '"id"' in line:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("id"):
                out[str(row["id"])] = (line, row)
    return out


def _reverse_faded(memory_path: Path, current: bytes, after: bytes, before: bytes) -> bytes | None:
    """:func:`_reverse` when fading wrote on the same lines since: what fading alone changed is set aside, the settle taken
    back, and the fading put back on what the settle had not weighed itself. A fact whose confidence the settle set returns to
    what it held before, and the next night charges it from there. ``None`` as before when anything else changed."""
    from api.services.claims import _jsonl_line

    try:
        c, a, b = (x.decode("utf-8") for x in (current, after, before))
    except UnicodeDecodeError:
        return None

    def head(text: str) -> tuple[str, str]:
        end = text.find("\n---", 3) if text.startswith("---") else -1
        return (text[:end], text[end:]) if end >= 0 else ("", text)

    def bare(row: dict) -> dict:
        return {k: v for k, v in row.items() if k not in _FADED}

    def weights(row: dict) -> dict:
        return {k: row[k] for k in _FADED if k in row}

    now, then, old = _fact_lines(c), _fact_lines(a), _fact_lines(b)
    faded = {i for i, (line, row) in now.items() if i in then and line != then[i][0] and bare(row) == bare(then[i][1])}
    (c_head, c_rest), a_head, b_head = head(c), head(a)[0], head(b)[0]
    heads = [{m.group(1): m.group(0) for m in _FADED_HEAD.finditer(h)} for h in (c_head, a_head, b_head)]
    keys = {k for k in heads[0] if k in heads[1] and k in heads[2] and heads[0][k] != heads[1][k]}
    if not faded and not keys:
        return None
    lines = {now[i][0]: then[i][0] for i in faded}
    aside = (_FADED_HEAD.sub(lambda m: heads[1][m.group(1)] if m.group(1) in keys else m.group(0), c_head)
             + "\n".join(lines.get(x, x) for x in c_rest.split("\n")))
    undone = _reverse(memory_path, aside.encode("utf-8"), after, before)
    if undone is None:
        return None
    u_head, u_rest = head(undone.decode("utf-8"))
    keep = {k for k in keys if k == "version" or heads[1][k] == heads[2][k]}
    back = {}
    for i, (line, row) in _fact_lines(u_rest).items():
        if i in faded and (i not in old or weights(old[i][1]) == weights(then[i][1])):
            back[line] = _jsonl_line({**bare(row), **weights(now[i][1])})
    return (_FADED_HEAD.sub(lambda m: heads[0][m.group(1)] if m.group(1) in keep else m.group(0), u_head)
            + "\n".join(back.get(x, x) for x in u_rest.split("\n"))).encode("utf-8")


_LIST_FILES = frozenset({"_merge_rejected.yaml", "_predicates.yaml", "_redirects.yaml"})


def _reverse_list(rel: str, current: bytes, after: bytes, before: bytes) -> bytes | None:
    """The two bank lists a settle may add to — the pairs kept apart (``_merge_rejected.yaml``, kept sorted, so a
    later pair lands next to ours) and the confirmed label folds (``_predicates.yaml``) — taken back by meaning when
    the lines collide: only the entries this settle added are removed, anything added since stays."""
    import yaml

    try:
        b, a, c = (yaml.safe_load(x.decode("utf-8")) or {} for x in (before, after, current))
    except (yaml.YAMLError, UnicodeDecodeError):
        return None
    if not all(isinstance(x, dict) for x in (b, a, c)):
        return None
    if rel == "_merge_rejected.yaml":
        # Both lists (the person's "different" answers and their splits, G227 follow-up), each by meaning: what the
        # change added leaves, what it removed (a join clears its pair) comes back, anything written since stays.
        for key in ("rejected", "split"):
            def pairs(x, key=key):
                return [tuple(sorted(map(str, r))) for r in (x.get(key) or []) if isinstance(r, (list, tuple))]
            added = set(pairs(a)) - set(pairs(b))
            removed = set(pairs(b)) - set(pairs(a))
            kept = (set(pairs(c)) - added) | removed
            if kept or key == "rejected":
                c[key] = [list(p) for p in sorted(kept)]
            else:
                c.pop(key, None)
        # The person's "same" answers (`merge_rejections.SAME_KEY`), a name to its page: never sorted inside the pair.
        bs, as_, cs = ({str(r[0]): str(r[1]) for r in x.get("same") or [] if isinstance(r, (list, tuple)) and len(r) == 2}
                       for x in (b, a, c))
        for name in set(as_) | set(bs):
            if as_.get(name) != bs.get(name) and cs.get(name) == as_.get(name):
                cs.pop(name, None)
                if name in bs:
                    cs[name] = bs[name]
        if cs:
            c["same"] = [[k, v] for k, v in sorted(cs.items())]
        else:
            c.pop("same", None)
        return yaml.safe_dump(c, allow_unicode=True, sort_keys=False).encode("utf-8")
    if rel == "_redirects.yaml":
        from api.services import page_redirects

        return page_redirects.reverse(current, after, before)
    if rel == "_predicates.yaml":
        bf, af = dict(b.get("confirmed_folds") or {}), dict(a.get("confirmed_folds") or {})
        cf = dict(c.get("confirmed_folds") or {})
        for key, value in af.items():
            if bf.get(key) != value and cf.get(key) == value:
                cf.pop(key)
        c["confirmed_folds"] = cf
        return yaml.safe_dump(c, allow_unicode=True, sort_keys=False).encode("utf-8")
    return None


def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    settle_guard.writing(path)   # inside a settle: what the file holds now is its picture (`settle_guard`)
    tmp = private_store.stage(path, data)
    try:
        private_store.replace(tmp, path)
        settle_guard.wrote(path, data)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _remove(path: Path) -> None:
    """Remove a file the undo took out, saying so to the settle guard."""
    settle_guard.writing(path)
    private_store.unlink(path)
    settle_guard.wrote(path, None)


def _clashes(memory_path: Path, sha: str, page: str) -> bool:
    """Something was written on the page, or in a ledger of its, in the same place as the commit's own change."""
    for rel in join_undo.unit(page):
        b, a = (_git_bytes(memory_path, f"{rev}:{rel}") for rev in (f"{sha}^", sha))
        now = private_store.read_bytes(memory_path / rel) if (memory_path / rel).is_file() else None
        if now != a and b != a and (None in (b, a, now) or _reverse(memory_path, now, a, b) is None):
            return True
    return False


def _rebuilt(memory_path: Path, sha: str, changed: list[str], fm: dict) -> dict[str, dict]:
    """The pages of a join that go back whole, with what is put on each afterwards (`join_undo.plan`): the joined page when
    only Cicada's own steps wrote on it since, and any other page of the join such a step wrote on in the same place."""
    two = [f"entities/{fm.get(key)}.md" for key in ("entity_id", "merge_target_hint")]
    gone = next((r for r in two if r in changed and _git_bytes(memory_path, f"{sha}:{r}") is None), None)
    out: dict[str, dict] = {}
    for rel in dict.fromkeys(page_ledgers.page_of(r) or r for r in changed if r.startswith("entities/")):
        page = memory_path / rel
        after = _git_bytes(memory_path, f"{sha}:{rel}")
        if after is None or not page.is_file() or private_store.read_bytes(page) == after:
            continue   # gone with the join, or nothing wrote on it since (a page's bytes move whenever its ledgers do)
        joined = rel in two
        if not joined and not _clashes(memory_path, sha, rel) or not join_undo.only_cicada(memory_path, sha, rel):
            continue
        plan = join_undo.plan(memory_path, sha, rel, gone if joined else None, joined_page=joined)
        if plan is not None:
            out[rel] = plan
    return out


def undo(memory_path: Path, item_id: str) -> tuple[str, list[str], list[str], dict]:
    """Take back one of Sleep's settles: the reverse of its commit, applied onto each file as it is now (refused whole
    when anything since conflicts with it), and the question back in the inbox, marked so Sleep never settles it
    again. Returns ``(restored id, paths, manifest lines, the record)``. The caller holds the bank and commits."""
    from api.services import inbox_service

    memory_path = Path(memory_path)
    if not re.fullmatch(r"inbox-\d{3,}", item_id or ""):
        raise NotUndoable("No such settled question.")
    record_rel = f"inbox/{SETTLED_DIR}/{item_id}.md"
    rec_path = memory_path / record_rel
    if not rec_path.exists():
        raise NotUndoable("No such settled question.")
    parsed = markdown_parser.parse(rec_path)
    fm = dict(parsed.frontmatter)
    rec = fm.pop("settled", None)
    if not isinstance(rec, dict) or rec.get("group") != GROUP:
        raise NotUndoable("No such settled question.")
    sha = _commit_of(memory_path, record_rel)
    if not sha:
        raise NotUndoable("The settle's commit could not be found; nothing was changed.")
    writes: list[tuple[str, bytes | None]] = []
    own = own_paths(memory_path, sha, item_id)   # a commit of several settles: only this question's files are its own
    changed = [rel for rel in _changed(memory_path, sha) if own is None or rel in own]
    # A join on whose pages only Cicada's own steps wrote since goes back page by page (`join_undo`), never line by line.
    rebuilt = _rebuilt(memory_path, sha, changed, fm) if rec.get("rule") in JOINS else {}
    whole = {r for page in rebuilt for r in join_undo.unit(page)}
    for rel in dict.fromkeys([*changed, *sorted(whole)]):
        if rel in (f"inbox/{item_id}.md", record_rel):
            continue   # the question and its record are put back below
        before = _git_bytes(memory_path, f"{sha}^:{rel}")
        after = _git_bytes(memory_path, f"{sha}:{rel}")
        target = memory_path / rel
        current = private_store.read_bytes(target) if target.is_file() else None
        if current == before:
            continue
        if current == after or rel in whole:
            writes.append((rel, before))
        elif before is None and None not in (current, after) and rel in _LIST_FILES:
            merged = _reverse_list(rel, current, after, b"")
            if merged is None:
                raise NotUndoable("The list of pairs kept apart could not be read; nothing was changed.")
            writes.append((rel, merged))
        elif None not in (current, after, before):
            merged = _reverse(memory_path, current, after, before)
            if merged is None and rel.startswith("entities/"):
                merged = _reverse_faded(memory_path, current, after, before)
            if merged is None:
                merged = _reverse_list(rel, current, after, before)
            if merged is None:
                what = ("the list of pairs kept apart" if rel == "_merge_rejected.yaml"
                        else "the label map" if rel == "_predicates.yaml" else "the page")
                raise NotUndoable(f"{what[0].upper()}{what[1:]} changed since Sleep settled this, in the same place; "
                                  "nothing was changed. Answer the question in the app instead.")
            writes.append((rel, merged))
        else:
            raise NotUndoable("A page this settle wrote was moved or removed since; nothing was changed.")
    paths, lines = [], []
    for rel, data in writes:
        target = memory_path / rel
        if data is None:
            settle_guard.writing(target)
            private_store.unlink(target, missing_ok=True)
            settle_guard.wrote(target, None)
        else:
            _write_bytes(target, data)
        paths.append(rel)
        lines.append(f"{rel}: updated (source: {item_id}, trigger: inbox/sleep-settle/undone)")
    for rel, patch in {r: p for patches in rebuilt.values() for r, p in patches.items() if p}.items():
        join_undo.put(memory_path, rel, patch)
        paths += [r for r in join_undo.unit(rel) if r not in paths and (r == rel or (memory_path / r).exists())]
    if rec.get("rule") in ALIAS_RULES:
        # 2026-11-24 (`alias_collisions`): taking back the removal of a name is the person keeping it. The page is back as it
        # was (above); the name is marked kept so it is never removed or proposed for removal again, and the question does
        # not come back (it was never theirs to answer: Sleep read two things).
        from api.services import wrong_aliases

        for row in rec.get("alias_apart") or []:
            page = memory_path / "entities" / f"{str((row or {}).get('page') or '')}.md"
            if page.is_file() and wrong_aliases.remember_kept(page, [str((row or {}).get("alias") or "")]):
                rel = page.relative_to(memory_path).as_posix()
                if rel not in paths:
                    paths.append(rel)
                    lines.append(f"{rel}: updated (source: {item_id}, trigger: inbox/sleep-settle/undone)")
        _remove(rec_path)
        bank_index.invalidate(memory_path)
        markdown_parser.invalidate_pages(os.path.realpath(memory_path))
        paths.append(record_rel)
        lines.append(f"{record_rel}: removed (source: {item_id}, trigger: inbox/sleep-settle/undone)")
        return item_id, paths, lines, rec
    if rec.get("rule") in JOINS:
        # Ruling 74b: taking back Sleep's join of a held full name is the person saying they are two people. The
        # question does not come back: the pair is kept apart by the writer their own "No, different" uses
        # (`inbox_service.reject_effects`), inside this one undo, so nothing asks or joins them again.
        from types import SimpleNamespace

        other = str(fm.get("merge_target_hint") or "")
        effects = inbox_service.reject_effects(SimpleNamespace(memory_path=memory_path), fm,
                                               str(fm.get("entity_id") or ""), other, [other])
        for line in effects:
            rel = line.split(": ", 1)[0]
            if rel not in paths:
                paths.append(rel)
            lines.append(line.replace("trigger: inbox/merge_suggestion/rejected", "trigger: inbox/sleep-settle/undone"))
        _remove(rec_path)
        bank_index.invalidate(memory_path)
        markdown_parser.invalidate_pages(os.path.realpath(memory_path))
        paths.append(record_rel)
        lines.append(f"{record_rel}: removed (source: {item_id}, trigger: inbox/sleep-settle/undone)")
        return item_id, paths, lines, rec
    inbox_dir = _inbox(memory_path)
    restored = item_id
    if (inbox_dir / f"{restored}.md").exists():   # never replace a question that took the number since
        restored = f"inbox-{inbox_service.next_inbox_num(inbox_dir):03d}"
    markdown_parser.write(inbox_dir / f"{restored}.md", {**fm, UNDONE_KEY: "undone"}, parsed.body)
    _remove(rec_path)
    bank_index.invalidate(memory_path)
    markdown_parser.invalidate_pages(os.path.realpath(memory_path))
    paths += [f"inbox/{restored}.md", record_rel]
    lines.append(f"inbox/{restored}.md: reopened (source: {item_id}, trigger: inbox/sleep-settle/undone)")
    return restored, paths, lines, rec


def undo_committed(memory_path: Path, item_id: str, *, before: dict[str, bytes | None] | None = None) -> tuple[str, dict]:
    """:func:`undo` and its commit as one write, under the bank's page lock: ``(restored id, the record)``. The caller holds
    the bank's write admission. The picture of the tree is taken before the first file is touched; if anything fails before
    the commit lands (the undo refused part-way, the index locked, a hook, a stop) every file is put back exactly as it was
    (`settle_guard`) and the error propagates: the settle stays settled, nothing is half-undone. ``before`` is the person's
    own uncommitted edits (``git_service.snapshot_dirty``), committed apart first."""
    from api.services import page_lock, web_settle

    memory_path = Path(memory_path)
    with page_lock.page_lock(memory_path):
        try:
            mark = settle_guard.take(memory_path)
        except settle_guard.TreeUnreadable:
            raise NotUndoable("The memory's folder could not be read, so nothing was changed.") from None
        with settle_guard.activate(mark):
            try:
                target, paths, lines, rec = undo(memory_path, item_id)
            except BaseException:
                settle_guard.put_back(mark)
                raise
            try:
                web_settle.commit_sync(memory_path, web_settle.commit_message("Sleep's settle undone", lines, authors=["user"]),
                                       paths, before=before)
            except BaseException as exc:
                if not mark.landed:
                    settle_guard.put_back(mark)
                    raise
                settle_guard.after_landing(exc)   # the undo is committed: a step after it that failed does not undo it
        return target, rec


def record_undo(memory_path: Path, item_id: str, rec: dict) -> None:
    """The person took Sleep's assumption back: a grounded reward against that rule (G113), ids and enums only."""
    from api.services import telemetry

    try:
        telemetry.record(telemetry.UsageEvent(
            kind="resolution", stage="feedback", bank=Path(memory_path).name, invocations=0, billing="free",
            refs={"item_id": item_id, "kind": None, "action": "undo", "verdict": "overruled", "by": "person",
                  "settled_by": GROUP, "rule": str(rec.get("rule") or "") or None}))
    except Exception:  # noqa: BLE001
        pass
