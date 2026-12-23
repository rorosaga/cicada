"""Phone parity slice 4 (6 Dec 2026, G261, owner D2): the questions Cicada puts to the person in a sentence, and the
one-tap answers under each, worked out on the server so the phone copies no Mac logic.

This is `HomeQuestions.swift` (`askable`, `leads`, `figures`) and `CatchupAnswers` (`chips`, `chainChips`, `merge`,
`ownWords`, `noted`) in Python, row for row, with the Mac's words from `Copy+Catchup.swift` and `Copy+Inbox.swift`.
`api/tests/test_catchup_queue.py` is the table that mirrors `HomeQuestionsTests`. The Mac can adopt `GET
/inbox/catchup/queue` later (a backlog row, not this PR).

Pure over served items (`inbox_service.load_inbox`): nothing is read from disk here, nothing is written, and a
question's evidence (cause, quote, rows) never enters the answer: its plain words, its reason and its answers only.
"""
from __future__ import annotations

from api.models.schemas import InboxItem

#: The kinds Home asks about, the catch-up's set (`HomeQuestions.spokenKinds`). A divergence, a normalization, a
#: removal or a page edit is the person's housekeeping: it waits in the Mac's full list.
SPOKEN_KINDS = frozenset({"conflict", "decay", "clarification", "merge_suggestion", "followup"})
#: Drawn above the questions on the Mac, never as a question (`InboxItem.isTopCard`).
_TOP_KINDS = frozenset({"agent_request", "group_suggestion", "sensitive", "chat_follow", "decision"})

# The Mac's words (`CicadaUI/Theme/Copy+Catchup.swift`, `CicadaApp/Theme/Copy+Inbox.swift`).
SAME = "Yes, the same"
DIFFERENT = "No, different"
NOT_NOW = "Not now"
SKIP = "Skip"
DECAY_YES = "Yes, keep it"
DECAY_NO = "No, archive it"
RATHER_NOT_SAY = "I'd rather not say"
KEEP_ACTIVE = "Keep active"
ARCHIVE = "Archive"
NOTED_SAME = "Noted: one and the same"
NOTED_DIFFERENT = "Noted: kept apart"
NOTED_LATER = "I'll ask another day"

NAME_ASKS = "name"
DECLINE_KEY = "rather_not_say"
#: `QuestionResolution(action: "defer", remindDays: 7)`: the chat's *Not now*.
DEFER_DAYS = 7
MAX_OPTION_TAPS = 6
#: Home shows at most this many pages with a question (`HomeQuestions.rowLimit`).
ROW_LIMIT = 4


def _kind(item: InboxItem) -> str:
    return getattr(item.kind, "value", item.kind)


def _input(item: InboxItem) -> str:
    return getattr(item.required_input, "value", item.required_input)


def is_top_card(item: InboxItem) -> bool:
    return _kind(item) in _TOP_KINDS or (item.asks == "sources" and item.review and bool(item.rows))


def variant(item: InboxItem) -> str:
    """`FocusCardVariant.of`: which body the Mac's card draws. The order matters."""
    if item.informational:
        return "informational"
    if item.asks == NAME_ASKS:
        return "name"
    if item.options:
        return "options"
    if _kind(item) == "merge_suggestion" or _input(item) == "merge":
        return "merge"
    if _kind(item) == "decay":
        return "legacyDecay"
    if item.allow_other or _input(item) == "freetext" or item.question is not None:
        return "freeText"
    return "dismissOnly"


def askable(item: InboxItem) -> bool:
    """`HomeQuestions.askable`: a question Cicada can put in a sentence and answer with a tap or the person's words."""
    if is_top_card(item) or item.informational or item.status != "pending" or _kind(item) not in SPOKEN_KINDS:
        return False
    shape = variant(item)
    if shape in ("options", "name", "freeText", "legacyDecay"):
        return True
    if shape == "merge":
        return bool(item.merge_target_hint)
    return False


def _is_chain(item: InboxItem) -> bool:
    return len(item.chain or []) > 1


