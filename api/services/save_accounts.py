"""Which of the person's own accounts a save came from, and that account's picture (G291).

Owner, 2026-12-22, on someone with several accounts on one site: "at least know from what account it came, and showcase it
with the latest pfp of that account".

**What says whose a save is.** Only a page or a file that names the account: the signed-in page the person's own agent read
(``cicada_record_saved_list``'s ``handle``), the site's own export (:func:`from_export`), or a sign-in the person gave
(Reddit's connector). Never a guess: a save nothing named an account for carries no label and is counted in none.
Cicada signs in nowhere, reads no cookie and looks nobody up.

**Where it lives.** On the save's episode, ``save_accounts: {<site>: [<handle>, ...]}``, by the site's first list key
(``x`` for X's likes too), a list because one post can be saved from two accounts. Beside ``save_folders``, outside the body and
its hash: a label never moves a word, never queues a save for Sleep, and is no evidence of anything.

**The picture** is the one the account's own page had already loaded when the agent read the list, sent with the list's
tiles (``cicada saved tiles``). Nothing is fetched and no avatar service is asked. The newest one replaces the last, in
``$CICADA_HOME/pictures/<bank>/accounts/``, outside every bank; an account with none shows its name.

**Two accounts are two lists.** What a read of one says about its end, its folders and its unsaves is about its own saves
(:func:`belongs`, :func:`only`); ``saved_lists.turn_to`` keeps each account's list state apart.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from api.services import bank_index, private_store

KEY = "save_accounts"
#: More accounts than this on one save is no person's list.
MAX_PER_SAVE = 10
FOLDER = "accounts"
META = "meta.json"
#: The chat exports that name their account (`intake`), which a conversation keeps as ``account``, as a mail or a note does.
CHAT_ORIGINS = frozenset({"chatgpt-export", "claude-export"})
#: How a handle is written before it is compared or kept: without the prefix a site puts before it.
_PREFIX = re.compile(r"^(?:https?://[^/]+/)?(?:@|/?(?:u|user|in)/)", re.IGNORECASE)
#: Where an account's own page is, for a handle whose page's link nobody sent.
_PROFILE = {"x": "https://x.com/{}", "instagram": "https://www.instagram.com/{}/", "reddit": "https://www.reddit.com/user/{}/",
            "tiktok": "https://www.tiktok.com/@{}", "pinterest": "https://www.pinterest.com/{}/",
            "linkedin": "https://www.linkedin.com/in/{}/"}


# --- names ---------------------------------------------------------------------------------------------------------------


def clean(handle) -> str | None:
    """The account's name as kept: ``saved_lists.clean_handle``'s one word, without the site's own prefix (``u/``)."""
    from api.services import saved_lists

    word = saved_lists.clean_handle(_PREFIX.sub("", str(handle or "").strip()))
    return word.rstrip("/") or None if word else None


def same(a, b) -> bool:
    """Do two spellings name one account? A site's names are one in any case."""
    return bool(a and b) and str(clean(a) or a).casefold() == str(clean(b) or b).casefold()


def shown(site: str, handle: str) -> str:
    """The name as the site writes it: ``u/name`` on Reddit, a LinkedIn name bare, ``@name`` elsewhere."""
    return f"u/{handle}" if site == "reddit" else handle if site in CHAT_ORIGINS | {"linkedin"} else f"@{handle}"


def site_of(key: str) -> str:
    from api.services import saved_lists

    return saved_lists.base_of(str(key or "").strip().lower())


def site_of_origin(origin: str | None) -> str | None:
    """The site whose saved lists write this origin, or None."""
    from api.services import saved_lists

    return next((saved_lists.base_of(key) for key, p in saved_lists.PLATFORMS.items() if p.origin and p.origin == origin), None)


# --- the label on a save ----------------------------------------------------------------------------------------------------


def explicit(fm: dict | None) -> dict[str, list[str]]:
    raw = (fm or {}).get(KEY)
    if not isinstance(raw, dict):
        return {}
    return {str(site): [str(n) for n in names if isinstance(n, str) and n.strip()]
            for site, names in raw.items() if isinstance(names, list)}


def of(fm: dict | None, site: str) -> list[str]:
    """The accounts on ``site`` this save is known to come from."""
    return explicit(fm).get(site, [])


