"""Why Sleep decided: the model's own one line, and who decided (G118 slice 4, "reasoning as a citable source").

When Sleep acts on its own (closes a belief by picking a side, archives a fading page, folds a repeated fact into the
line that says it in full, joins two pages), the person could see what was said and when, but never "Cicada concluded
this because ..., by <model>". This module is the one shape for that, stored BESIDE what it explains, in the same write
and the same commit, by the writer that already makes the decision (no new file, no new writer):

* ``Claim.closed_why`` — a claim Sleep closed (a settled conflict, a web check);
* page frontmatter ``decided`` — a page-level decision: ``archive``, ``merge``, ``fold``; newest last, at most
  :data:`PAGE_LIMIT` rows (git keeps the older ones);
* ``settled.why`` on an ``inbox/settled/`` record — the model's own words beside the rule's fixed ``reason``.

The shape: ``{"why": str, "by": str, "at": "YYYY-MM-DD", "rule"?: str, "engine"?: str, "what"?: str, "ref"?: str}``.
``by`` is the model id that decided, or ``cicada`` for an engine-free rule (whose ``why`` is the rule's own sentence).

**A why is the model's words, never the person's.** It is not an evidence row (evidence stays spans, ``claims.Evidence``)
and no reader that settles a question, counts the 2+ rule or extracts claims reads it: those read ``evidence`` and
``source_episodes``, never these keys. It costs no prompt tokens: every why kept here is one the model already returned
(and that was discarded before this slice), or a rule's sentence.
"""
from __future__ import annotations

from typing import Any

#: The longest why kept, in characters (a one-line reason; the judges ask for one sentence).
MAX_CHARS = 240
#: Page frontmatter key for page-level decisions.
PAGE_KEY = "decided"
#: The most page-level decisions a page keeps in its frontmatter; older ones stay in git history.
PAGE_LIMIT = 12
#: What a page-level row may name (``what``).
PAGE_KINDS = ("archive", "merge", "fold")
#: ``by`` for an engine-free rule.
RULE = "cicada"
_KEYS = ("why", "by", "at", "rule", "engine", "what", "ref")


def clean(text: Any) -> str:
    """One line, at most :data:`MAX_CHARS`, secrets scrubbed (every writer scrubs)."""
    from api.services import episode_scrub

    line = " ".join(str(text or "").split())
    if len(line) > MAX_CHARS:
        line = line[: MAX_CHARS - 1].rstrip() + "…"
    return episode_scrub.scrub(line)[0] if line else ""


def make(why: Any, *, by: str | None, at: str, rule: str | None = None, engine: str | None = None,
         what: str | None = None, ref: str | None = None) -> dict | None:
    """The record, or ``None`` when there is no why to keep. ``by`` falls back to :data:`RULE`."""
    text = clean(why)
    if not text:
        return None
    out: dict[str, str] = {"why": text, "by": str(by or RULE), "at": str(at)[:10]}
    for key, value in (("rule", rule), ("engine", engine), ("what", what), ("ref", ref)):
        if value:
            out[key] = clean(value) if key == "ref" else str(value)
    return out


def read(value: Any) -> dict | None:
    """A stored why, forgiving: anything that is not a mapping with a ``why`` reads as none, and unknown keys drop."""
    if not isinstance(value, dict) or not str(value.get("why") or "").strip():
        return None
    return {k: str(value[k]) for k in _KEYS if value.get(k) not in (None, "")}


def page_rows(frontmatter: dict) -> list[dict]:
    rows = frontmatter.get(PAGE_KEY) if isinstance(frontmatter, dict) else None
    return [r for r in (read(row) for row in rows) if r] if isinstance(rows, list) else []


def add_to_page(frontmatter: dict, row: dict | None) -> None:
    """Append one page-level decision (newest last, the same row twice is one), keeping :data:`PAGE_LIMIT`."""
    if not row:
        return
    rows = page_rows(frontmatter)
    if row in rows:
        return
    frontmatter[PAGE_KEY] = [*rows, row][-PAGE_LIMIT:]


#: Transient key on a Stage 2 change (never written as such): the join judge's own reasons for the names it joined onto
#: this page, ``[{"why", "by", "ref"}]``. The page writer turns each into a ``merge`` row in the same write
#: (:func:`join_rows`), as the fact fold's ``_fold_why`` becomes a ``fold`` row.
JOIN_KEY = "_join_why"
#: ``rule`` on a row Stage 2's join judge wrote.
JOIN_RULE = "stage2_same"


def add_join(change: dict, why: Any, *, by: str | None, ref: str) -> None:
    """Stage 2 joined ``ref`` onto the page ``change`` writes, on its judge's ``same``: keep the judge's own reason and
    its model id for the writer. Nothing when the judge gave no reason or named no model (a rule's join keeps none)."""
    text = clean(why)
    if not text or not by or not isinstance(change, dict):
        return
    entry = {"why": text, "by": str(by), "ref": clean(ref)}
    rows = change.setdefault(JOIN_KEY, [])
    if entry not in rows:
        rows.append(entry)


def join_rows(change: dict, at: str) -> list[dict]:
    """The page's ``merge`` rows for the names Stage 2's judge joined onto it in this write (:func:`add_join`)."""
    out = []
    for entry in (change.get(JOIN_KEY) or []) if isinstance(change, dict) else ():
        if isinstance(entry, dict):
            row = make(entry.get("why"), by=entry.get("by"), at=at, rule=JOIN_RULE, what="merge", ref=entry.get("ref"))
            if row:
                out.append(row)
    return out


def archive_rule(*, last_said: Any, confidence: float, threshold: float, at: str) -> dict | None:
    """The decay rule's why for a page it archives: engine-free, its own sentence with its own numbers."""
    said = str(last_said or "")[:10]
    since = f"not mentioned since {said}" if said else "not mentioned in a long time"
    return make(f"{since}; its confidence fell to {confidence:.2f}, under the archive line {threshold:.2f}",
                by=RULE, at=at, rule="decay", what="archive")


#: The most decisions a page's sources reply lists (newest first).
MAX_LISTED = 20


def for_page(frontmatter: dict, claims) -> list[dict]:
    """What Sleep decided on this page and why, newest first, at most :data:`MAX_LISTED`: its ``decided`` rows and
    every closed claim's ``closed_why`` (``what: close``, with the claim's id and words). Pure read."""
    out = [dict(row) for row in page_rows(frontmatter)]
    for claim in claims or ():
        why = read(getattr(claim, "closed_why", None))
        if why and (claim.valid_to or claim.superseded_by):
            out.append({**why, "what": "close", "claim": claim.id, "text": claim.text})
    out.sort(key=lambda r: r.get("at", ""), reverse=True)
    return out[:MAX_LISTED]


def by_kind(by: str) -> str:
    """``rule`` for an engine-free rule, ``model`` otherwise (an id the reader may show as "Cicada's model")."""
    return "rule" if not by or by == RULE else "model"


_WHAT_WORDS = {"close": "Closed", "archive": "Archived", "merge": "Joined", "fold": "Folded"}


def line(row: dict) -> str:
    """One row in words, for an agent's reply: what changed, why, who decided and when."""
    what = _WHAT_WORDS.get(row.get("what", ""), "Decided")
    subject = row.get("text") or row.get("ref") or ""
    head = f"{what} “{subject}”" if subject else what
    by = "a rule" if by_kind(row.get("by", "")) == "rule" else f"`{row.get('by')}`"
    return f"- {head}, {row.get('at', '')}: {row.get('why', '')} (decided by {by})"