def leads(items: list[InboxItem]) -> list[InboxItem]:
    """A same-person chain is ONE question: only its first open member stands for it (`HomeQuestions.leads`)."""
    open_ids = {i.id for i in items}
    out = []
    for item in items:
        if _is_chain(item):
            first = next((c for c in item.chain if c in open_ids), None)
            if first != item.id:
                continue
        out.append(item)
    return out


def ask_text(item: InboxItem) -> str:
    """`InboxItem.askText`: the chain's question, else the plain question, else the stored one."""
    if _is_chain(item) and item.chain_question:
        return item.chain_question
    if item.spoken_question:
        return item.spoken_question
    if item.question:
        return item.question
    return item.title or item.body


def ask_reason(item: InboxItem) -> str | None:
    return (item.chain_reason or item.spoken_reason) if _is_chain(item) else item.spoken_reason


def page_key(item: InboxItem) -> str:
    return f"item:{item.id}" if not item.entity_id else f"page:{item.entity_id}"


def display_name(item: InboxItem) -> str:
    if item.entity_display_name:
        return item.entity_display_name
    return item.entity_name or item.title


# ---------------------------------------------------------------------------------------------------- the answers

def _res(action: str, **fields) -> dict:
    """A resolution as the resolve route's own body (camelCase), with only the fields it sets."""
    out = {"action": action}
    out.update({k: v for k, v in fields.items() if v is not None})
    return out


def merge_resolution(item: InboxItem, *, same: bool) -> dict | None:
    """`CatchupAnswers.merge`: Merge keeps the page Sleep named; Different is the remembered verdict. None when the
    pair has no other side."""
    hint = (item.merge_target_hint or "").strip()
    if not hint:
        return None
    return _res("merge", mergeTarget=hint, mergeSurvivor=hint) if same else _res("reject", mergeTarget=hint)


def noted(item: InboxItem, resolution: dict) -> str:
    """`CatchupAnswers.noted(item, resolution)`: how the chat says what it noted, in a few words."""
    key = resolution.get("optionKey")
    option = next((o for o in item.options if o.key == key), None) if key else None
    if option is not None:
        answer = resolution.get("answer")
        return f"Noted: {answer}" if answer else f"Noted: {option.label}"
    action = resolution["action"]
    if action == "merge":
        return NOTED_SAME
    if action == "reject":
        return NOTED_DIFFERENT
    if action == "defer":
        return NOTED_LATER
    if action == "keep_active":
        return f"Noted: {KEEP_ACTIVE}"
    if action == "archive":
        return f"Noted: {ARCHIVE}"
    answer = resolution.get("answer") or ""
    return f"Noted: {answer}" if answer else "Noted"


def _tap(tap_id: str, label: str, role: str, resolution: dict | None, item: InboxItem, *, item_id: str | None = None,
         note: str | None = None) -> dict:
    out = {"id": tap_id, "label": label, "role": role, "resolution": resolution}
    if item_id:
        out["itemId"] = item_id
    if resolution is not None:
        out["noted"] = note or noted(item, resolution)
    return out


def taps(item: InboxItem, open_items: list[InboxItem]) -> list[dict]:
    """`CatchupAnswers.chips`: the one-tap answers under the question being asked, in the inbox's own resolutions."""
    if _is_chain(item):
        return _chain_taps(item, open_items)
    out: list[dict] = []
    shape = variant(item)
    if shape == "options":
        for o in item.options[:MAX_OPTION_TAPS]:
            out.append(_tap(f"opt:{o.key}", o.label, "answer", _res("resolve", optionKey=o.key), item))
    elif shape == "name":
        label = next((o.label for o in item.options if o.key == DECLINE_KEY), RATHER_NOT_SAY)
        out.append(_tap("decline", label, "answer", _res("resolve", optionKey=DECLINE_KEY), item))
    elif shape == "merge":
        same, different = merge_resolution(item, same=True), merge_resolution(item, same=False)
        if same and different:
            out.append(_tap("same", SAME, "answer", same, item))
            out.append(_tap("different", DIFFERENT, "answer", different, item))
    elif shape == "legacyDecay":
        out.append(_tap("keep", DECAY_YES, "answer", _res("keep_active"), item))
        out.append(_tap("archive", DECAY_NO, "answer", _res("archive"), item))
    if item.allow_defer:
        out.append(_tap("later", NOT_NOW, "notNow", _res("defer", remindDays=DEFER_DAYS), item))
    out.append(_tap("skip", SKIP, "skip", None, item))
    return out