def belongs(fm: dict | None, site: str, handle: str | None, *, apart: bool = False) -> bool:
    """Is this save one of the list ``handle`` keeps? One labelled with it is; one labelled with other accounts only is not.
    One with no label is the list's that was here first (``apart`` is false), never a second account's: nothing says it is."""
    names = of(fm, site)
    if not names:
        return not apart
    return any(same(n, handle) for n in names)


def only(fm: dict | None, site: str, handle: str | None, *, apart: bool = False) -> bool:
    """:func:`belongs`, and to no other account: what may lose a folder because this account's list no longer has it."""
    return belongs(fm, site, handle, apart=apart) and all(same(n, handle) for n in of(fm, site))


def _put(fm: dict, site: str, names: list[str]) -> bool:
    mapping = explicit(fm)
    if mapping.get(site, []) == names:
        return False
    mapping.pop(site, None)
    if names:
        mapping[site] = names
    if mapping:
        fm[KEY] = mapping
    else:
        fm.pop(KEY, None)
    return True


def put(fm: dict, site: str, handle: str) -> bool:
    """Add the label to a frontmatter in hand. Returns whether it changed."""
    names = of(fm, site)
    if any(same(n, handle) for n in names) or len(names) >= MAX_PER_SAVE:
        return False
    return _put(fm, site, [*names, handle])


def _amend(memory_path: Path, episode_id: str, edit) -> str | None:
    from api.services import episode_staging

    path = private_store.path(Path(memory_path), str(episode_id or ""))
    if not episode_id or "/" in str(episode_id) or not private_store.exists(path):
        return None
    return private_store.rel(episode_id) if episode_staging.amend_frontmatter(path, edit) else None


def label(memory_path: Path, episode_id: str, site: str, handle: str) -> str | None:
    """This save is on ``handle``'s list. Returns the memory-relative file when it changed; the caller commits it."""
    fm = _frontmatter(memory_path, episode_id)
    if fm is not None and any(same(n, handle) for n in of(fm, site)):
        return None
    return _amend(memory_path, episode_id, lambda fm: put(fm, site, handle))


def leave(memory_path: Path, episode_id: str, site: str, handle: str) -> str | None:
    """This save is off ``handle``'s list and stays on another account's: only that label goes."""
    return _amend(memory_path, episode_id,
                  lambda fm: _put(fm, site, [n for n in of(fm, site) if not same(n, handle)]))


def others(memory_path: Path, episode_id: str, site: str, handle: str | None) -> bool:
    """Is this save on another account's list too?"""
    return any(not same(n, handle) for n in of(_frontmatter(memory_path, episode_id), site))


def rename(memory_path: Path, site: str, old: str, new: str) -> list[str]:
    """The account has a new name on its site: its saves and its picture carry it. Returns the files that changed."""
    def edit(fm: dict) -> bool:
        names = [new if same(n, old) else n for n in of(fm, site)]
        return _put(fm, site, [n for i, n in enumerate(names) if not any(same(n, m) for m in names[:i])])

    paths = []
    for f in list(bank_index.files(Path(memory_path), "episodes")):
        if any(same(n, old) for n in of(f.frontmatter, site)):
            if path := _amend(memory_path, str((f.frontmatter or {}).get("id") or f.path.stem), edit):
                paths.append(path)
    _rename_picture(memory_path, site, old, new)
    return paths


def _frontmatter(memory_path: Path, episode_id: str) -> dict | None:
    if not episode_id or "/" in str(episode_id):
        return None
    f = bank_index.file(Path(memory_path), "episodes", f"{episode_id}.md")
    return (f.frontmatter or {}) if f is not None else None


# --- what the person has ----------------------------------------------------------------------------------------------------


def _build(entries) -> tuple[dict[str, dict[str, tuple[str, ...]]], dict[str, Counter], dict[tuple[str, str], str]]:
    labels: dict[str, dict[str, tuple[str, ...]]] = {}
    counts: dict[str, Counter] = {}
    spelled: dict[tuple[str, str], str] = {}
    for f in entries:
        fm = f.frontmatter or {}
        if fm.get("source_deleted_at"):
            continue
        held = explicit(fm)
        if fm.get("account") and (origin := str(fm.get("origin") or "")) in CHAT_ORIGINS:
            held = {**held, origin: [str(fm["account"])]}
        if not held:
            continue
        labels[str(fm.get("id") or f.path.stem)] = {site: tuple(names) for site, names in held.items()}
        for site, names in held.items():
            for name in {n.casefold(): n for n in names}.values():
                counts.setdefault(site, Counter())[name.casefold()] += 1
                spelled.setdefault((site, name.casefold()), name)
    return labels, counts, spelled


