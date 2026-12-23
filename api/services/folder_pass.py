"""The folder pass and the catch-up of a browser list read (G245, ruling 78b): which folders to open after a list's All page,
and how far a read scrolls.

X keeps bookmark folders, Instagram collections and YouTube playlists, each on a page of its own, and the All page does not
say which folder a post is in. So one read of such a list is a *pass*: the All page, then up to :data:`FOLDERS_PER_PASS`
folders, the ones read longest ago first so a long list of folders is covered over several reads, never always the same
twelve. This module is the ordering and the privacy of its state alone; each list's own state file (``saved_lists``,
``youtube_lists``) keeps the stamps.

**Catching up.** The first read of a list goes deeper (:data:`FIRST_READ_SCREENS`) than a later one
(:data:`LATER_READ_SCREENS`), which stops at what the list already holds: :func:`known_ground` is how a record's reply knows it
has reached posts already in memory. Older items than the first read reaches still come only with the site's own export.

**The site is the truth about its folders** (owner 2026-12-21: his folders were made, renamed and emptied in bulk by an
agent he asked). A folder the site no longer lists is gone, and a folder's page read to its end says what is in it:
:func:`leaving` decides which saves left it, and tells that from a page that stopped loading.

A folder's name is the person's own title, so machine state never keeps one: only a short hash of it and the time the
folder's page was last read. The names the agent sends with the All page are echoed back in the reply and kept nowhere.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

#: The folders one read opens after the All page, least recently read first.
FOLDERS_PER_PASS = 12
#: The folders one list of them may name. A list longer than this is read as the first this many, and nothing is taken
#: from what it leaves out.
FOLDERS_LISTED_MAX = 1000
#: Stamps kept per list (a hash and a time each): the newest.
STAMPS_KEPT = 300
#: How far a read scrolls, in the words the agent gets: the first read of a list, a later one, and one folder's page.
FIRST_READ_SCREENS = 20
LATER_READ_SCREENS = 4
FOLDER_SCREENS = 5
#: A run of already-kept items in a row (the list is read newest first) is "known ground".
KNOWN_RUN = 3


def folder_hash(name) -> str:
    """A folder's name as machine state keeps it: a short hash, case and spacing folded, never the title itself."""
    return hashlib.sha256(" ".join(str(name or "").split()).casefold().encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class Named:
    """The folders an agent says a site lists: their ``names``; ``counts`` and ``ids`` by name, where the site gave them."""
    names: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    ids: dict[str, str] = field(default_factory=dict)


def named(raw) -> Named:
    """Each entry is a name, or ``{name, count, id}``: ``count`` where the site shows how many the folder holds, ``id``
    the site's own number for it (or its link), which stays when its name changes. Cleaned, without repeats, at most
    :data:`FOLDERS_LISTED_MAX`."""
    from api.services import save_folders

    out = Named()
    seen: set[str] = set()
    for item in [raw] if isinstance(raw, (str, dict)) else list(raw) if isinstance(raw, (list, tuple)) else []:
        name = save_folders.clean_name(item.get("name") if isinstance(item, dict) else item)
        if not name or folder_hash(name) in seen or len(out.names) >= FOLDERS_LISTED_MAX:
            continue
        seen.add(folder_hash(name))
        out.names.append(name)
        if not isinstance(item, dict):
            continue
        count, own = item.get("count"), str(item.get("id") or "").strip()
        if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
            out.counts[name] = count
        if own:
            out.ids[name] = own
    return out


def note_listed(entry: dict, listed: Named) -> tuple[bool, dict[str, str]]:
    """Keep in a list's own ``entry`` the folders its site listed: hashes and numbers alone. ``(changed, renamed)``: whether
    they are other folders than the last time, and ``{hash of the old name: new name}`` for each whose id is known under
    another name. A folder is its id; what is known of its old name follows it."""
    hashes = {folder_hash(n) for n in listed.names}
    before, ids = entry.get("folder_set"), dict(entry.get("folder_ids") or {})
    renamed: dict[str, str] = {}
    for name, own in listed.ids.items():
        i, h = folder_hash(own), folder_hash(name)
        if ids.get(i) and ids[i] != h:
            renamed[ids[i]] = name
        ids[i] = h
    entry["folder_ids"] = {i: h for i, h in ids.items() if h in hashes}
    entry["folder_count"] = len(listed.names)
    entry["folder_set"] = sorted(hashes)
    entry["folder_counts"] = {folder_hash(n): c for n, c in listed.counts.items()}
    if renamed:
        to = {old: folder_hash(new) for old, new in renamed.items()}
        entry["folder_whole"] = [to.get(h, h) for h in entry.get("folder_whole") or []]
        for held in ("folder_reads", "folder_doubt"):
            if isinstance(entry.get(held), dict):
                entry[held] = {to.get(h, h): v for h, v in entry[held].items()}
    return before is not None and before != entry["folder_set"], renamed


def note_settled(entry: dict, name: str, *, held: list[str], shown: int, pass_id: str | None) -> None:
    """Keep in a list's own ``entry`` what a folder's read to its end left open (``held``), or drop an older doubt."""
    h = folder_hash(name)
    doubts = {k: v for k, v in (entry.get("folder_doubt") or {}).items() if k != h}
    if held:
        doubts[h] = {"ids": held, "shown": int(shown), "pass": pass_id}
        entry["folder_whole"] = [x for x in entry.get("folder_whole") or [] if x != h]
    if doubts:
        entry["folder_doubt"] = doubts
    else:
        entry.pop("folder_doubt", None)


@dataclass(frozen=True)
class Leaving:
    """What one read of a folder's own page says about the saves Cicada holds in it: ``out`` are no longer in it;
    ``held`` were not shown either, but this read alone does not settle them."""
    out: list[str] = field(default_factory=list)
    held: list[str] = field(default_factory=list)


def leaving(filed: list[str], shown, *, at_end: bool, from_top: bool, count: int | None = None,
            pending: dict | None = None, pass_id: str | None = None) -> Leaving:
    """Which of ``filed`` (the saves Cicada holds in a folder) left it, by a read that showed ``shown``. Only a read
    that began at the folder's top and says it reached its end says anything about a save it did not show. A page can
    stop loading and look finished, so:

    * the site's own ``count`` decides when there is one: as many shown as it says is the whole folder, fewer is not;
    * with none, or fewer shown, one read never settles it, however few are missing: they are held (``pending``:
      ``{ids, shown, pass}``) until the next read to the end (another ``pass_id``), gone at least as far, does not show
      them either."""
    seen = {str(i) for i in shown}
    missing = [i for i in filed if i not in seen]
    if not missing or not at_end or not from_top:
        return Leaving()
    if count is not None and len(seen) >= count:
        return Leaving(out=missing)
    if pending and pass_id and pending.get("pass") != pass_id and len(seen) >= int(pending.get("shown") or 0):
        again = {str(i) for i in pending.get("ids") or ()}
        return Leaving(out=[i for i in missing if i in again], held=[i for i in missing if i not in again])
    return Leaving(held=missing)


def missing_twice(entry: dict, names, pass_id: str | None) -> list[str]:
    """Of ``names``, the folders Cicada holds saves in that a list of the site's folders just left out: those the read
    before left out too. One list can come back short, so a folder is gone only when two reads in a row say so. Keeps in the
    list's own ``entry`` what this read left out (hashes), for the next."""
    was = entry.get("folders_missing") if isinstance(entry.get("folders_missing"), dict) else {}
    before = {str(h) for h in was.get("h") or ()}
    now = {folder_hash(n) for n in names}
    if was.get("pass") == pass_id and pass_id is not None:   # the same read said it again: no second opinion
        entry["folders_missing"] = {"h": sorted(before & now), "pass": pass_id}
        return []
    if now:
        entry["folders_missing"] = {"h": sorted(now), "pass": pass_id}
    else:
        entry.pop("folders_missing", None)
    return [n for n in names if folder_hash(n) in before]


def order(names: list[str], stamps, whole=None, limit: int | None = FOLDERS_PER_PASS) -> list[str]:
    """At most ``limit`` of ``names`` to open next: the folders never read first, in the order the site
    listed them, then the least recently read. ``stamps`` is ``{hash: iso time}`` (anything else reads as empty).
    ``whole`` (the hashes of folders read to their end once), for a list that keeps it: the others come before them."""
    stamps = stamps if isinstance(stamps, dict) else {}
    done = set(whole or ())
    ranked = sorted(range(len(names)), key=lambda i: (folder_hash(names[i]) in done,
                                                      str(stamps.get(folder_hash(names[i])) or ""), i))
    return [names[i] for i in ranked[:limit]]


def stamped(stamps, name: str, moment: str) -> dict:
    """``stamps`` with ``name`` read at ``moment``, trimmed to the newest :data:`STAMPS_KEPT`."""
    out = dict(stamps) if isinstance(stamps, dict) else {}
    out[folder_hash(name)] = moment
    if len(out) > STAMPS_KEPT:
        out = dict(sorted(out.items(), key=lambda kv: str(kv[1]))[-STAMPS_KEPT:])
    return out


def known_ground(known: list[bool], run: int = KNOWN_RUN) -> bool:
    """Did a call reach items already kept: ``run`` of them in a row, or every row of a call shorter than that?"""
    if not known:
        return False
    if len(known) < run:
        return all(known)
    streak = 0
    for was in known:
        streak = streak + 1 if was else 0
        if streak >= run:
            return True
    return False
