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

Logs carry ids and counts only.
"""
from __future__ import annotations

import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from loguru import logger

KIND = "bring_in"
#: Registry key on B's own bank once it was brought in: ``{into, mergeId, sha, at}``.
BROUGHT_IN_KEY = "broughtIn"


class SourceRefused(Exception):
    def __init__(self, code: str, sentence: str):
        super().__init__(sentence)
        self.code = code


def sealed_for(memory_path: Path) -> dict | None:
    """This computer's seal for a bring-in of ``memory_path``, or None."""
    from api.services import home_move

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

    memory_path = Path(memory_path)
    held = sealed_for(memory_path)
    if held is not None:
        if held.get("mergeId") != merge_id:
            raise SourceRefused("busy", "This memory is already being brought into another one.")
        if held.get("phase") == "sealed" and held.get("frozenSha"):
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


def unseal(memory_path: Path) -> bool:
    """The bring-in was called off (or never got going): B's doors open again and it is a home as before."""
    from api.services import home_move

    if sealed_for(memory_path) is None:
        return False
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
    if not into or not into.get("address"):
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
        bank_registry.save_registry(root, registry)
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
    rec.pop(BROUGHT_IN_KEY)
    registry["active"] = name
    bank_registry.save_registry(root, registry)
    home = runtime_layout.cicada_home()
    (home / runtime_layout.REPLICA_FILE).unlink(missing_ok=True)
    sync_publish.set_enabled(True)
    logger.info("bring_in source: a home again")
    if restart:
        home_move.restart_in_place()
    return {"bank": name, "sha": sha}


def _bank_id(memory_path: Path) -> str:
    from api.services import bring_in

    root_ = bring_in._root_commit(Path(memory_path))   # noqa: SLF001
    return f"root-{(root_ or '')[:16]}" if root_ else f"bank-{int(time.time())}"
