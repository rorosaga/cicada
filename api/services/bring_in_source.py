"""Bringing a second home in: the source's side (G132 slice "bring-in" 3, ruling 109).

The second home (B) is only read: from the instant the bring-in starts it admits nothing, its uncommitted work is
carried into its own history first, and its head is frozen. It then hands the home (A) three things as data, never a
write into A: a git bundle of its bank at the frozen sha, its tombstone as a key set (hashes and key, no word), and its
number vault (token to digits, which A re-tokens under its own key; no digit ever enters a bank). When A says the
bring-in is done, B follows A as a device, as an old home does after a move; when A says it was called off, B opens its
doors again and is a home as before. B's own bank is never written again and is kept, inactive, for the undo window:
a whole undo on A makes B a home again from it (:func:`restore_home`), at its frozen sha.

The seal is the move's own (``handoff.json``: ``leaving`` closes the doors, then ``sealed`` once the writers admitted
before the close finished), with ``kind: bring_in``, so every bank writer on B raises ``ReplicaReadOnly``
(``replica_guard.blocks`` via ``home_move.writes_sealed``) and the doors answer ``home_merging``. B's hooks and outbox
send again afterwards; after the demotion they reach A.

**A computer that already keeps a copy of the home** (the common case: two computers set up on their own, then paired)
has its own memory too, inactive since the pairing (`banks.yaml`: the copy's ``previous``). That bank is what is brought
in (:func:`source_path`). Nothing writes an inactive bank, so it is frozen with a mark of its own
(``$CICADA_HOME/sync/bring_in_source.json``) and this computer keeps following the home throughout: ``done`` marks the
bank brought in, an undo clears the mark.

Logs carry ids and counts only.
"""
from __future__ import annotations

import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from loguru import logger
from api.services import private_store

KIND = "bring_in"
#: Registry key on B's own bank once it was brought in: ``{into, mergeId, sha, at}``.
BROUGHT_IN_KEY = "broughtIn"


class SourceRefused(Exception):
    def __init__(self, code: str, sentence: str):
        super().__init__(sentence)
        self.code = code


#: An inactive bank of a computer that keeps a copy of the home, frozen for a bring-in (no role changes).
MARK_FILE = "bring_in_source.json"
INACTIVE = "inactive"


def source_path(memory_path: Path) -> Path:
    """The memory this computer brings in: on a home, the one it serves; on a computer that keeps a copy of another
    home, its own earlier bank, inactive since it paired. :class:`SourceRefused` ``no_memory`` when it has none."""
    from api.services import bank_registry, demo_guard, home_move, runtime_layout

    if not runtime_layout.is_replica():
        return Path(memory_path)
    root = Path(home_move._settings().memory_root)   # noqa: SLF001
    registry = bank_registry.load_registry(root)
    banks = {n: r for n, r in (registry.get("banks") or {}).items() if isinstance(r, dict)}
    names = [r.get("previous") for r in banks.values() if r.get("replica")] + sorted(banks)
    for name in dict.fromkeys(n for n in names if n):
        rec = banks.get(name)
        if rec is None or rec.get("replica") or name == registry.get("active"):
            continue
        path = Path(bank_registry.bank_dir(root, name))
        if rec.get(BROUGHT_IN_KEY) or demo_guard.is_demo(path) or not (path / ".git").exists():
            continue
        if any(private_store.paths(private_store.folder(path), "*.md")):
            return path
    raise SourceRefused("no_memory", "That computer has no memory of its own to bring in.")


def offer(memory_path: Path) -> dict:
    """What this computer could bring into the home that asks: how many conversations its own memory holds (0: none
    to bring in). A count, never a title; nothing is sealed."""
    from api.services import demo_guard

    try:
        path = source_path(memory_path)
    except SourceRefused:
        return {"conversations": 0}
    if demo_guard.is_demo(path):
        return {"conversations": 0}
    return {"conversations": sum(1 for _ in private_store.paths(private_store.folder(path), "ep_*.md"))}


def _mark() -> dict | None:
    import json

    from api.services import home_move

    try:
        data = json.loads(private_store.read_text(home_move._sync_root() / MARK_FILE))   # noqa: SLF001
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _clear_mark() -> None:
    from api.services import home_move

    private_store.unlink(home_move._sync_root() / MARK_FILE, missing_ok=True)   # noqa: SLF001


def sealed_for(memory_path: Path) -> dict | None:
    """This computer's seal for a bring-in of ``memory_path``, or None."""
    from api.services import home_move

    mark = _mark()
    if mark is not None and Path(str(mark.get("bank") or "")).resolve() == Path(memory_path).resolve():
        return mark
    state = home_move.handoff()
    if not state or state.get("kind") != KIND:
        return None
    if Path(str(state.get("bank") or "")).resolve() != Path(memory_path).resolve():
        return None
    return state


