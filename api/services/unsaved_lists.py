"""Which saves a re-read of a saved list no longer shows (ruling 87, owner 2026-11-30: "unsaves must be captured").

The notch sees an unsave only on the page it happens on, on this Mac. A post taken off a list anywhere else (a phone,
another browser, a page whose control is not noticed) is found here, the next time the person's agent reads that list
(``cicada_record_saved_list``): a save Cicada holds as on the list that the read should have shown, and did not, is
marked as off it (``site_saves.mark_left``: withdrawn unread, flagged when read; nothing is removed). Two rules, both
only for a pass that began at the top of the list's own page, never for a folder's page or a bounded timeline:

* **The whole list was read** (the pass reached its end): every save of this list the pass did not show is off it.
* **The top of the list was read** and the site orders the list newest saved first (:data:`ORDERED`): a save whose own
  click Cicada saw (it carries the instant, ``added_at``) is off the list when the pass showed at least
  :data:`OLDER_ROWS` posts of this list that Cicada already held before that instant. Those sit below it on the
  page, so the pass went past where it would be. A save known only from an earlier read has no instant of its own
  and waits for a whole read.

A read is the agent's account of a page, and a page can load badly: when more saves look gone than :data:`MAX_GONE`
and :data:`MAX_SHARE` allow (:data:`MAX_MANY` at most, :func:`cap`), none is marked. G262 (7 Dec: a browser tab in the
background stopped loading, so a list of hundreds "ended" after a few rows): a whole read that finds that many is a
**held end**, not a list read to its end. Its saves are kept as a pending check (``saved_lists.hold_end``) and
:func:`look` settles them at a later whole read: the ones it shows were never off the list; the ones it still does
not show are marked when that read was asked for the whole list and went at least as far as the held one. A save
marked wrongly loses its mark, and goes back where it waited, the next time a read shows it. Pure file reads here; the
caller marks, under its own write admission, and commits.

**Another account's list** (22 Dec: the browser was signed in to another account of the person's, whose whole list was two
posts). Two such reads agree with each other, so :func:`same_list` asks first whether the pass showed the list Cicada holds.
The first one leaves its own posts in memory, so the question is put to the saves held before the doubt began
(``saved_lists.strange_since``), never to what the doubtful reads brought. A read that names its account needs no such
question once the account is known (G291): its list has a state of its own (``saved_lists.turn_to``) and is weighed against
its own saves alone (``whose``).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from api.services import bank_index, history_index, media_ingestor, site_later

#: Is a save (by its frontmatter) one of the account's whose list is read (``save_accounts.belongs``)?
Whose = Callable[[dict], bool]
#: Lists their site shows newest saved first, so a row's place says when it was saved.
ORDERED = frozenset({"x", "instagram", "linkedin", "reddit", "tiktok", "pinterest"})
#: How many shown posts held before a save's own instant it takes to say the pass went past it (one could have been
#: saved again since, which moves it to the top).
OLDER_ROWS = 2
#: Two clocks and a click's own delay: a row counts as older, and a save as made before the pass, only by this much.
MARGIN = timedelta(seconds=60)
#: How many saves one pass may mark as gone: this many on any list, up to this share of a longer list's saves, and
#: never more than :data:`MAX_MANY`. More than that is taken as a bad read.
MAX_GONE = 5
MAX_SHARE = 0.05
MAX_MANY = 25


def cap(held: int) -> int:
    """How many saves one read may take as off a list holding ``held`` of them: a person takes a handful off between
    two reads; a page that stopped loading loses most of the list. Past this, the read is the doubt, not the saves."""
    return min(MAX_MANY, max(MAX_GONE, int(MAX_SHARE * held)))


#: Saves held from before that a read of a list's top must show to be that list: the run that counts as known ground.
KNOWN_ROWS = 3


def same_list(memory_path: Path, *, origin: str, seen: dict, whole: bool, folder: str | None = None,
              since: str | None = None, other_name: bool = False, whose: Whose | None = None) -> bool:
    """Is what this pass showed the list Cicada holds, or another account's? Of the saves held before the pass (before
    ``since``, when an earlier pass was in doubt), a read of the top shows a few (:data:`KNOWN_ROWS`, or all it showed);
    a whole read shows at least half of its rows, or of the held ones when those are fewer. A list of at most
    :data:`MAX_GONE` saves is too short to tell by its rows. ``other_name``: the page named another account than the last
    time; its rows must then say as much as a whole read's, and a short list must show one of its own."""
    before = _moment(since) or _moment(seen.get("started"))
    if not origin or before is None:
        return True
    held = {eid for eid, fm in _held(memory_path, origin, folder, whose)
            if not history_index.unsaved_at(fm) and (at := _received(fm)) is not None and at <= before - MARGIN}
    shown = {str(i) for i in seen.get("shown") or ()}
    if len(held) <= MAX_GONE:
        return not (other_name and held) or bool(shown & held)
    enough = min(len(shown), len(held)) / 2 if whole or other_name else min(KNOWN_ROWS, len(shown))
    return bool(shown) and len(shown & held) >= enough