def _index(memory_path: Path):
    return bank_index.derived(Path(memory_path), "episodes", "save_accounts.index", _build)


def labels(memory_path: Path) -> dict[str, dict[str, tuple[str, ...]]]:
    """``{episode id: {site: (handle, ...)}}`` for the saves that carry a label; read-only."""
    return _index(memory_path)[0]


def known(memory_path: Path, site: str) -> list[dict]:
    """The person's accounts on ``site``, most saves first: ``{handle, name, profileUrl, count, lastReadAt, picture}``. An
    account is known once a save carries it or a read of one of the site's lists named it."""
    from api.services import saved_lists

    _labels, counts, spelled = _index(memory_path)
    held = counts.get(site) or {}
    rows = {key: {"handle": spelled[(site, key)], "count": n, "profileUrl": None, "lastReadAt": None}
            for key, n in held.items()}
    for entry in saved_lists.account_entries(memory_path, site):
        handle = clean(entry.get("handle"))
        if handle is None:
            continue
        row = rows.setdefault(handle.casefold(), {"handle": handle, "count": 0, "profileUrl": None, "lastReadAt": None})
        row["profileUrl"] = row["profileUrl"] or entry.get("profile_url")
        row["lastReadAt"] = max(filter(None, (row["lastReadAt"], entry.get("read_at"))), default=None)
    pictures = _meta(memory_path)
    out = []
    for row in rows.values():
        template = _PROFILE.get(site)
        stamp = (pictures.get(_pic_key(site, row["handle"])) or {}).get("sha")
        path = f"/sources/accounts/picture?site={site}&handle={quote(row['handle'], safe='')}&v={stamp}"
        out.append({**row, "name": shown(site, row["handle"]), "picture": path if stamp else None,
                    "profileUrl": row["profileUrl"] or (template.format(row["handle"]) if template else None)})
    return sorted(out, key=lambda r: (-r["count"], r["handle"].casefold()))


def told_apart(memory_path: Path, episode_ids: list[str]) -> list[list[str]]:
    """Per episode, the names of the person's own accounts it came from, as shown; ``[]`` where they have one, or nothing
    says which."""
    held, sites = labels(memory_path), {}
    out = []
    for episode_id in episode_ids:
        names = []
        for site, handles in held.get(episode_id, {}).items():
            if site not in sites:
                sites[site] = bool(several(memory_path, site))
            names += [shown(site, h) for h in handles] if sites[site] else []
        out.append(names)
    return out


def several(memory_path: Path, site: str) -> list[dict]:
    """:func:`known` when there are two or more; with one account nothing is told apart, so nothing is shown."""
    rows = known(memory_path, site)
    return rows if len(rows) > 1 else []


def stamp(memory_path: Path) -> str:
    """What an answer that shows accounts rides beside the episodes: the pictures and the lists' own state."""
    from api.services import saved_lists

    try:
        pictures = _meta_path(memory_path).stat().st_mtime_ns
    except OSError:
        pictures = 0
    return f"{pictures}|{saved_lists.mtime()}"


# --- the account's picture ----------------------------------------------------------------------------------------------------


def _root(memory_path: Path) -> Path:
    from api.services import logo_service

    return private_store.home("pictures", logo_service.bank_name(Path(memory_path)), FOLDER)


def _meta_path(memory_path: Path) -> Path:
    return _root(memory_path) / META


def _meta(memory_path: Path) -> dict:
    try:
        data = json.loads(private_store.read_text(_meta_path(memory_path)))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _pic_key(site: str, handle: str) -> str:
    return f"{site}-{hashlib.sha256(str(handle).casefold().encode()).hexdigest()[:16]}"


def _write_meta(memory_path: Path, meta: dict) -> None:
    private_store.write_bytes(_meta_path(memory_path), (json.dumps(meta, indent=1, sort_keys=True) + "\n").encode())


