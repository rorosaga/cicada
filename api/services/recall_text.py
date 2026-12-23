"""The words Cicada's recall hook puts in front of a model (G149).

Three places must agree on them, so they live in one small module with no
service imports: the composer (``hook_recall``), the contract item that tells
an agent what they are (``handshake._CONTRACT`` item 8), and the capture filter
that keeps them out of an episode (``transcript_extract``). A note Cicada
recalled, captured back as "the person said", would hand Sleep its own memory
as new evidence (R-H12).

Written as statements, never commands. Claude Code's hook reference (read
2026-09-24, "Add context for Claude") warns that text framed as out-of-band
system instructions can trip the model's prompt-injection defences, so each
header says where the note came from and what it is.
"""
from __future__ import annotations

#: Every note opens with this; ``is_injection`` and the contract key on it.
INJECTION_PREFIX = "From Cicada (the person's memory; added"
RECALL_HEADER = INJECTION_PREFIX + " by Cicada's hook, not typed by them): what it holds about names in this message:"
PRIMER_HEADER = (INJECTION_PREFIX + " at session start by Cicada's hook): the primer its MCP server also sends "
                 "when it connects.")
#: Notes carry exact days (`2026-05-17`); an agent repeating one says it as a person would (owner 2026-12-22).
SAY_DATES = "Said to the person, a date reads as people say it (\"May 17th\")."
RECALL_FOOTER = f"More on any page: `cicada_recall_detail(entity_id)`. {SAY_DATES}"
#: The topic note (2026-10-29): the message named no page, so these lines were found by its words. It always ends
#: with the pointer to the search tool — a note found by words is a sample, never the whole of what Cicada holds.
TOPIC_HEADER = (INJECTION_PREFIX + " by Cicada's hook, not typed by them): no page is named in this message; "
                "these beliefs share its words:")
TOPIC_FOOTER = ("More on this topic: `cicada_recall(query)`; a page whole: `cicada_recall_detail(entity_id)`. "
                f"{SAY_DATES}")


#: Ruling 62, 80: saved links the message's words find. A line is the page's words, never the person's; one marked "not
#: read yet" has not been read by Sleep. The footer, with the night's number, is ``saved_words.note_footer`` (this module
#: imports no service).
SAVED_HEADER = (INJECTION_PREFIX + " by Cicada's hook, not typed by them): links the person saved that share this "
                "message's words; a link marked not read yet has not been read by Sleep:")


#: G207 (2026-11-06): lines from conversations Sleep has not read. Words as said, nothing confirmed yet.
UNREAD_HEADER = (INJECTION_PREFIX + " by Cicada's hook, not typed by them): what the person said in conversations Sleep "
                 "has not read yet, sharing this message's words, unconfirmed:")
UNREAD_FOOTER = "Read one whole: `cicada_sources(entity_id=\"<episode id>\")`; more: `cicada_recall(query)`."


def is_injection(text: str | None) -> bool:
    """True when ``text`` is one of Cicada's own notes (either header)."""
    return (text or "").lstrip().startswith(INJECTION_PREFIX)


def question_line(name: str, item_id: str, entity_id: str, question: str) -> str:
    """The one inbox pointer a note may carry (R-H5): the question's words when
    the item stores them, never its options or its cause. Those stay behind
    ``cicada_check_nudges``, which also knows whether the agent skipped it.

    Owner, 2026-10-14: a question comes up naturally or not at all. The line says
    so as a statement (the module note): the message may already answer it, in
    which case it is recorded with the person's words and not asked; otherwise it
    may come up in the agent's own words if it fits. Never a banner to append."""
    what = f": {question}" if question else " (a follow-up)"
    return (f"Cicada has an open question on what this message is about: {name} (`{item_id}`){what} "
            "If the message already answers it, it is recorded with "
            "`cicada_resolve_inbox(id, option_key or answer, quote)` and not asked; otherwise it can come up in "
            "the agent's own words once the request is done, only if it fits. "
            f"`cicada_check_nudges(mode=\"list\", entity_ids=[\"{entity_id}\"])` shows the choices.")


#: G166: the header of a note that only says links are waiting for an agent to
#: read. Same prefix as every other note, so capture counts it when it arrives
#: inside the person's own text (``note_like_turns``, G110 T2b).
RULE_HEADER = (INJECTION_PREFIX + " by Cicada's hook, not typed by them): how they want assistants to work, noted in "
               "another session since this one began:")
