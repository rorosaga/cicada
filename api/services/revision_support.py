"""Before an edited conversation withdraws a fact, find where the fact is still said (G104, 2026-12-06).

An edit withdraws a claim only the removed text said (`episode_revision.reanchor`, `settle`). Two things made that test
wrong in the story runs (`benchmarks/consolidation/revision_e2e.py`):

* **A claim with no located words was never withdrawn.** When the first read's quote did not locate (the model wrote
  "registered" for "signed up"), the claim carries a ``reasoning`` entry, not a span: the re-anchor cannot place it,
  so it stayed current after the sentence it came from was deleted (r13: 2 of 2 runs on ``dev``, 6 of 6 earlier).
* **A fact a second conversation also says was withdrawn** when that conversation's own read did not credit it ("Ottilie,
  who lives in Bergen, is visiting" read as a visit only): the claim cites the first conversation alone, so removing it
  there removed it from memory, though the bank still holds words that say it (r16, r17: 2 of 24 runs).

Both are the same miss: where the claim's words are. This step finds them, once per edited conversation, before Stage 2
opens the write window (pages and held lines read only):

* **Candidates** (:func:`candidates`, :func:`kind_of`): an open claim Cicada may close on a revision
  (`episode_revision._closable`: never the person's own, an agent's, an event, a record or a book's mark), resting on
  that one conversation alone, that the re-anchor would withdraw (``gone``: its spans are only in removed text) or
  cannot place (``unplaced``: a ``reasoning`` entry minted on the version Sleep read, alone or beside spans the edit
  took out). Only a revision that took text out.
* **Where to look** (:func:`_others_of`): for an ``unplaced`` fact the version Sleep read; for both kinds the other
  conversations its pages and held lines cite (``source_episodes``, a held line's ``heard_in``), those citing both of its
  things first, then those of the more particular thing, at most :data:`MAX_OTHERS`. The person's own page
  (``owner: true``) cites nearly every conversation and is never the reason to look.
* **Two readings** (:func:`read`): Sleep's small judge is asked to copy, word for word, every place in those
  conversations that states each fact; the cycle's main model is asked the same about every fact the first placed.
  Each quote is located exactly (`evidence.verify`: exact, whitespace, case; never fuzzy); one that does not locate is
  nothing. **Only what both agree on counts** (:func:`_agreed`): words of another conversation both placed (overlapping
  spans); else the version read's removed text when both placed the fact there alone; else words of the version read
  both placed that the edit kept. A failed or unreadable call agrees on nothing.
* **What it does** (:func:`apply`, in the claim pipeline before the re-anchor, on pages and held lines alike):

  - another conversation's words: that span is added and the conversation joins ``source_episodes``. The claim no
    longer rests on the edited conversation alone, so nothing withdraws it; a new value the revision reads then meets
    a claim two conversations hold, and Stage 3 treats it as any such disagreement.
  - the version read's words, for an ``unplaced`` claim: the spans replace its ``reasoning`` entry, and the ordinary
    re-anchor decides, exactly as for a claim whose quote located the first time (moved when the words are still
    there, withdrawn when they are only in removed text).

**The worst a wrong reading costs:** both readers placing a fact on words that do not state it. In another conversation
that keeps open a claim that would have been withdrawn, with a span the person can open and check; in the version read
it withdraws a claim only when both place it only in what the edit took out.
At most :data:`MAX_FACTS` facts and :data:`MAX_DOCS` conversations per reading, :data:`MAX_REVISIONS` readings a batch;
no call when there is no candidate, a second only for facts the first placed. No word list of any language is used
here."""
from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from loguru import logger

from api.services import episode_revision as er
from api.services import evidence
from api.services.claims import Claim, Evidence

#: Metered with the other readings of an edited conversation (`sleep_spend.LINE_STAGES`, `engine_roles`).
STAGE = "revision_pair"
MAX_FACTS = 12
MAX_REVISIONS = 12
MAX_OTHERS = 3
MAX_DOCS = 6
MAX_DOC_CHARS = 6000
MAX_FACT_CHARS = 240
GONE, UNPLACED = "gone", "unplaced"

PROMPT = """[Where is each fact said?] Facts were recorded from the conversations below. For each FACT, copy the words \
of the listed conversations that state it, exactly as they are written there: word for word, the sentence or the part \
of it that says the fact. Give every place that states it, in each conversation listed for it. Give no quote for a \
fact a conversation does not state, and never words that only name the thing without saying the fact.

{docs}

FACTS:
{facts}

Reply with JSON only: {{"facts": [{{"fact": "<fact id>", "quotes": [{{"conversation": "<letter>", "words": "<exact \
words>"}}]}}]}}"""


