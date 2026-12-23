"""A page's prose once per run, not once per batch (cost lever 1, G237).

A Sleep drain reads its queue in batches, and a page the night keeps hearing about used to get the article writer's
call in every batch that touched it (one page in 82 of 82 batches on 5 Dec). Now a batch of a drain gives such a page
the deterministic merge every stub already gets, which keeps everything the update said (its facts, dated lines and
questions in the record, its summary's sentences as Key Facts), and marks the page as owed its prose: the frontmatter
``prose_owed`` stamp. One pass after the drain's last batch (``sleep_cycle``, the ``Finishing`` pass) writes every owed
page once, from the page as it then stands.

The stamp is the queue, kept in the files: a run that pauses, hits a limit or is cut leaves its pages stamped, and the
next run's pass (or any write of the page before it) writes them. It holds no text: the days the deferred updates were
said on (the writer's ``THIS_UPDATE_SAID_ON``) and a short hash of each summary sentence the merge put into Key Facts.
When the writer runs, those Key Facts are given to it as what the updates said, as they would have been in the batch;
the ones its article carries leave Key Facts, the rest stay (`entity_article.retained`). A sentence the merge folded
into another fact no longer matches its hash and simply stays a fact: nothing is ever dropped that the article does
not carry.
"""
from __future__ import annotations

import hashlib

KEY = "prose_owed"
#: The most sentence hashes one stamp keeps; past it the oldest stay plain Key Facts (kept, never lost).
MAX_SAID = 200
MAX_DAYS = 60
#: The day each line was said, kept with ``sleep_finish_once`` (`run_finish`): ``{hash: day}``. Not capped: a line left out
#: would be a fact the page's new text is never told of.
ON = "on"

DEFER = "defer"   # a drain's batch on the person's model: owed pages get the merge and the stamp
OWN = "own"       # write this batch's pages now, leave the owed ones (a batch on the lighter model)
ALL = "all"       # write this batch's pages and every owed page (a plain cycle, the drain's finishing pass)
MODES = (DEFER, OWN, ALL)


def said_hash(text: str) -> str:
    from api.services.entity_body import _normalize_fact

    return hashlib.sha256(_normalize_fact(str(text or "")).encode("utf-8")).hexdigest()[:12]


def stamp_of(frontmatter: dict | None) -> dict | None:
    raw = (frontmatter or {}).get(KEY)
    return raw if isinstance(raw, dict) else None


def owed(frontmatter: dict | None) -> bool:
    return stamp_of(frontmatter) is not None


def said_hashes(frontmatter: dict | None) -> frozenset[str]:
    raw = stamp_of(frontmatter) or {}
    return frozenset(str(h) for h in raw.get("said") or [] if h)


def days(frontmatter: dict | None) -> list[str]:
    raw = stamp_of(frontmatter) or {}
    return [str(d) for d in raw.get("days") or [] if d]


def said_on(frontmatter: dict | None) -> dict[str, str]:
    raw = (stamp_of(frontmatter) or {}).get(ON)
    return {str(k): str(v or "") for k, v in raw.items()} if isinstance(raw, dict) else {}


def mark(frontmatter: dict, *, since: str, update_days, said_texts=(), dated: dict[str, str] | None = None,
         before: str | None = None) -> None:
    """Stamp (or extend) the page as owed its prose: the day first owed, the days its deferred updates were said on,
    and the hashes of the summary sentences its merge kept as Key Facts. ``dated``: every line the update added and the
    day it was said (`ON`); ``before``: the day the page had last come up when it was first marked."""
    raw = dict(stamp_of(frontmatter) or {})
    raw.setdefault("since", since)
    merged_days = sorted({*(str(d) for d in raw.get("days") or [] if d), *(str(d) for d in update_days or [] if d)})
    raw["days"] = merged_days[-MAX_DAYS:]
    said = list(dict.fromkeys([*(str(h) for h in raw.get("said") or [] if h), *(said_hash(t) for t in said_texts if t)]))
    raw["said"] = said[-MAX_SAID:]
    if dated is not None and "days" not in (stamp_of(frontmatter) or {}):
        raw["before"] = before
    if dated:
        raw[ON] = {**(raw.get(ON) if isinstance(raw.get(ON), dict) else {}),
                   **{said_hash(text): str(day or "") for text, day in dated.items() if text}}
    frontmatter[KEY] = raw


def retry(frontmatter: dict) -> bool:
    """A write that came back with nothing usable: keep the page owed for one more try. False once it has had it."""
    raw = stamp_of(frontmatter)
    if raw is None or raw.get("tried"):
        return False
    frontmatter[KEY] = {**raw, "tried": True}
    return True


def clear(frontmatter: dict) -> None:
    frontmatter.pop(KEY, None)


def held_sentences(new_summary: str, key_facts_block: str, names=(), *, before: str = "") -> list[str]:
    """The summary's sentences the deterministic merge added to Key Facts (`entity_body.merge_sections_fallback`, as
    `fact_policy.standalone` splits them), as they now read there. A line Key Facts held ``before`` the merge is the
    record's own and never counted: the writer may not shorten the record."""
    from api.services import entity_body, fact_policy

    if not str(new_summary or "").strip():
        return []
    norm = entity_body._normalize_fact
    had = {norm(line) for line in entity_body._bullet_lines(before or "")}
    on_page = {norm(line): line for line in entity_body._bullet_lines(key_facts_block or "")}
    out = []
    for sentence in fact_policy.standalone(new_summary, [n for n in names if n]):
        key = norm(sentence)
        if key in on_page and key not in had:
            out.append(on_page[key])
    return out
