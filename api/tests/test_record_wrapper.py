"""A change Cicada makes to its own wrapper around a synced record is never the source's edit (G104, 2026-12-22). Made-up
records only; no engine and no network."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from api.services import calendar_local, episode_revision as er, evidence, notes_sync, record_wrapper, reminders_local
from api.services.claims import Claim

EP = "ep_2026-11-03_001"
SERVICES = Path(er.__file__).parent


def _note(body="Tent\nSleeping bag\nLighter"):
    return notes_sync._episode_body(notes_sync.NoteRecord(note_id="n1", name="Packing list", folder="Trips",
                                                          created="", modified="", body=body))


def _with(text: str, line: str, after: str) -> str:
    """``text`` as an older Cicada wrote it: with ``line`` below the line that starts with ``after``."""
    out = []
    for got in text.splitlines():
        out.append(got)
        if got.startswith(after):
            out.append(line)
    assert line in out
    return "\n".join(out)


def _claim(text: str, start: int, end: int) -> Claim:
    return Claim(id="clm_a", text="Owner keeps a packing list", subject="owner", predicate="keeps", object="packing-list",
                 evidence=[evidence.Evidence(EP, start, end, "user", evidence.body_hash(text))], source_episodes=[EP],
                 valid_from="2026-11-03")


def _read_again(source: str, prior: str, body: str, claim: Claim):
    """The claim after Sleep reads ``body``, having read ``prior``; and the revision."""
    rev = er.build({"id": EP, "content": body, "source": source}, prior)
    pages = {"owner": [claim]}
    plan = er.reanchor(pages, {EP: rev})
    er.settle(pages, plan, {EP: rev}, "2026-12-19", [])
    return claim, rev, [body[e.start:e.end] for e in claim.evidence if e.hash == rev.hash]


def _across(prior: str, last: str) -> Claim:
    """A claim whose quote runs from the title to the end of ``last``, over the header, as a model often quotes a note."""
    return _claim(prior, 0, prior.index(last) + len(last))


def test_a_note_that_only_lost_cicadas_own_line_keeps_what_it_taught():
    """The line Notes sync stopped writing (`notes_sync._episode_body`) withdrew facts from notes nobody touched."""
    body = _note()
    prior = _with(body, "**Modified:** Friday, 24 May 2024 at 6:07:17 PM", "**Folder:**")
    claim, rev, quoted = _read_again("apple-notes", prior, body, _across(prior, "PM"))
    assert claim.valid_to is None and claim.superseded_by is None
    assert quoted == ["# Packing list\n\n**Folder:** Trips"], "exact, and only what is still there"
    assert rev.noop and not rev.windows and not rev.removed, "nothing to read again"


def test_a_quote_over_the_line_becomes_the_two_pieces_that_are_left():
    body = _note()
    prior = _with(body, "**Modified:** Friday", "**Folder:**")
    claim, _rev, quoted = _read_again("apple-notes", prior, body, _across(prior, "Sleeping bag"))
    assert claim.valid_to is None and [q.strip() for q in quoted] == ["# Packing list\n\n**Folder:** Trips", "Tent\nSleeping bag"]


def test_a_claim_that_cited_only_cicadas_line_is_left_as_it_was():
    body = _note()
    prior = _with(body, "**Modified:** Friday", "**Folder:**")
    at = prior.index("**Modified:**")
    claim, _rev, quoted = _read_again("apple-notes", prior, body, _claim(prior, at, at + 20))
    assert claim.valid_to is None and quoted == [], "nobody unsaid it; its span reads stale"


def test_a_quote_minted_on_an_older_version_is_placed_the_same_way():
    body = _note()
    prior = _with(body, "**Modified:** Friday", "**Folder:**")
    older = _with(body, "**Modified:** Monday", "**Folder:**")
    claim = _across(older, "Sleeping bag")
    rev = er.build({"id": EP, "content": body, "source": "apple-notes"}, prior)
    rev.older[evidence.body_hash(older)] = er.older_revision(rev, older)
    assert not er.reanchor({"owner": [claim]}, {EP: rev}).revised_out
    assert [body[e.start:e.end].strip() for e in claim.evidence] == ["# Packing list\n\n**Folder:** Trips", "Tent\nSleeping bag"]


def test_the_persons_own_edit_in_the_same_sync_still_withdraws():
    prior = _with(_note(), "**Modified:** Friday", "**Folder:**")
    body = _note("Tent\nLighter")
    at = prior.index("Sleeping bag")
    claim, rev, _quoted = _read_again("apple-notes", prior, body, _claim(prior, at, at + len("Sleeping bag")))
    assert claim.valid_to == "2026-12-19" and [prior[a:b].strip() for a, b in rev.removed] == ["Sleeping bag"]
    whole, _rev, _q = _read_again("apple-notes", prior, body, _across(prior, "Sleeping bag"))
    assert whole.valid_to == "2026-12-19", "part of what it cited was taken out by the person"


REMINDER = {"title": "Send the report", "due": "2026-12-05", "created": "2026-11-01"}
EVENT = {"title": "Design review", "start": "2026-12-05T10:00", "location": "Room 2"}


def _reminder(**over):
    return reminders_local.body_for({**REMINDER, **over}, {"title": "Work"})[0]


def _event(**over):
    return calendar_local.body_for({**EVENT, **over}, {"title": "Home"})[0]


@pytest.mark.parametrize("source, body, after", [
    ("apple-notes", _note(), "**Folder:**"), ("reminders-local", _reminder(), "**List:**"),
    ("calendar-local", _event(), "**Start:**"), ("notion", "# Row\n\n**Database:** Plans\n**Stage:** Draft\n\nThe text", "**Database:**"),
])
def test_a_line_cicada_drops_from_any_sources_header_withdraws_nothing(source, body, after, monkeypatch):
    monkeypatch.setitem(record_wrapper.RETIRED, source, ("**Checked:**",))
    prior = _with(body, "**Checked:** yesterday", after)
    claim, rev, quoted = _read_again(source, prior, body, _claim(prior, 0, len(prior)))
    assert claim.valid_to is None and rev.noop and quoted


@pytest.mark.parametrize("source, body", [("reminders-local", _reminder()), ("calendar-local", _event()), ("apple-notes", _note())])
def test_a_field_cicada_renames_or_moves_withdraws_nothing(source, body):
    field = re.search(r"^\*\*(List|Location|Folder):\*\* .+$", body, re.M)
    renamed = body.replace(field[0], field[0].replace(f"**{field[1]}:**", "**Place:**"))
    assert _read_again(source, body, renamed, _claim(body, 0, len(body)))[0].valid_to is None
    assert _read_again(source, body, renamed, _claim(body, field.start(), field.end()))[0].valid_to is None


@pytest.mark.parametrize("source, prior, body, said", [
    ("reminders-local", _reminder(), _reminder(due=None), "**Due:** 2026-12-05"),
    ("reminders-local", _reminder(), _reminder(due="2026-12-09"), "**Due:** 2026-12-05"),
    ("calendar-local", _event(), _event(location=None), "**Location:** Room 2"),
    # The same value under another label the record already had is no relabelling.
    ("reminders-local", "# A\n\n**Due:** 5 Dec\n**Created:** 5 Dec", "# A\n\n**Created:** 5 Dec", "**Due:** 5 Dec"),
    ("calendar-local", "# A\n\n**Start:** 10\n**End:** 11", "# A\n\n**Start:** 11\n**End:** 12", "**End:** 11"),
])
def test_a_field_the_source_cleared_or_changed_is_still_its_edit(source, prior, body, said):
    at = prior.index(said)
    assert _read_again(source, prior, body, _claim(prior, at, at + len(said)))[0].valid_to == "2026-12-19"


def test_a_line_the_person_typed_like_cicadas_is_theirs():
    """Only the header is Cicada's: the same words further down a note are the person's."""
    prior = _note("Tent\n**Modified:** the route, twice")
    at = prior.index("**Modified:**")
    assert _read_again("apple-notes", prior, _note("Tent"), _claim(prior, at, len(prior)))[0].valid_to == "2026-12-19"


def test_a_line_put_between_two_quoted_lines_takes_nothing_out():
    prior, body = _note("Tent\nLighter"), _note("Tent\nRope\nLighter")
    claim, _rev, quoted = _read_again("apple-notes", prior, body, _claim(prior, prior.index("Tent"), len(prior)))
    assert claim.valid_to is None and [q.strip() for q in quoted] == ["Tent", "Lighter"]


#: Every wrapper line a synced source's writer writes. **When one leaves this list, what already carries it will lose it on the
#: next sync:** add it to `record_wrapper.RETIRED` for that source in the same change (a new label for the same value needs
#: nothing), or Sleep reads its loss as the person's edit.
WRITTEN = {
    "apple_books": "**Author:**|**Book:**|**Finished on:**|**Not kept:**",
    "books": "## Summary|**ISBN:**|**Status:**",
    "goodreads_export": "**Author:**|**Book:**|**Finished on:**|**My rating:**|**Shelves:**",
    "calendar_local": (
        "## Notes|**Attendees:**|**Calendar:**|**End:**|**Link:**|**Location:**|**Organizer:**|**Start:**"
    ),
    "calendar_registry": "## Description|**Calendar:**|**End:**|**Location:**|**Recurs:**|**Start:**",
    "connectors/github": "**Language:**|**Repository:**|**Topics:**|**Visibility:**",
    "connectors/notion": "**Database:**",
    "media_ingestor": (
        "## Description|## Note|## Notes|## Saved because|## Summary|## User note|**Channel:**|**Folder:**|**"
        "Originally saved:**|**Saved:**|**Site:**|**Source:**|**URL:**"
    ),
    "notes_sync": "**Folder:**|**Modified:**",
    "notion_export": "**Database:**",
    "reminders_local": "## Notes|**Created:**|**Due:**|**Link:**|**List:**|**Priority:**|**Status:**",
    "saved_images": "## Text in the picture|## User note|**Picture:**|**Saved:**|**Source:**",
    "tab_groups": "**Browser:**|**Colour:**|**Open tabs:**",
    "connector_text": "## Description|## Note|## Post text|## Saved because|## User note|## Why it was saved",
    "meeting_transcripts": "## Transcript",
    "watch_history": (
        "## Came back to across weeks|## Channels watched most|## Days|## Watched on more than one day|**Watc"
        "h history:**"
    ),
}


def _written(module: str) -> set[str]:
    text = (SERVICES / f"{module}.py").read_text(encoding="utf-8")
    return set(re.findall(r"""f?"(\*\*[A-Z][A-Za-z ]{1,30}:\*\*|## [A-Z][A-Za-z ]+)""", text))


@pytest.mark.parametrize("module", sorted(WRITTEN))
def test_no_wrapper_line_is_dropped_without_being_retired(module):
    retired = {line for lines in record_wrapper.RETIRED.values() for line in lines}
    assert set(WRITTEN[module].split("|")) - _written(module) - retired == set(), "list it in record_wrapper.RETIRED"
    assert _written(module) - set(WRITTEN[module].split("|")) == set(), "a new wrapper line: add it to WRITTEN"