@dataclass
class Candidate:
    claim: Claim
    rev: er.Revision
    kind: str
    others: list[str]


@dataclass
class Found:
    """What a reading located for one claim: ``spans`` in other conversations, ``prior`` on the version read."""
    claim_id: str
    episode: str
    spans: list[Evidence] = field(default_factory=list)
    prior: list[Evidence] = field(default_factory=list)


@dataclass
class Reading:
    found: dict[str, Found] = field(default_factory=dict)
    candidates: int = 0
    calls: int = 0
    failed: int = 0
    elsewhere: int = 0
    placed: int = 0
    removed_only: int = 0


def _support(c: Claim) -> set[str]:
    return {e.episode for e in c.evidence if e.episode} | {s for s in c.source_episodes or [] if s}


def kind_of(c: Claim, rev: er.Revision) -> str | None:
    """``gone`` when the re-anchor would withdraw ``c`` on ``rev``, ``unplaced`` when it cannot place it, else ``None``.
    Read only: the re-anchor runs on a copy."""
    ep = rev.episode_id
    if not rev.closes or rev.book or not rev.removed or not er._closable(c) or c.superseded_by:  # noqa: SLF001
        return None
    if _support(c) != {ep}:
        return None
    mine = [e for e in c.evidence if e.episode == ep]
    spans = [e for e in mine if e.is_span()]
    # A ``reasoning`` entry minted on the version read: a quote that did not locate, beside a span or alone. The
    # re-anchor cannot place it, so it never withdraws the claim; the words are looked for (``unplaced``).
    blind = any(not e.is_span() and e.hash in (rev.prior_hash, "") for e in mine)
    if blind:
        kept = any(e.hash == rev.hash or (er._on_prior(rev, e) and er._relocate(rev, e) is not None)  # noqa: SLF001
                   for e in spans)
        return None if kept else UNPLACED
    if spans:
        probe = copy.deepcopy(c)
        return GONE if c.id in er.reanchor({"": [probe]}, {ep: rev}).revised_out else None
    return UNPLACED if not mine else None


def _others_of(memory_path: Path) -> Callable[[list[str], str], list[str]]:
    """``(the claim's things, the edited conversation) -> the other conversations to look in``: those citing both
    things first, then those of the thing cited in fewer conversations (the more particular one). The person's own
    page (``owner: true``) cites nearly every conversation and points at none, so it is never the reason to look."""
    from api.services import bank_index, pending_store
    from api.services.id_utils import sanitize_id

    cites: dict[str, list[str]] = {}
    owner: set[str] = set()
    for entry in bank_index.files(memory_path, "entities"):
        fm = entry.frontmatter or {}
        stem = Path(str(entry.path)).stem
        if fm.get("owner") is True:
            owner.add(stem)
            continue
        if eps := [str(e) for e in fm.get("source_episodes") or [] if e]:
            cites.setdefault(stem, []).extend(eps)
    for line in pending_store.load(memory_path):
        if (key := sanitize_id(line.name)) not in owner:
            cites.setdefault(key, []).extend(line.episodes())

    def others(things: list[str], ep: str) -> list[str]:
        sets = [list(dict.fromkeys(e for e in cites.get(t, []) if e != ep)) for t in things if t not in owner]
        sets = sorted((s for s in sets if s), key=len)
        both = [e for e in sets[0] if all(e in s for s in sets[1:])] if len(sets) > 1 else []
        return list(dict.fromkeys([*both, *(e for s in sets for e in s)]))

    return others


def candidates(memory_path: Path, revisions: dict[str, er.Revision]) -> list[Candidate]:
    """The claims an edit would withdraw or cannot place, each with the other conversations its things are cited in."""
    from api.services import pending_store
    from api.services.claim_pipeline import _load_existing_claims_by_subject

    revisions = {i: r for i, r in revisions.items() if r.closes and r.removed and not r.book and not r.noop}
    if not revisions:
        return []
    pool: list[Claim] = [c for claims in _load_existing_claims_by_subject(memory_path).values() for c in claims]
    for line in pending_store.load(memory_path):
        for data in line.held_claims:
            try:
                pool.append(Claim.from_dict(data))
            except (TypeError, ValueError):
                continue
    others = None
    out: list[Candidate] = []
    seen: set[str] = set()
    for c in pool:
        if c.id in seen or c.valid_to is not None:
            continue
        eps = _support(c)
        rev = revisions.get(next(iter(eps))) if len(eps) == 1 else None
        if rev is None or (kind := kind_of(c, rev)) is None:
            continue
        seen.add(c.id)
        others = others or _others_of(memory_path)
        things = [c.subject] + ([str(c.object)] if c.object_kind == "node" and c.object else [])
        out.append(Candidate(c, rev, kind, others(things, rev.episode_id)[:MAX_OTHERS]))
    return out