@dataclass(frozen=True)
class Look:
    """What one pass says about its list's saves: ``ids`` are off it now; ``held`` looked gone but were too many for
    one read (:func:`cap`), the pending check of a held end; ``tail`` sit below everything the read showed, where a read
    that stopped just short of the end would leave them; ``settled`` says a pending check was answered."""
    ids: list[str] = field(default_factory=list)
    held: list[str] = field(default_factory=list)
    tail: list[str] = field(default_factory=list)
    settled: bool = False


def _moment(value) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return at if at.tzinfo is not None else at.replace(tzinfo=timezone.utc)


def _received(fm: dict) -> datetime | None:
    return _moment(fm.get("received_at")) or _moment(fm.get("timestamp"))


def made_by(fm: dict, started) -> bool:
    """Whether the read that ``started`` then may have made this save itself. Its start is noted after its first rows are
    written, so a save from just before it counts (:data:`MARGIN`)."""
    received, began = _received(fm), _moment(started)
    return received is not None and began is not None and received > began - MARGIN


def gone(memory_path: Path, *, key: str, origin: str, seen: dict, whole: bool,
         folder: str | None = None) -> tuple[list[str], int]:
    """``(ids, held_back)``: the episode ids of this list's saves the pass shows are off it, and how many more looked
    gone but were held back as too many for one read. ``seen`` is the pass's record (``saved_lists.pass_seen``).
    ``folder``: the list's own label, when its origin is shared with another list of the site (a save filed elsewhere
    is not this list's to say anything about). :func:`look` with no pending check."""
    out = look(memory_path, key=key, origin=origin, seen=seen, whole=whole, folder=folder)
    return out.ids, len(out.held)


def _held(memory_path: Path, origin: str, folder: str | None, whose: Whose | None = None) -> list[tuple[str, dict]]:
    held: list[tuple[str, dict]] = []
    for entry in bank_index.files(Path(memory_path), "episodes"):
        fm = entry.frontmatter or {}
        if str(fm.get("origin") or "") != origin or history_index.save_shaped(fm) is None:
            continue
        if folder is not None and str(fm.get("folder") or "") != folder:
            continue
        if whose is not None and not whose(fm):
            continue   # another account's list holds it (G291): this one says nothing about it
        if fm.get("source_deleted_at") or site_later.key_of(fm.get("url")) is not None:
            continue   # removed in Cicada, or a save its list has not named yet (ruling 77e): neither is on a page
        held.append((str(fm.get("id") or entry.path.stem), fm))
    return held


def _link(fm: dict) -> str | None:
    """The link's identity, the one "already saved" compares (``media_ingestor.url_hash``)."""
    url = str(fm.get("url") or "")
    return media_ingestor.url_hash(url) if url else None


def _links_of(memory_path: Path, ids: set[str]) -> set[str]:
    """The links of these episodes, whatever list each is on."""
    out: set[str] = set()
    for entry in bank_index.files(Path(memory_path), "episodes"):
        fm = entry.frontmatter or {}
        if str(fm.get("id") or entry.path.stem) in ids and (link := _link(fm)):
            out.add(link)
    return out