def seal(memory_path: Path, to: dict, merge_id: str) -> dict:
    """Close B, carry its uncommitted work into its own history, freeze its head. ``to``: the home's device row
    (``{id, name, address}``). Returns ``{sha, bankId}``. Idempotent for one ``merge_id``."""
    from api.services import capture_commit, home_move, replica_guard, sleep_cycle, write_admission

    from api.services import runtime_layout

    memory_path = Path(memory_path)
    if runtime_layout.is_replica():
        return _seal_inactive(memory_path, to, merge_id)
    held = sealed_for(memory_path)
    if held is not None:
        _same_home(held, to, merge_id)
        if held.get("mergeId") == merge_id and held.get("phase") == "sealed" and held.get("frozenSha"):
            return {"sha": held["frozenSha"], "bankId": held.get("bankId")}
    elif home_move.handoff() is not None:
        raise SourceRefused("moving", "This computer's memory is moving; try again once that is done.")
    from api.services import demo_guard

    if demo_guard.is_demo(memory_path):
        raise SourceRefused("demo_bank", "A demo memory is never brought in.")
    term = home_move.term(memory_path)
    bank_id = _bank_id(memory_path)
    home_move._close(memory_path, "leaving", to, term, kind=KIND, mergeId=merge_id, bankId=bank_id)   # noqa: SLF001
    try:
        home_move._park_sleep(memory_path)   # noqa: SLF001
        if not write_admission.wait_for_writers(memory_path, give_up_after=home_move.WRITERS_MAX_S):
            raise SourceRefused("writers_busy", "A change was still being saved here; try again in a moment.")
        home_move._close(memory_path, "sealed", to, term, kind=KIND, mergeId=merge_id, bankId=bank_id)   # noqa: SLF001
        if sleep_cycle.get_sleep_state().status == "running":
            raise SourceRefused("sleep_busy", "Sleep started just as the bring-in began; try again in a moment.")
        with replica_guard.applying():
            try:
                capture_commit.sweep(memory_path, everything=True)
            except Exception as exc:  # noqa: BLE001 - what it could not settle is carried below as it is
                logger.warning(f"bring_in source: capture sweep before the seal failed ({type(exc).__name__})")
            carried = home_move.carry_uncommitted(memory_path)
        sha = home_move._head(memory_path)   # noqa: SLF001
        home_move._close(memory_path, "sealed", to, term, kind=KIND, mergeId=merge_id, bankId=bank_id,   # noqa: SLF001
                         frozenSha=sha, carried=carried)
    except BaseException:
        unseal(memory_path)
        raise
    logger.info(f"bring_in source: sealed for {merge_id} ({carried} paths carried)")
    return {"sha": sha, "bankId": bank_id}


def _same_home(held: dict, to: dict, merge_id: str) -> None:
    """A seal already held is taken over only by the home it was made for: that home asks again after its earlier try
    was cut short (it settles a finished one before it plans anew). Any other home is refused."""
    if held.get("mergeId") != merge_id and (held.get("to") or {}).get("id") != to.get("id"):
        raise SourceRefused("busy", "This memory is already being brought into another one.")


def _seal_inactive(memory_path: Path, to: dict, merge_id: str) -> dict:
    """Freeze this computer's own inactive bank: its uncommitted work carried into its history, its head recorded."""
    from api.services import demo_guard, home_move, replica_guard

    held = _mark()
    if held is not None:
        _same_home(held, to, merge_id)
        if held.get("mergeId") == merge_id and held.get("frozenSha"):
            return {"sha": held["frozenSha"], "bankId": held.get("bankId"), "follows": True}
    if demo_guard.is_demo(memory_path):
        raise SourceRefused("demo_bank", "A demo memory is never brought in.")
    with replica_guard.applying():
        carried = home_move.carry_uncommitted(memory_path)
    sha = home_move._head(memory_path)   # noqa: SLF001
    bank_id = _bank_id(memory_path)
    home_move._write_json(home_move._sync_root(create=True) / MARK_FILE, {   # noqa: SLF001
        "kind": KIND, "mode": INACTIVE, "phase": "sealed", "bank": str(memory_path), "bankId": bank_id, "to": to,
        "mergeId": merge_id, "frozenSha": sha, "startedAt": time.time()})
    logger.info(f"bring_in source: an inactive memory frozen for {merge_id} ({carried} paths carried)")
    return {"sha": sha, "bankId": bank_id, "follows": True}


def unseal(memory_path: Path) -> bool:
    """The bring-in was called off (or never got going): B's doors open again and it is a home as before."""
    from api.services import home_move

    state = sealed_for(memory_path)
    if state is None:
        return False
    if state.get("mode") == INACTIVE:
        _clear_mark()
        logger.info("bring_in source: unfrozen")
        return True
    home_move._clear_handoff()   # noqa: SLF001
    logger.info("bring_in source: unsealed")
    return True