def _text(memory_path: Path, doc: str) -> str | None:
    got = evidence.source_document(memory_path, doc)
    return got[1] if got else None


def prompt(group: list[Candidate], docs: dict[str, str], letters: dict[str, str], read_letter: str | None) -> str:
    blocks = []
    if read_letter:
        rev = group[0].rev
        body = rev.prior if len(rev.prior) <= MAX_DOC_CHARS else rev.prior[:MAX_DOC_CHARS] + "\n[...]"
        blocks.append(f"CONVERSATION {read_letter}:\n{body}")
    for doc, letter in letters.items():
        body = docs[doc]
        blocks.append(f"CONVERSATION {letter}:\n" + (body if len(body) <= MAX_DOC_CHARS
                                                     else body[:MAX_DOC_CHARS] + "\n[...]"))
    facts = []
    for i, cand in enumerate(group, 1):
        where = ([read_letter] if cand.kind == UNPLACED and read_letter else []) + \
            [letters[d] for d in cand.others if d in letters]
        said = (cand.claim.text or f"{cand.claim.subject} {cand.claim.predicate} {cand.claim.object}")[:MAX_FACT_CHARS]
        facts.append(f"F{i}: {said} (look in: {', '.join(where)})")
    return PROMPT.format(docs="\n\n".join(blocks), facts="\n".join(facts))


def quotes(reply) -> dict[str, list[tuple[str, str]]]:
    """``{fact id: [(letter, words)]}`` from a reply; anything malformed is nothing."""
    rows = reply.get("facts") if isinstance(reply, dict) else None
    out: dict[str, list[tuple[str, str]]] = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("fact"), str):
            continue
        for q in row.get("quotes") or [] if isinstance(row.get("quotes"), list) else []:
            if isinstance(q, dict) and isinstance(q.get("conversation"), str) and isinstance(q.get("words"), str) \
                    and q["words"].strip():
                out.setdefault(row["fact"].strip(), []).append((q["conversation"].strip(), q["words"]))
    return out


def _locate(memory_path: Path, cand: Candidate, got: list[tuple[str, str]], letters: dict[str, str],
            read_letter: str | None) -> Found:
    rev = cand.rev
    found = Found(cand.claim.id, rev.episode_id)
    by_letter = {v: k for k, v in letters.items()}
    for letter, words in got:
        if letter == read_letter and cand.kind == UNPLACED:
            ev = evidence.verify(None, rev.episode_id, words, text=rev.prior, kind_override=rev.override)
            if ev.is_span() and ev not in found.prior:
                found.prior.append(ev)
        elif (doc := by_letter.get(letter)) in cand.others:
            ev = evidence.verify(memory_path, doc, words)
            if ev.is_span() and ev not in found.spans:
                found.spans.append(ev)
    return found


def _removed_only(found: Found, rev: er.Revision) -> bool:
    return bool(found.prior) and not found.spans and all(er._relocate(rev, e) is None for e in found.prior)  # noqa: SLF001


def _overlap(a: Evidence, b: Evidence) -> bool:
    return a.episode == b.episode and a.hash == b.hash and a.start < b.end and b.start < a.end


def _agreed(first: Found, second: Found | None, rev: er.Revision) -> Found:
    """What two readings agree on, never more: words of another conversation both placed (overlapping spans there);
    else the version read's removed text when both placed the fact there alone; else words of the version read both
    placed that the edit kept. A missing second reading agrees on nothing."""
    out = Found(first.claim_id, first.episode)
    if second is None:
        return out

    def both(a: list[Evidence], b: list[Evidence]) -> list[Evidence]:
        got = [*(e for e in a if any(_overlap(e, o) for o in b)), *(o for o in b if any(_overlap(o, e) for e in a))]
        return [e for i, e in enumerate(got) if e not in got[:i]]

    out.spans = both(first.spans, second.spans)
    if out.spans:
        return out
    if _removed_only(first, rev) and _removed_only(second, rev):
        out.prior = [*first.prior, *(e for e in second.prior if e not in first.prior)]
    elif not _removed_only(first, rev) and not _removed_only(second, rev):
        out.prior = [e for e in both(first.prior, second.prior) if er._relocate(rev, e) is not None]  # noqa: SLF001
    return out