def _chain_taps(item: InboxItem, open_items: list[InboxItem]) -> list[dict]:
    """One "same" and one "different" per open pair of the chain, then Skip (ruling 41: pair by pair)."""
    by_id = {i.id: i for i in open_items}
    out: list[dict] = []
    for pair in item.chain_pairs or []:
        pid, a, b = str(pair.get("id") or ""), str(pair.get("a") or ""), str(pair.get("b") or "")
        member = by_id.get(pid) or (item if pid == item.id else None)
        if member is None:
            continue
        same, different = merge_resolution(member, same=True), merge_resolution(member, same=False)
        if not (same and different):
            continue
        out.append(_tap(f"same:{pid}", f"{a} is {b}", "answer", same, member, item_id=pid, note=f"Noted: {a} is {b}"))
        out.append(_tap(f"different:{pid}", f"{a} isn't {b}", "answer", different, member, item_id=pid,
                        note=f"Noted: {a} isn't {b}"))
    out.append(_tap("skip", SKIP, "skip", None, item))
    return out


def own_words(item: InboxItem) -> dict | None:
    """`CatchupAnswers.ownWords` as a template: how the person's typed words settle this question, or None when it
    takes no words. The phone fills `answer` with what was typed (`NameAnswer`, `FreeTextSubmit`)."""
    shape = variant(item)
    if shape == "name":
        return _res("resolve")
    if shape == "freeText" or (shape == "options" and item.allow_other):
        if item.question is not None or item.options:
            return _res("resolve", optionKey="neither" if any(o.key == "neither" for o in item.options) else None)
        return _res("answer")
    return None


def entry(item: InboxItem, open_items: list[InboxItem], on_page: int) -> dict:
    shape = variant(item)
    out = {
        "itemId": item.id,
        "kind": _kind(item),
        "variant": shape,
        "entityId": item.entity_id or "",
        "entityName": display_name(item),
        "line": ask_text(item),
        "reason": ask_reason(item),
        "onPage": on_page,
        "options": [{"key": o.key, "label": o.label} for o in item.options],
        "taps": taps(item, open_items),
        "words": own_words(item),
        "mergeSame": merge_resolution(item, same=True),
        "mergeDifferent": merge_resolution(item, same=False),
    }
    if _is_chain(item):
        out["chain"] = list(item.chain)
        # A chain's pairs are each answered on their own: their own merge answers ride with the member.
        out["pairs"] = [{"itemId": str(p.get("id") or ""), "a": str(p.get("a") or ""), "b": str(p.get("b") or ""),
                         "mergeSame": merge_resolution(m, same=True), "mergeDifferent": merge_resolution(m, same=False)}
                        for p in item.chain_pairs or [] for m in [next((i for i in open_items if i.id == p.get("id")),
                                                                       item)]]
    return out


def stopped_until_said(items: list[InboxItem]) -> str | None:
    """The one thing Home may say (ruling 120, the Mac's `HomeCannotWait`): "sensitive" while private text is held back,
    else "agent_request" while an app asks for more, else None."""
    kinds = {_kind(i) for i in items if i.status == "pending"}
    return next((k for k in ("sensitive", "agent_request") if k in kinds), None)


def build(items: list[InboxItem]) -> dict:
    """The served inbox in, the phone's questions out: `{total, pages, items, stopped}` in the server's order (the most
    used pages first, `question_order`), nothing re-ranked here. `stopped`: what waits until the person says
    (`stopped_until_said`), a word and never how many."""
    open_items = [i for i in items if i.status == "pending" and not is_top_card(i)]
    asked = leads([i for i in items if askable(i)])
    per_page: dict[str, int] = {}
    for i in asked:
        per_page[page_key(i)] = per_page.get(page_key(i), 0) + 1
    return {
        "total": len(asked),
        "pages": len(per_page),
        "items": [entry(i, open_items, per_page[page_key(i)]) for i in asked],
        "stopped": stopped_until_said(items),
    }