def _frozen(memory_path: Path) -> str:
    from api.services import home_move

    state = sealed_for(memory_path)
    if state is None or state.get("phase") != "sealed" or not state.get("frozenSha"):
        raise SourceRefused("not_sealed", "This memory is not ready to be brought in.")
    if home_move._head(memory_path) != state["frozenSha"]:   # noqa: SLF001
        raise SourceRefused("sha_mismatch", "This memory changed after it was sealed; nothing was sent.")
    return state["frozenSha"]


def bundle(memory_path: Path, out: Path) -> str:
    """B's whole history at the frozen sha, as one git bundle at ``out``. A read: no ref, index or file of B moves."""
    sha = _frozen(memory_path)
    proc = subprocess.run(["git", "bundle", "create", "-q", str(out), sha, "HEAD"], cwd=str(memory_path),
                          capture_output=True, timeout=1800)
    if proc.returncode != 0:
        raise SourceRefused("bundle_failed", "This memory could not be packed; nothing was sent.")
    return sha


def stores(memory_path: Path) -> dict:
    """What lives outside B's bank and must move with it (design 2.2): the tombstone as a key set, the number vault
    (token id to the number as written: sent only over the paired E2E path, straight into A's vault writer), and the
    Recently Deleted entries with the days they have left."""
    from api.services import delete_tombstone, phone_numbers, recently_deleted

    _frozen(memory_path)
    memory_path = Path(memory_path)
    try:
        held = sorted(((phone_numbers._read(memory_path.name) or {}).get("numbers") or {}))   # noqa: SLF001
    except phone_numbers.VaultUnavailable:
        raise SourceRefused("vault_unreadable", "This memory's numbers could not be read; nothing was sent.") from None
    return {"tombstones": delete_tombstone.export_set(memory_path),
            "vault": phone_numbers.reveal(memory_path, held) if held else {},
            "recentlyDeleted": recently_deleted.load(memory_path)}


