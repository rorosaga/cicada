"""The conversation an agent's saved note was written in, shown to Stage 1 beside the note (ruling 50, 2026-12-11).

An agent saves a note (``cicada_save_episode``) in the middle of a conversation Cicada also keeps: 61 of the 63 notes on
the owner's bank have their transcript there too. Both were read as if they were news, so one sentence of the person's
became two claims in two wordings and one status two values. A note still adds what its conversation does not hold (a
document only the agent saw, what was said before a relay began), so it is never skipped: the model reads it with the
part of the conversation it was written from and keeps only the rest.

Engine-free. The words shown go through the same hold-back as any episode's (`sensitive_flags.Guard`)."""
from __future__ import annotations

from pathlib import Path

from loguru import logger

from api.services import authorship, evidence, sensitive_flags, private_store

#: The most of the conversation shown: its newest words up to the note. A note is about what was just said, and a coding
#: session's transcript runs to hundreds of thousands of characters.
SHOWN_CHARS = 12_000


def _stored(memory_path, episode: dict):
    from api.services import episode_delete, markdown_parser, transcript_capture

    sid, harness = str(episode.get("session_id") or "").strip(), str(episode.get("harness") or "").strip()
    if not (memory_path and sid and harness) or not authorship.agent_saved(episode):
        return None
    path = transcript_capture._find_session_episode(private_store.folder(Path(memory_path)), harness, sid)
    if path is None:
        return None
    parsed = markdown_parser.parse(path)
    return None if episode_delete.is_deleted(parsed.frontmatter) else parsed


def said_before(memory_path, episode: dict) -> str | None:
    """What the note's own conversation said up to the note, newest :data:`SHOWN_CHARS`, held back like any text an
    engine reads; ``None`` when the note has no conversation here. A failure is no conversation, never a failed read."""
    try:
        parsed = _stored(memory_path, episode)
        if parsed is None:
            return None
        body, end = parsed.body, len(parsed.body)
        at = _when(episode.get("timestamp"))
        for offset, row in evidence.turn_stamps(parsed.frontmatter).items():
            said = _when(row.get("ts"))
            if at is not None and said is not None and said > at:
                end = min(end, offset)
        start = max(0, end - SHOWN_CHARS)
        if start:
            start = body.find("\n", start) + 1 or start      # from a whole line
        shown = {**parsed.frontmatter, "content": body}
        masked = evidence.mask_gaps(body, evidence.gap_ranges(parsed.frontmatter, body))
        text = sensitive_flags.Guard.of(shown, [(start, end)]).chunk(masked, start, end).strip()
        return text or None
    except Exception as exc:  # noqa: BLE001 - the note is read alone, as before
        logger.warning(f"A note's conversation was not shown: {type(exc).__name__}")
        return None


def _when(value):
    from datetime import datetime, timezone

    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def prompt_note(memory_path, episode: dict) -> str | None:
    """The block Stage 1 reads before the note, or ``None``."""
    said = said_before(memory_path, episode)
    if said is None:
        return None
    quoted = "\n".join(f"| {line}" for line in said.splitlines())
    return ("[The note was saved during the conversation quoted below (lines starting \"| \"), which Cicada keeps and "
            "reads on its own. Extract nothing from the quoted lines, and leave out of your answer every entity, "
            "relationship, value and key fact the conversation already gives, in whatever words: give only what the "
            "note adds, such as a detail of a document only the agent saw. A note that adds nothing gives empty lists.\n"
            f"{quoted}\nEnd of the quoted conversation; the note follows.]\n\n")