def read(memory_path: Path, revisions: dict[str, er.Revision], small: Callable[[str], dict] | None,
         main: Callable[[str], dict] | None, *, cancelled: Callable[[], bool] | None = None) -> Reading:
    """One reading per edited conversation with candidates; a second, by the main model, only for the facts the first
    places in removed text alone. Never raises; a miss is no finding."""
    out = Reading()
    if small is None or not revisions:
        return out
    try:
        cands = candidates(Path(memory_path), revisions)
    except Exception as exc:  # noqa: BLE001 - no candidates is the step not run
        logger.warning(f"Revision support: candidates unavailable ({type(exc).__name__})")
        return out
    by_ep: dict[str, list[Candidate]] = {}
    for cand in cands:
        by_ep.setdefault(cand.rev.episode_id, []).append(cand)
    for ep, group in list(by_ep.items())[:MAX_REVISIONS]:
        if cancelled is not None and cancelled():
            break
        group = group[:MAX_FACTS]
        out.candidates += len(group)
        docs: dict[str, str] = {}
        for doc in (d for cand in group for d in cand.others):
            if doc not in docs and len(docs) < MAX_DOCS and (text := _text(Path(memory_path), doc)):
                docs[doc] = text
        group = [c for c in group if c.kind == UNPLACED or any(d in docs for d in c.others)]
        if not group:
            continue
        read_letter = "A" if any(c.kind == UNPLACED for c in group) else None
        start = 1 if read_letter else 0
        letters = {doc: chr(ord("A") + start + i) for i, doc in enumerate(docs)}

        def ask(fn: Callable[[str], dict], cands: list[Candidate], docs: dict[str, str] = docs,
                letters: dict[str, str] = letters, read_letter: str | None = read_letter) -> dict[str, Found] | None:
            try:
                out.calls += 1
                got = quotes(fn(prompt(cands, docs, letters, read_letter)))
            except Exception as exc:  # noqa: BLE001 - a failed call finds nothing
                out.failed += 1
                logger.info(f"Revision support: a reading failed ({type(exc).__name__}); its claims stay")
                return None
            return {c.claim.id: _locate(Path(memory_path), c, got.get(f"F{i}", []), letters, read_letter)
                    for i, c in enumerate(cands, 1)}

        first = ask(small, group)
        if first is None:
            continue
        # A second reading, by the main model, of every fact the first placed: only what both agree on counts.
        doubt = [c for c in group if first[c.claim.id].spans or first[c.claim.id].prior]
        second = (ask(main, doubt) if main is not None else None) if doubt else {}
        for cand in group:
            f = first[cand.claim.id]
            if cand in doubt:
                f = _agreed(f, (second or {}).get(cand.claim.id), cand.rev)
                out.removed_only += bool(f.prior) and _removed_only(f, cand.rev)
            if f.spans or f.prior:
                out.found[cand.claim.id] = f
                out.elsewhere += bool(f.spans)
                out.placed += bool(f.prior)
    if out.calls:
        logger.info(f"Revision support: {out.candidates} fact(s) in {len(by_ep)} edited conversation(s), {out.calls} "
                    f"call(s): {out.elsewhere} said in another conversation, {out.placed} placed on the version read "
                    f"({out.removed_only} only in removed text), {out.failed} failed")
    return out


def apply(claims, found: dict[str, Found]) -> int:
    """Give each claim the words a reading located (in place): spans in other conversations, which join its
    ``source_episodes``; spans on the version read in place of its ``reasoning`` entry for that conversation. Idempotent;
    a claim no longer resting on the edited conversation alone is left as it is. Returns how many claims changed."""
    if not found:
        return 0
    changed = 0
    for c in claims:
        f = found.get(c.id)
        if f is None or c.valid_to is not None or _support(c) - {f.episode}:
            continue
        before = (list(c.evidence), list(c.source_episodes or []))
        if f.prior:
            c.evidence = [e for e in c.evidence if not (e.episode == f.episode and not e.is_span())]
            c.evidence.extend(e for e in f.prior if e not in c.evidence)
        for e in f.spans:
            if e not in c.evidence:
                c.evidence.append(e)
            if e.episode not in (c.source_episodes or []):
                c.source_episodes = [*(c.source_episodes or []), e.episode]
        changed += (list(c.evidence), list(c.source_episodes or [])) != before
    return changed