def finish(memory_path: Path, outcome: str, *, into: dict | None = None, token: str | None = None,
           restart: bool = True) -> dict:
    """A answered. ``aborted``: B unseals and stays a home. ``done``: B's bank is marked brought in (kept, inactive,
    never written again) and this computer follows ``into`` as a device: it copies A's memory on its next start."""
    from api.services import bank_registry, home_move, runtime_layout, sync_publish

    memory_path = Path(memory_path)
    state = sealed_for(memory_path)
    if outcome != "done":
        unseal(memory_path)
        return {"outcome": "aborted"}
    if state is None:
        raise SourceRefused("not_sealed", "This memory is not being brought in.")
    if state.get("mode") != INACTIVE and (not into or not into.get("address")):
        raise SourceRefused("no_home", "The home to follow was not named.")
    root = Path(home_move._settings().memory_root)   # noqa: SLF001
    registry = bank_registry.load_registry(root)
    name = next((n for n, r in (registry.get("banks") or {}).items() if isinstance(r, dict)
                 and Path(bank_registry.bank_dir(root, n)).resolve() == memory_path.resolve()), None)
    if name is not None:
        rec = registry["banks"][name]
        rec[BROUGHT_IN_KEY] = {"into": {k: into.get(k) for k in ("id", "name", "address")},
                               "mergeId": state.get("mergeId"), "sha": state.get("frozenSha"),
                               "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        if state.get("mode") == INACTIVE:
            rec[BROUGHT_IN_KEY]["mode"] = INACTIVE
        bank_registry.save_registry(root, registry)
    if state.get("mode") == INACTIVE:
        _clear_mark()
        logger.info("bring_in source: an inactive memory was brought into the home this computer follows")
        return {"outcome": "done", "bank": name}
    home = runtime_layout.cicada_home()
    if token:
        home_move._write_line(home / runtime_layout.DEVICE_TOKEN_FILE, token)   # noqa: SLF001
    sync_publish.set_enabled(False)
    home_move._write_line(home / runtime_layout.REPLICA_FILE, into["address"])   # noqa: SLF001
    home_move._clear_handoff()   # noqa: SLF001
    logger.info("bring_in source: brought in; this computer now follows the home")
    if restart:
        home_move.restart_in_place()
    return {"outcome": "done", "bank": name}


def restore_home(memory_path: Path, *, restart: bool = True) -> dict:
    """A whole undo on A: B is a home again, from its kept bank at its frozen sha (it was never written since). The
    copy of A this computer kept is left as it is, inactive."""
    from api.services import bank_registry, home_move, runtime_layout, sync_publish

    memory_path = Path(memory_path)
    root = Path(home_move._settings().memory_root)   # noqa: SLF001
    registry = bank_registry.load_registry(root)
    name = next((n for n, r in (registry.get("banks") or {}).items() if isinstance(r, dict) and r.get(BROUGHT_IN_KEY)
                 and Path(bank_registry.bank_dir(root, n)).resolve() == memory_path.resolve()), None)
    if name is None:
        raise SourceRefused("not_brought_in", "This memory was not brought into another one.")
    rec = registry["banks"][name]
    sha = rec[BROUGHT_IN_KEY].get("sha")
    if sha and home_move._head(memory_path) != sha:   # noqa: SLF001
        raise SourceRefused("changed", "The kept memory changed since it was brought in; it was left as it is.")
    if rec.pop(BROUGHT_IN_KEY).get("mode") == INACTIVE:
        bank_registry.save_registry(root, registry)   # it was never this computer's home memory: inactive as before
        logger.info("bring_in source: a kept inactive memory is this computer's own again")
        return {"bank": name, "sha": sha}
    registry["active"] = name
    bank_registry.save_registry(root, registry)
    home = runtime_layout.cicada_home()
    private_store.unlink(home / runtime_layout.REPLICA_FILE, missing_ok=True)
    sync_publish.set_enabled(True)
    logger.info("bring_in source: a home again")
    if restart:
        home_move.restart_in_place()
    return {"bank": name, "sha": sha}


def done_for(merge_id: str, caller: str | None) -> bool:
    """Was ``merge_id`` already finished here, into ``caller``? (A ``done`` whose answer was lost is asked again.)"""
    return _brought(merge_id, caller) is not None


def _brought(merge_id: str, caller: str | None) -> Path | None:
    from api.services import bank_registry, home_move

    root = Path(home_move._settings().memory_root)   # noqa: SLF001
    for n, rec in (bank_registry.load_registry(root).get("banks") or {}).items():
        mark = rec.get(BROUGHT_IN_KEY) if isinstance(rec, dict) else None
        if mark and mark.get("mergeId") == merge_id and (mark.get("into") or {}).get("id") == caller:
            return Path(bank_registry.bank_dir(root, n))
    return None


def restore_for(memory_path: Path, merge_id: str, caller: str | None, *, restart: bool = True) -> dict:
    """``POST /sync/bring-in/source/restore``: the kept bank brought into ``caller`` by ``merge_id`` is a home again.
    Only the home it was brought into may ask; an unknown merge is a 404, never a hint which banks exist."""
    path = _brought(merge_id, caller)
    if path is not None:
        return restore_home(path, restart=restart)
    raise SourceRefused("not_brought_in", "This memory was not brought into another one.")


#: How long the kept bank serves the home's whole undo; after it, the Devices page offers to remove it (never by itself).
KEPT_DAYS = 30


def kept() -> list[dict]:
    """The memories of this computer that were brought into another one and are kept for the undo:
    ``{bank, into, at, removable}``; ``removable`` once the undo window is over."""
    from api.services import bank_registry, home_move

    root = Path(home_move._settings().memory_root)   # noqa: SLF001
    out = []
    for name, rec in (bank_registry.load_registry(root).get("banks") or {}).items():
        mark = rec.get(BROUGHT_IN_KEY) if isinstance(rec, dict) else None
        if not mark:
            continue
        try:
            since = datetime.fromisoformat(str(mark.get("at")))
        except ValueError:
            since = None
        over = since is not None and (datetime.now(timezone.utc) - since).days >= KEPT_DAYS
        out.append({"bank": name, "into": (mark.get("into") or {}).get("name"), "at": mark.get("at"),
                    "removable": over})
    return out


def remove_kept(name: str) -> Path:
    """The person removed a kept memory after its undo window: moved to the trash like any bank (reversible by hand)."""
    from api.services import bank_registry, bank_trash, home_move, replica_guard

    row = next((k for k in kept() if k["bank"] == name), None)
    if row is None:
        raise SourceRefused("not_kept", "That memory is not kept here from a bring-in.")
    if not row["removable"]:
        raise SourceRefused("too_early", f"It is kept for {KEPT_DAYS} days, so the bring-in can be undone.")
    root = Path(home_move._settings().memory_root)   # noqa: SLF001
    try:
        with replica_guard.applying():
            return bank_trash.trash(root, name)
    except (bank_registry.UnknownBank, bank_registry.BankInUse, bank_registry.LegacyBankInPlace, ValueError) as exc:
        raise SourceRefused("in_use", "That memory is in use here and was not moved.") from exc


def _bank_id(memory_path: Path) -> str:
    from api.services import bring_in

    root_ = bring_in._root_commit(Path(memory_path))   # noqa: SLF001
    return f"root-{(root_ or '')[:16]}" if root_ else f"bank-{int(time.time())}"
