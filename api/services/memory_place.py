"""What Cicada keeps beside a memory follows it when the memory's folder moves (G278).

A lot of a bank's own state lives in ``$CICADA_HOME``, outside the bank, in files named by a short hash of the folder
the bank is in (``sleep_local.bank_key``, ``continuity_sessions.bank_file_id``, ``tier2._cursor_path``): what was
deleted and must not come back (``tombstones/``, ``recently_deleted/``), what the other devices have been sent
(``sync/``), where each source was read up to (``connectors/``), a paused Sleep, the sessions an agent can continue.
The hash keeps two banks of one name apart. It also meant that moving the folder, or renaming the bank, left all of it
behind with nothing said: a deleted conversation could be captured again.

* :func:`at_start` runs first thing at every start (and once a new bank has its id, and when one is opened). It notes where each bank is (``memory_places.json``: bank id to
  folder) and, when a bank is somewhere else than last time and no longer where it was, calls :func:`carry`.
  **A copy is not a move:** while the old folder still holds that bank, its state stays with it.
* :func:`carry` renames each entry to the new folder's hash. It finds them by that hash in the name, never from a list
  of stores, so a store added later follows too. What something wrote under the new name in between is set aside beside
  it (``.aside``), never deleted: the older file is the one with the history.

Derived files that also name the folder inside (``derived/``) are ignored by their readers and written again; the header
snapshot of the old folder is dropped, since it holds the pages' headers and nothing would ever look at it again. Never
raises: state that did not follow must not stop a start.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from loguru import logger

RECORD = "memory_places.json"
ASIDE = ".aside"


def _real(path: Path | str) -> str:
    return os.path.realpath(os.fspath(path))


def _slugs(real: str) -> list[str]:
    """The names a bank's files start with: the folder's own, and ``continuity_sessions``' safe form of it."""
    from api.services import continuity_sessions

    return list(dict.fromkeys([os.path.basename(real) or "default",
                               continuity_sessions.bank_file_id(Path(real)).rpartition("-")[0]]))


def _renames(old: str, new: str) -> list[tuple[re.Pattern, str]]:
    """``(pattern, replacement)`` for the start, or the tail, of an entry's name that says which folder it is for."""
    out = []
    raw_old, raw_new = old.encode("utf-8", "surrogateescape"), new.encode("utf-8", "surrogateescape")
    for algorithm in ("sha1", "sha256"):
        was, now = hashlib.new(algorithm, raw_old).hexdigest(), hashlib.new(algorithm, raw_new).hexdigest()
        for slug, to in zip(_slugs(old), _slugs(new) * 2):
            out.append((re.compile(rf"^{re.escape(slug)}-{was[:8]}(?=\.|$)"), f"{to}-{now[:8]}"))
        out.append((re.compile(rf"(?<=-){was[:12]}(?=\.|$)"), now[:12]))     # a connector's cursor
        out.append((re.compile(rf"(?<=^path-){was[:24]}(?=\.|$)"), now[:24]))    # source_edits, a bank with no id
    return out


def _new_name(name: str, renames: list[tuple[re.Pattern, str]]) -> str | None:
    for pattern, to in renames:
        if pattern.search(name):
            return pattern.sub(lambda _m, to=to: to, name, count=1)
    return None


def _set_aside(path: Path) -> None:
    n = 1
    while os.path.lexists(target := path.with_name(f"{path.name}{ASIDE}{n}")):
        n += 1
    os.rename(path, target)


def _write(path: Path, data: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")   # 0600 from the first byte
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _carry_keys(old: str, new: str, renames: list[tuple[re.Pattern, str]], home: Path) -> int:
    """The files at the top of the home that hold every bank's entry in one object, keyed by the whole path or by the same
    hashed name: the chosen search model (without it the next start would put the default back and embed the whole memory
    again), when the saves were first joined."""
    count = 0
    for path in sorted(home.glob("*.json")):
        if path.name == RECORD or path.is_symlink():
            continue
        data = _read(path)
        keys = {key: new if key == old else _new_name(key, renames) for key in data}
        if not any(keys.values()):
            continue
        fresh = {key: value for key, value in data.items() if key not in keys.values()}   # the older entry wins
        _write(path, {keys.get(key) or key: value for key, value in fresh.items()})
        count += sum(1 for to in keys.values() if to)
    return count


def carry(old: Path | str, new: Path | str, home: Path | None = None) -> int:
    """Everything ``$CICADA_HOME`` keeps for the bank that was at ``old`` is now kept for ``new``. How many entries
    moved. One that cannot be moved is logged and left; the rest go on."""
    from api.services import header_snapshot
    from api.services.auth import cicada_home

    home = Path(home) if home is not None else cicada_home()
    was, now = os.path.abspath(os.fspath(old)), _real(new)
    if was == now:
        return 0
    renames, moved = _renames(was, now), 0
    for folder in sorted(p for p in home.iterdir() if p.is_dir() and not p.is_symlink()):
        try:
            entries = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in entries:
            to = _new_name(name, renames)
            if to is None or ASIDE in name:
                continue
            try:
                if os.path.lexists(folder / to):
                    _set_aside(folder / to)
                os.rename(folder / name, folder / to)
                moved += 1
            except OSError as exc:
                logger.warning(f"memory place: {folder.name} kept one entry behind ({type(exc).__name__})")
    digest = hashlib.sha256(was.encode("utf-8", "surrogateescape")).hexdigest()[:24]
    (home / "cache" / header_snapshot.DIRNAME / f"{digest}.pickle").unlink(missing_ok=True)
    try:
        moved += _carry_keys(was, now, renames, home)
    except OSError as exc:
        logger.warning(f"memory place: an entry kept by path stayed behind ({type(exc).__name__})")
    return moved


def moved(root: Path, old: Path | str, new: Path | str, home: Path | None = None) -> int:
    """A bank was just renamed from ``old`` (which is gone) to ``new``: :func:`carry`, then note where the banks are."""
    old = Path(old)
    count = carry(os.path.join(_real(old.parent), old.name), new, home)
    at_start(root, home)
    return count


def at_start(root: Path, home: Path | None = None) -> int:
    """Note where each bank is; carry the state of one that moved since the last start. How many entries moved."""
    from api.services import bank_registry
    from api.services.auth import cicada_home

    try:
        home = Path(home) if home is not None else cicada_home()
        record = home / RECORD
        known = _read(record)
        places, count = dict(known), 0
        for name in bank_registry.load_registry(root).get("banks") or {}:
            ident = bank_registry.bank_id(root, name)
            if not ident:
                continue
            here = _real(bank_registry.bank_dir(root, name))
            last = known.get(ident)
            if not os.path.isdir(here):
                continue
            if isinstance(last, str) and last != here and (not os.path.isdir(last) or _real(last) == here):
                carried = carry(last, here, home)
                if carried:
                    logger.info(f"memory place: a memory moved; {carried} of its files in Cicada's home followed it")
                count += carried
            places[ident] = here
        if places != known:
            _write(record, places)
        return count
    except Exception as exc:  # noqa: BLE001 - whatever it is, a start goes on
        logger.warning(f"memory place: not checked ({type(exc).__name__})")
        return 0