def ids_on_list(memory_path: Path, *, origin: str, folder: str | None = None, whose: Whose | None = None) -> set[str]:
    """The saves Cicada holds as on this list now, by episode id."""
    return {eid for eid, fm in _held(memory_path, origin, folder, whose) if not history_index.unsaved_at(fm)} if origin else set()


def on_list(memory_path: Path, *, origin: str, folder: str | None = None, whose: Whose | None = None) -> int:
    """How many saves Cicada holds as on this list: what a read of it that comes back empty is weighed against."""
    return len(ids_on_list(memory_path, origin=origin, folder=folder, whose=whose))


def look(memory_path: Path, *, key: str, origin: str, seen: dict, whole: bool, folder: str | None = None,
         pending: dict | None = None, whose: Whose | None = None) -> Look:
    """:func:`gone` in full. ``pending`` (a whole read only) is the list's held end (``saved_lists.pending_gone``):
    ``{ids, at, shown, pass}``. A later pass than the one that held it settles it: its saves this pass still does not show are marked
    when the pass was asked for the whole list (``seen["full"]``) and showed at least as many rows as the held one
    (two reads that went as far agree), and they do not count against :func:`cap`; the rest of the check is dropped."""
    started = _moment(seen.get("started"))
    if not origin or not seen.get("from_top") or seen.get("shown_cut") or started is None:
        return Look()
    shown = {str(i) for i in seen.get("shown") or ()}
    held = _held(memory_path, origin, folder, whose)
    older = sorted(at for eid, fm in held if eid in shown and (at := _received(fm)) is not None)
    out: list[str] = []
    # A save is on the list when the pass showed it or showed its link: one post held twice (two spellings) is two
    # records and one row on the page.
    links = _links_of(memory_path, shown)
    for eid, fm in held:
        if eid in shown or history_index.unsaved_at(fm) or _link(fm) in links:
            continue
        received = _received(fm)
        if received is None or received > started - MARGIN:
            continue   # saved while the pass was running: the page it read may predate it
        if whole:
            out.append(eid)
            continue
        clicked = _moment(fm.get("added_at"))
        if key in ORDERED and clicked is not None and clicked <= started - MARGIN \
                and sum(1 for at in older if at < clicked - MARGIN) >= OLDER_ROWS:
            out.append(eid)
    if whole and out and shown and not any(eid in shown and (_received(fm) or started) <= started - MARGIN for eid, fm in held):
        return Look()   # it shares nothing with what was held: a short list is not emptied by a page that is not it
    settled = False
    confirmed: list[str] = []
    if whole and pending and pending.get("ids"):
        if seen.get("id") and seen.get("id") != pending.get("pass"):   # a later pass than the one that held it
            settled = True
            if seen.get("full") and len(shown) >= int(pending.get("shown") or 0):
                waiting = {str(i) for i in pending.get("ids") or ()}
                confirmed = [eid for eid in out if eid in waiting]
    rest = [eid for eid in out if eid not in confirmed]
    if len(rest) > cap(len(held)):
        return Look(ids=confirmed, held=rest, settled=settled)
    # Gone, or never reached (owner 2026-12-21: a read must tell the two apart)? A page loads its rows many at a time, so a
    # read that stopped short leaves a run of them unseen at the very bottom: those wait for a second read to agree.
    below = _below(memory_path, held, shown).intersection(rest) if whole and len(rest) > MAX_GONE else set()
    if len(below) <= MAX_GONE:
        below = set()
    return Look(ids=confirmed + [i for i in rest if i not in below], tail=[i for i in rest if i in below], settled=settled)


def _below(memory_path: Path, held: list[tuple[str, dict]], shown: set[str]) -> set[str]:
    """The held saves that sit under every one the read showed, in the list's own order as Cicada knows it
    (``save_dates.rank``)."""
    from api.services import save_dates

    rank = save_dates.ranker(memory_path)
    order = sorted(held, key=lambda s: rank(s[1], s[0]), reverse=True)
    last = max((n for n, (i, _) in enumerate(order) if i in shown), default=-1)
    return {i for i, _ in order[last + 1:]}