def store_picture(memory_path: Path, platform: str, handle, data: bytes, *, now: datetime | None = None) -> str:
    """Keep the picture ``handle``'s own page showed, over the last one. ``stored``, ``same``, ``not_an_account`` (a site or a
    name Cicada holds no account for: a picture is never the first word of one) or ``not_an_image``."""
    from api.services import media_preview

    site, name = site_of(platform), clean(handle)
    if name is None or not any(same(row["handle"], name) for row in known(memory_path, site)):
        return "not_an_account"
    ext = media_preview.accept_image(data)
    if ext is None:
        return "not_an_image"
    key, sha = _pic_key(site, name), hashlib.sha256(data).hexdigest()[:12]
    meta = _meta(memory_path)
    held = meta.get(key) or {}
    if held.get("sha") == sha and (_root(memory_path) / f"{key}.{held.get('ext')}").is_file():
        return "same"
    _root(memory_path).mkdir(parents=True, exist_ok=True)
    private_store.write_bytes(_root(memory_path) / f"{key}.{ext}", data)
    if held.get("ext") and held["ext"] != ext:
        private_store.unlink(_root(memory_path) / f"{key}.{held['ext']}", missing_ok=True)
    meta[key] = {"ext": ext, "sha": sha, "at": (now or datetime.now(timezone.utc)).replace(microsecond=0).isoformat()}
    _write_meta(memory_path, meta)
    return "stored"


def picture(memory_path: Path, platform: str, handle) -> tuple[Path, str] | None:
    """``(file, extension)`` of the account's picture, or None."""
    name = clean(handle)
    entry = _meta(memory_path).get(_pic_key(site_of(platform), name)) if name else None
    if not isinstance(entry, dict) or not re.fullmatch(r"[a-z]{3,4}", str(entry.get("ext") or "")):
        return None
    path = _root(memory_path) / f"{_pic_key(site_of(platform), name)}.{entry['ext']}"
    return (path, entry["ext"]) if path.is_file() else None


def _rename_picture(memory_path: Path, site: str, old: str, new: str) -> None:
    meta = _meta(memory_path)
    entry = meta.pop(_pic_key(site, old), None)
    if not isinstance(entry, dict):
        return
    source = _root(memory_path) / f"{_pic_key(site, old)}.{entry.get('ext')}"
    if source.is_file() and _pic_key(site, new) not in meta:
        private_store.replace(source, _root(memory_path) / f"{_pic_key(site, new)}.{entry.get('ext')}")
        meta[_pic_key(site, new)] = entry
    _write_meta(memory_path, meta)


# --- what an export says ----------------------------------------------------------------------------------------------------


def is_account_member(path: str) -> bool:
    """Is this file of a site's export the one that names the account? Read for that name alone."""
    return _export_site(path) is not None


def _export_site(path: str) -> str | None:
    low = str(path or "").replace("\\", "/").lower()
    base = low.rsplit("/", 1)[-1]
    return {"account.js": "x", "personal_information.json": "instagram", "statistics.csv": "reddit"}.get(base) or (
        "tiktok" if base.startswith("user_data") and base.endswith(".json") else None)


def from_export(path: str, data: bytes) -> tuple[str, str] | None:
    """``(site, handle)`` as the export's own account file says, or None. Every other field in it is left unread: an email,
    a phone number or a birthday is never kept."""
    site = _export_site(path)
    if site is None:
        return None
    try:
        text = data.decode("utf-8-sig")
        if site == "x":
            rows = json.loads(text[text.index("["):])
            raw = rows[0]["account"]["username"]
        elif site == "instagram":
            fields = json.loads(text)["profile_user"][0]["string_map_data"]
            raw = next(v.get("value") for k, v in fields.items() if k.strip().casefold() == "username")
        elif site == "reddit":
            raw = next(row[1] for row in csv.reader(io.StringIO(text))
                       if len(row) > 1 and row[0].strip().casefold() == "account name")
        else:
            body = json.loads(text)
            profile = body.get("Profile") or body.get("Profile And Settings") or {}
            info = profile.get("Profile Information") or profile.get("Profile Info") or {}
            raw = info["ProfileMap"]["userName"]
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, StopIteration):
        return None
    handle = clean(raw)
    return (site, handle) if handle else None
