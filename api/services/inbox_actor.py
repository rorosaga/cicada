"""Who is answering an inbox question: the person (the default) or Sleep (ruling 29, owner 2026-10-17).

The inbox has one writer per kind (``inbox_service``'s resolvers). The person's answer and Sleep's settle go through
the same resolvers, so a claim, a closure or a merge is written the same way whoever answered; what differs is who
the record says did it. This ContextVar carries that for the length of one settle — set by ``inbox_tend`` only — and
the few places that name the answerer read it:

* ``git_service.commit_resolution_sync`` commits under Sleep's authors with an ``inbox/<kind>/settled:<label>``
  trigger (never ``resolved:``, so G147's decay-verdict reader and every "the person said" reader skip it), and adds
  the settle's own record (``inbox/settled/<id>.md``) to the same commit;
* ``inbox_service._emit_resolution`` stamps the G113 ledger row ``by: sleep`` with the rule that settled it, so a
  feedback rate never counts Sleep's assumption as the person's verdict;
* the conflict and clarification resolvers say "settled by Sleep" in prose and author a claim as Sleep's, never the
  person's (the person's own words stay the claim's evidence, as spans).

Unset (the default) everything is exactly as before: the person answered.
"""
from __future__ import annotations

import contextvars
from dataclasses import dataclass, field


@dataclass
class Actor:
    #: The rule that settled the item (an enum: ``said_in_conversation``, ``same_spelling``, ...).
    rule: str
    #: ``Cicada-Author`` trailers for the commit: the model that judged, or ``cicada`` for an engine-free rule.
    authors: list[str] = field(default_factory=lambda: ["cicada"])
    engine: str | None = None
    #: Memory-relative paths the settle adds to the resolver's own commit (its ``inbox/settled/`` record).
    extra_paths: list[str] = field(default_factory=list)
    extra_lines: list[str] = field(default_factory=list)
    #: The settle's own record, ``(path, frontmatter, body)``: written at the commit, after the resolver's dirty
    #: snapshot, so it is this commit's own file and never "an edit kept apart".
    record: tuple | None = None
    #: A "same" settle on two existing pages folds the mention's page into the target (`entity_merge.merge_entities`),
    #: as the person's answer does for a `fold_page` question — never a question deleted with both pages left.
    fold_pages: bool = False
    #: Set by the commit hook once the commit returned: the resolver committed, and the record rode with it.
    committed: bool = False
    #: The value the settle keeps is marked unsure (`silence_close`, ``Claim.unsure``).
    unsure: bool = False
    #: G118 slice 4: why Sleep decided, ``decision_why``'s shape — stamped on what the settle closes or changes (a
    #: claim's ``closed_why``, a page's ``decided`` row) so the person can see it beside the change.
    why: dict | None = None
    #: Set by a Sleep pass's batch (`inbox_tend.batch`): the resolver's commit is handed to it, ``defer(lines, paths,
    #: authors)``, and rides in the pass's one commit instead of being made alone.
    defer: object = None


_ACTOR: contextvars.ContextVar[Actor | None] = contextvars.ContextVar("inbox_actor", default=None)


def write_record(actor: Actor) -> None:
    if actor.record is None:
        return
    from api.services import markdown_parser

    path, fm, body = actor.record
    path.parent.mkdir(parents=True, exist_ok=True)
    markdown_parser.write(path, fm, body)


#: Phone parity slice 4: the paired phone that answered, for the length of one resolve (set by `inbox_service.resolve`
#: from the route's stamp, never from a client). Unset: the Mac, an agent or Sleep answered, exactly as before.
_PHONE: contextvars.ContextVar[str | None] = contextvars.ContextVar("inbox_phone", default=None)


def set_phone(device_id: str | None):
    return _PHONE.set(device_id)


def reset_phone(token) -> None:
    _PHONE.reset(token)


def phone() -> str | None:
    """The id of the phone whose answer this is, or None."""
    return _PHONE.get()


def via_trailer() -> str | None:
    """The commit's ``Cicada-Via`` value for a phone's answer (``phone <device id>``), else None."""
    device = _PHONE.get()
    return None if device is None else f"phone {device}"


def current() -> Actor | None:
    return _ACTOR.get()


def set_actor(actor: Actor | None):
    return _ACTOR.set(actor)


def reset(token) -> None:
    _ACTOR.reset(token)


def is_sleep() -> bool:
    return _ACTOR.get() is not None


def claim_author() -> str:
    """``authored_by`` for a claim an answer writes: the person's own act, or Sleep's (its judging model or
    ``cicada``)."""
    actor = _ACTOR.get()
    return "user" if actor is None else (actor.authors[0] if actor.authors else "cicada")


def claim_origin(default: str = "clarification") -> str:
    """``origin`` for a claim an answer writes. The person's inbox answer is a human origin (overwrite-protected,
    ``claim_reconciler.is_human``); Sleep's reading of their words is not — it stands where an extraction of those
    words would, so a later statement of theirs can still supersede it."""
    return default if _ACTOR.get() is None else "inbox-tend"


def why() -> dict | None:
    """The settle's why (G118 slice 4), or None: the person answered, or Sleep had nothing to say."""
    actor = _ACTOR.get()
    return dict(actor.why) if actor is not None and actor.why else None


def stamp_close(claim) -> None:
    """Sleep closed ``claim`` in this settle: keep why, and who decided, on it. Call after every write to its close."""
    reason = why()
    if reason and (claim.valid_to or claim.superseded_by):
        claim.closed_why = reason


def stamp_page(frontmatter: dict, what: str, ref: str | None = None) -> None:
    """Sleep changed this page in this settle (``what``: ``archive``, ``merge``): keep why, and who decided, in its
    ``decided`` rows (``decision_why``)."""
    reason = why()
    if reason:
        from api.services import decision_why

        decision_why.add_to_page(frontmatter, {**reason, "what": what, **({"ref": decision_why.clean(ref)} if ref else {})})


def folds_pages() -> bool:
    actor = _ACTOR.get()
    return bool(actor is not None and actor.fold_pages)


def confirmed_by() -> str:
    """The words a resolver's prose uses for who confirmed it."""
    return "user" if _ACTOR.get() is None else "Sleep"


def ledger_refs() -> dict:
    """Extra refs for the G113 ``resolution`` row: ids and enums only."""
    actor = _ACTOR.get()
    refs: dict = {} if actor is None else {"by": "sleep", "rule": actor.rule}
    if _PHONE.get() is not None:
        refs.update({"via": "phone", "device": _PHONE.get()})   # ids and enums only, like every ledger ref
    return refs


def trigger(trigger: str) -> str:
    """``inbox/<kind>/resolved[:label]`` → ``inbox/<kind>/settled[:label]`` while Sleep answers."""
    if _ACTOR.get() is None:
        return trigger
    return trigger.replace("/resolved", "/settled", 1)