READING_HEADER = INJECTION_PREFIX + " by Cicada's hook, not typed by them): a reading request:"


def _list_phrase(lists) -> str:
    """``your X Bookmarks``, ``your X Bookmarks and your Instagram Saved``: a site and a list's name, never an item."""
    names = [f"your {name}" for name in lists]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def reading_line(waiting: int, *, record: bool = False, lists=()) -> str:
    """One sentence, per request and never stored: how many links are waiting in
    Cicada's reading queue for an agent to read — ones the person asked about, and
    pages from sites they allowed. A statement, not a command (see the module's
    note on hook wording). ``record`` names ``cicada_record_read`` for a remote connection
    that holds it; elsewhere the queue's reply names it (R12, ``tool_offer``).

    ``lists`` (G245, track C1): the person's lists that are due to be read, by site and name ("X Bookmarks") — said
    only to a harness known to have read one in a browser, in the person's own terms, ahead of any links."""
    tail = (" and `cicada_record_read(url, outcome, summary)` records what was read" if record else "")
    if not lists:
        noun = "link" if waiting == 1 else "links"
        return (f"{waiting} {noun} {'is' if waiting == 1 else 'are'} waiting in Cicada's reading queue for an agent "
                "to read (ones the person asked about, and pages from sites they allowed). Once their own request is "
                f"done (or if it is about those links), `cicada_reading_queue(limit)` lists what is waiting{tail}.")
    # No verb agrees with a list's name ("X Bookmarks" is plural, "YouTube Watch later" is not), so none is used.
    due = f"Due for a read in the person's own signed-in browser: {_list_phrase(lists)}"
    if waiting <= 0:
        return (f"{due} (they turned that on in Cicada). Once their own request is done, "
                f"`cicada_reading_queue(limit)` lists what to open{tail}.")
    noun = "link" if waiting == 1 else "links"
    return (f"{due}. Also {waiting} {noun} {'is' if waiting == 1 else 'are'} waiting in Cicada's reading queue for an "
            "agent to read (ones the person asked about, and pages from sites they allowed). Once their own request "
            f"is done, `cicada_reading_queue(limit)` lists what is waiting{tail}.")


def refresh_line(due: int) -> str:
    """G61, ruling 26: one sentence at SessionStart, per request and never stored — how many tracked sources are due a
    re-check that only the person's own agent can do (a login-walled page, or one that changed past what Cicada's
    own read can state). A statement, not a command: nothing scheduled works them (ruling 4)."""
    noun = "tracked source is" if due == 1 else "tracked sources are"
    return (f"{due} {noun} due for a check (pages the person's memory follows for facts that change, which need "
            "their own browser session). If they ask, or once their own request is done, `cicada_refresh_claim` "
            "takes one and its reply names what records what it says now.")


#: G110: what the SessionStart note says when even the primer cannot fit — a
#: pointer to the tool that serves it whole. R12: the tool takes no argument.
PRIMER_FALLBACK = "Cicada's primer did not fit here; `cicada_handshake` returns it."


def compose_note(header: str, primer: str, *, block_for=None, reading: str | None = None,
                 max_tokens: int) -> tuple[str, str, bool]:
    """The whole SessionStart ``additionalContext`` (G110 slice 1a, plan C4),
    measured as the FINAL string by the chars/4 proxy (handshake R10).

    Parts, in order: ``header``, ``primer``, the continuity block, the reading
    sentence, joined by blank lines. ``block_for(max_chars)`` returns a light
    history pointer that fits (``(text, rendering)``; ``("", "none")`` when
    none does). Preserve that pointer: defer the reading sentence first,
    then replace an oversized primer with :data:`PRIMER_FALLBACK`. Spare
    room never expands the pointer into unsolicited history.

    Returns ``(text, rendering, reading_kept)``."""
    limit = max_tokens * 4 + 3          # len // 4 <= max_tokens

    def join(*parts):
        return "\n\n".join(p for p in parts if p)

    for fitted_primer, fitted_reading in ((primer, reading), (primer, None), (PRIMER_FALLBACK, None)):
        base = join(header, fitted_primer)
        room = limit - len(join(base, fitted_reading)) - 2
        text, rendering = ("", "none")
        if block_for is not None and room > 0:
            text, rendering = block_for(room)
        note = join(base, text, fitted_reading)
        if len(note) <= limit and (block_for is None or text):
            return note, rendering if text else "none", bool(fitted_reading)
    return join(header, PRIMER_FALLBACK), "none", False
