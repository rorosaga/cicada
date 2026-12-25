"""Memory-bank registry: name -> on-disk memory dir, plus an active pointer.

A *memory bank* is one self-contained Cicada memory directory (its own
``entities/``, ``episodes/``, ``.git``, ``vector_index.db``, …). Banks let a
user keep separate knowledge graphs — e.g. one seeded from a Claude export and
one fresh — and switch between them without restarting the backend.

Design (see ``docs/goals/m5-prep/m6m7-banks-import-design.md``):

- The user's existing live memory dir at ``<memory_root>`` is the synthetic
  ``default`` bank, registered **in place** (``legacy: true``) — no bytes move.
- New banks live under ``<memory_root>/banks/<slug>/``, each self-contained.
- A single registry file ``<memory_root>/banks.yaml`` records every bank plus
  the ``active`` pointer.
- ``Settings.memory_path`` is a *computed property* that calls
  :func:`resolve_active_bank_path` on every access, so a bank switch (which
  mutates ``banks.yaml``, not the cached ``Settings`` object) takes effect with
  no restart.

**Legacy fallback (critical):** if ``banks.yaml`` is missing, or the active
bank is the legacy ``default``, :func:`resolve_active_bank_path` returns the
root unchanged. So an install (or a test tmp dir) with no banks structure
behaves *exactly* as before banks existed.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import time
import contextvars
import zipfile
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from loguru import logger

from api.services import demo_guard, predicates, private_store
from api.services.id_utils import sanitize_id

REGISTRY_FILENAME = "banks.yaml"
BANKS_SUBDIR = "banks"
DEFAULT_BANK = "default"
#: Deleted banks wait here, under the root, until someone empties it by hand
#: (G139 R-O19). Never versioned, never exported, never copied.
TRASH_DIRNAME = ".trash"

# Standard memory subdirectories scaffolded for every bank. Mirrors the set
# created by ``main.py`` lifespan so a fresh bank is immediately usable.
SCAFFOLD_SUBDIRS = (
    "entities",
    "nudges",
    "clarifications",
    "inbox",
    "episodes",
    "hubs",
    "sources",
    "candidates",
    "_procedures",
    # G146 (plan R-PE1) — the person's uploaded pictures (`assets/pictures/`): their own record, so versioned and
    # carried by an export. Empty until the first upload; git does not track an empty folder.
    "assets",
)

# Derived artifacts that live INSIDE a bank dir but are not memory: rebuildable
# from the markdown, so they are never versioned and never copied by a bank
# operation. The rule (G99): markdown+git is the only source of truth; a `.db`
# may exist only if deleting it costs CPU time and never a fact.
#
# This is not hygiene — it is a size bomb. `git_service.commit_changes` stages
# with `git add -A`, and `vector_index._rebuild_table` DROPs and rebuilds, so a
# tracked index means every Sleep cycle commits the whole file again (~30 MB on
# the live bank, ~11 GB/yr nightly). It also made `duplicate_bank` copy 30 MB
# into commit #1 of every new bank.
DERIVED_ARTIFACTS = (
    "vector_index.db",
    "vector_index.db-wal",
    "vector_index.db-shm",
    "vector_index.db-journal",
    # G136: the FTS5 lexical index (`search_index.py`) — same rule, same
    # directory, same reason.
    "search_index.db",
    "search_index.db-wal",
    "search_index.db-shm",
    "search_index.db-journal",
    # Audit A02/K01: an atomic page write's staging file (`markdown_parser._stage`)
    # and the other temp-then-replace writers' — never a page, never versioned.
    ".*.tmp",
    # G207: the quick read's provisional records (`awake_read`) — Sleep's reading replaces them, never versioned.
    ".awake",
)

_EXCLUDE_HEADER = "# Cicada: derived, rebuildable artifacts - never versioned (G99, G136)"

_BANK_GITIGNORE = "\n".join(
    (
        "# Derived, rebuildable from the markdown, never versioned (G99).",
        *DERIVED_ARTIFACTS,
        "",
    )
)


def _git_dir(path: Path) -> Path | None:
    """The directory git reads this bank's ``info/exclude`` from, or None.

    Usually ``<bank>/.git``. A bank checked out as a git worktree or a
    submodule has a ``.git`` FILE (``gitdir: <path>``) instead, and a
    worktree shares ``info/exclude`` through its common dir
    (``<gitdir>/commondir``). Missing that would leave the index unprotected
    in exactly the layouts nobody tests (G136 R2; portability).
    """
    dot = Path(path) / ".git"
    if dot.is_dir():
        return dot
    # ``surrogateescape`` + ``UnicodeError``: a path git wrote is bytes, not
    # necessarily UTF-8, and a decode error is a ValueError that an
    # OSError-only guard let escape into ``scaffold_bank`` — the lifespan's
    # unguarded call — so one odd byte kept the backend from booting
    # (S-back final review). surrogateescape round-trips through
    # ``os.fsencode``, so the resolved path is still the real one.
    try:
        head = dot.read_text(encoding="utf-8", errors="surrogateescape").strip() if dot.is_file() else ""
        if not head.startswith("gitdir:"):
            return None
        git_dir = (dot.parent / head[len("gitdir:"):].strip()).resolve()
        common = git_dir / "commondir"
        if common.is_file():
            git_dir = (git_dir / common.read_text(encoding="utf-8", errors="surrogateescape").strip()).resolve()
    except (OSError, UnicodeError, ValueError):
        return None
    return git_dir if git_dir.is_dir() else None


def git_dir(path: Path) -> Path | None:
    """This checkout's OWN git dir, or None: ``<bank>/.git``, or the ``gitdir:``
    target of a worktree's or submodule's ``.git`` file — never the common dir
    :func:`_git_dir` follows for ``info/exclude``. The pending-commit ledger
    (F2-back R-B5) is per checkout: two worktree banks share one common dir,
    and one bank's kept paths must never be committed by the other's writer.
    It lives in a git dir for the reason ``info/exclude`` does (G136 R2): a
    file in the tree is swept into the next ``git add -A`` commit under the
    wrong author."""
    dot = Path(path) / ".git"
    if dot.is_dir():
        return dot
    # Same decoding guard as `_git_dir` (S-back final review): git writes bytes.
    try:
        head = dot.read_text(encoding="utf-8", errors="surrogateescape").strip() if dot.is_file() else ""
        if not head.startswith("gitdir:"):
            return None
        own = (dot.parent / head[len("gitdir:"):].strip()).resolve()
    except (OSError, UnicodeError, ValueError):
        return None
    return own if own.is_dir() else None


def _append_exclude(path: Path, names: tuple[str, ...], header: str) -> bool:
    """Append the missing ``names`` to the repo's ``.git/info/exclude`` under
    ``header`` — never ``.gitignore`` (G136 R2: a tracked file dirtied here is
    swept into the next ``git add -A`` commit under the wrong author).
    Idempotent, never raises; a path with no git directory has nothing to
    protect. Read with ``surrogateescape`` and appended in binary, so an odd
    byte someone typed into the file can never block the exclusion."""
    git_dir = _git_dir(path)
    if git_dir is None:
        return False
    exclude = git_dir / "info" / "exclude"
    try:
        raw = exclude.read_bytes() if exclude.exists() else b""
        have = {line.strip() for line in raw.decode("utf-8", errors="surrogateescape").splitlines()}
        missing = [name for name in names if name not in have]
        if not missing:
            return False
        exclude.parent.mkdir(parents=True, exist_ok=True)
        lead = b"" if not raw or raw.endswith(b"\n") else b"\n"
        with exclude.open("ab") as fh:
            fh.write(lead + "\n".join([header, *missing]).encode("utf-8") + b"\n")
        return True
    except (OSError, UnicodeError, ValueError) as exc:
        logger.warning(f"bank_registry: could not update .git/info/exclude ({exc})")
        return False


def ensure_derived_excluded(path: Path) -> bool:
    """Make git ignore every derived artifact in this bank, via
    ``.git/info/exclude``. Returns True when it had to add a line.

    Why the exclude file and not ``.gitignore`` (G136 R2): the append
    branch in :func:`scaffold_bank` only fires when ``vector_index.db`` is
    missing from ``.gitignore``, so an existing bank would never learn a NEW
    derived name — and teaching it through ``.gitignore`` means dirtying a
    tracked file that the next ``git add -A`` writer sweeps into its own
    commit under the wrong author (the G85-class smear), or that trips the
    Sleep tail's clean-tree guard. ``.git/info/exclude`` is never tracked,
    never dirties the tree, and ``git add -A`` / ``git status`` honour it.
    New banks still get every name in ``.gitignore`` (``_BANK_GITIGNORE``) so
    the rule travels with a copied bank; this covers the ones that exist.

    Idempotent, cheap (one small read), never raises; a bank with no git
    directory has nothing to protect.

    The file is hand-editable and git reads it as bytes, so it is read with
    ``surrogateescape`` and appended in binary: a Latin-1 byte someone typed
    into it used to raise ``UnicodeDecodeError`` (a ValueError, past the
    OSError guard) out of ``scaffold_bank`` — failing boot, ``POST /banks``
    and every index build on that bank (S-back final review). Now an odd byte
    can never block the exclusion, and the bytes already there are untouched.
    """
    return _append_exclude(path, DERIVED_ARTIFACTS, _EXCLUDE_HEADER)


# --- Resolution (the load-bearing path) ------------------------------------


def registry_path(root: Path) -> Path:
    return Path(root) / REGISTRY_FILENAME


@dataclass(frozen=True)
class PinnedBank:
    """The bank one request runs in (G183(d), ``bank_binding``): resolved once, when the request starts."""

    root: Path
    name: str
    path: Path
    #: The bank's identity in ``banks.yaml`` (G181 phase 2), or None for a bank that has none yet.
    id: str | None = None


#: Set by ``bank_binding.require_same_bank`` for the request it runs in. A ContextVar, so it follows the request into
#: ``run_in_threadpool`` / ``asyncio.to_thread`` and into tasks the request starts, and never leaks into another request.
_PINNED: ContextVar[PinnedBank | None] = ContextVar("cicada_pinned_bank", default=None)


def _pinned(root: Path) -> PinnedBank | None:
    pin = _PINNED.get()
    return pin if pin is not None and pin.root == Path(root) else None


def pinned_bank() -> PinnedBank | None:
    """This context's pin, whatever its root — write admission checks it names the bank it admits (G183)."""
    return _PINNED.get()


def _active_record(root: Path) -> tuple[str, Path, str | None]:
    """``(name, dir, id)`` of the active bank from ONE registry read, ignoring any pin (see :func:`current_active`)."""
    root = Path(root)
    reg_file = registry_path(root)
    if not reg_file.exists():
        return DEFAULT_BANK, root, None
    try:
        registry = _read_registry_file(reg_file)
    except Exception:
        return DEFAULT_BANK, root, None
    active = registry.get("active")
    banks = registry.get("banks", {}) or {}
    name = str(active) if active and banks else DEFAULT_BANK
    record = banks.get(active)
    ident = _clean_id(record.get("id")) if isinstance(record, dict) else None
    if not record or record.get("legacy"):
        return name, root, ident
    return name, root / BANKS_SUBDIR / active, ident


def current_active(root: Path) -> tuple[str, Path]:
    """``(name, dir)`` of the active bank from ONE registry read, ignoring any pin — what a request is pinned to.

    The name is ``list_banks``' ``active`` (the roster the app names banks by); the dir follows the legacy fallbacks:
    a missing or corrupt registry, or an active bank that is legacy or unknown, resolves to ``root`` unchanged."""
    name, path, _ident = _active_record(root)
    return name, path


def pin_request_bank(root: Path) -> PinnedBank:
    """Pin the active bank, as it is now, for the rest of this request's context."""
    name, path, ident = _active_record(root)
    pin = PinnedBank(Path(root), name, path, ident)
    _PINNED.set(pin)
    return pin


def unpin() -> None:
    """Drop this context's pin, so the work that follows resolves the active bank when it runs. Called first by every
    unattended entry point (a scheduler job): a callback can carry a copy of the request context that scheduled it,
    and the bank it must use is the one active when it FIRES, not when it was registered."""
    _PINNED.set(None)


def unpinned_context() -> contextvars.Context:
    """A copy of the current context with no pin — to register a scheduler job, or start a long-lived task, from inside
    a request without handing it that request's bank."""
    ctx = contextvars.copy_context()
    ctx.run(_PINNED.set, None)
    return ctx


def run_unpinned(fn, /, *args, **kwargs):
    """Call ``fn`` in an unpinned copy of the current context: anything it schedules (APScheduler's wakeup and timer
    callbacks, ``call_soon``/``call_later``) captures that clean context, not the request's pin."""
    return unpinned_context().run(fn, *args, **kwargs)


def resolve_active_bank_path(root: Path) -> Path:
    """Return the on-disk dir for the active bank — the request's pinned bank inside a request (G183(d)), so a
    switch while the request awaits a lock, a thread or a commit never moves its writes into another bank.

    Legacy fallback: missing registry, or an active bank that is legacy /
    unknown, resolves to ``root`` unchanged. This keeps every pre-banks install
    and every test tmp dir behaving exactly as before.
    """
    pin = _pinned(root)
    return pin.path if pin is not None else current_active(root)[1]


def bank_dir(root: Path, name: str) -> Path:
    """Resolve a *named* bank's dir (legacy default -> root, else banks/<name>)."""
    root = Path(root)
    reg_file = registry_path(root)
    if reg_file.exists():
        try:
            registry = _read_registry_file(reg_file)
            record = (registry.get("banks", {}) or {}).get(name)
            if record and record.get("legacy"):
                return root
        except Exception:
            pass
    if name == DEFAULT_BANK:
        # No registry yet, or default not explicitly recorded: default is the
        # legacy in-place dir.
        return root
    return root / BANKS_SUBDIR / name


# --- Registry I/O ----------------------------------------------------------


def _read_registry_file(reg_file: Path) -> dict[str, Any]:
    data = yaml.safe_load(reg_file.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        return {}
    data.setdefault("banks", {})
    return data


def active_bank_name(root: Path) -> str:
    """The active bank's name as the roster reports it (``list_banks``' ``active``) — the request's pinned bank inside
    a request (G183(d)). Read-only, like ``load_registry``."""
    pin = _pinned(root)
    return pin.name if pin is not None else current_active(root)[0]


def load_registry(root: Path) -> dict[str, Any]:
    """Load the registry, synthesizing the legacy default bank if absent.

    Always returns a dict with ``active`` (str) and ``banks`` (dict). When no
    ``banks.yaml`` exists yet, the returned registry describes a single legacy
    ``default`` bank pointing at ``root`` in place — but nothing is written to
    disk (resolution stays pure until a mutation forces a write).
    """
    root = Path(root)
    reg_file = registry_path(root)
    if reg_file.exists():
        registry = _read_registry_file(reg_file)
        if registry.get("active") and registry.get("banks"):
            return registry
    # Synthesize the legacy default.
    return {
        "active": DEFAULT_BANK,
        "banks": {
            DEFAULT_BANK: {
                "legacy": True,
                "created": date.today().isoformat(),
                "description": "Primary memory",
            }
        },
    }


def save_registry(root: Path, registry: dict[str, Any]) -> None:
    reg_file = registry_path(Path(root))
    reg_file.parent.mkdir(parents=True, exist_ok=True)
    reg_file.write_text(
        yaml.dump(registry, default_flow_style=False, sort_keys=False),
        encoding="utf-8",
    )


def _ensure_registry(root: Path) -> dict[str, Any]:
    """Load the registry, persisting the synthesized legacy default if it was
    missing, so subsequent mutations have a concrete file to extend."""
    root = Path(root)
    reg_file = registry_path(root)
    registry = load_registry(root)
    if not reg_file.exists():
        save_registry(root, registry)
    return registry


# --- Identity (G181 phase 2) ------------------------------------------------
#
# Every bank carries a random ``id`` in its ``banks.yaml`` record: what a client on another machine (the `cicada`
# command, the app later) compares instead of a filesystem path, which means nothing across machines (ruling 21a,
# amended 2026-10-16). Minted by the backend at startup (:func:`ensure_bank_ids`) and by every create or duplicate;
# kept by a rename (the same bank); never copied. Reading never writes one.

_ID_RE = re.compile(r"^[0-9a-f]{16,64}$")


def _clean_id(value) -> str | None:
    return value if isinstance(value, str) and _ID_RE.match(value) else None


def new_bank_id() -> str:
    return secrets.token_hex(16)


def bank_id(root: Path, name: str) -> str | None:
    """The named bank's id, or None (no registry, no record, or none minted yet). Read-only."""
    reg_file = registry_path(Path(root))
    if not reg_file.exists():
        return None
    try:
        record = (_read_registry_file(reg_file).get("banks", {}) or {}).get(name)
    except Exception:
        return None
    return _clean_id(record.get("id")) if isinstance(record, dict) else None


def name_of(path: Path) -> str:
    """The name the roster gives the bank at ``path`` — what `cicada status` and the app call it — never the folder's
    name unless no registry names it (G202, D6: a fresh root's bank lives in the root folder, `memory`, and is called
    `default`). Read-only."""
    path = Path(path)
    if path.parent.name == BANKS_SUBDIR and registry_path(path.parent.parent).exists():
        return path.name
    reg_file = registry_path(path)
    if not reg_file.exists():
        return path.name
    try:
        banks = _read_registry_file(reg_file).get("banks", {}) or {}
    except Exception:
        return path.name
    legacy = [str(n) for n, r in banks.items() if isinstance(r, dict) and r.get("legacy")]
    return legacy[0] if legacy else DEFAULT_BANK


def bank_ids(root: Path) -> list[str]:
    """Every bank's id in this memory root (the root's identity, as a set of its banks). Read-only."""
    reg_file = registry_path(Path(root))
    if not reg_file.exists():
        return []
    try:
        banks = _read_registry_file(reg_file).get("banks", {}) or {}
    except Exception:
        return []
    return [i for r in banks.values() if isinstance(r, dict) and (i := _clean_id(r.get("id")))]


def ensure_bank_ids(root: Path) -> bool:
    """Give every bank in ``banks.yaml`` an id it lacks, persisting the synthesized legacy default first when the root
    has no registry yet (resolution is unchanged by construction: :func:`load_registry` synthesizes exactly what is
    written). True when anything was written. The backend's startup call; never raises into it."""
    root = Path(root)
    try:
        registry = load_registry(root)
        changed = not registry_path(root).exists()
        for record in (registry.get("banks", {}) or {}).values():
            if isinstance(record, dict) and _clean_id(record.get("id")) is None:
                record["id"] = new_bank_id()
                changed = True
        if changed:
            save_registry(root, registry)
        _registry_out_of_root_history(root, wrote=changed)
        return changed
    except Exception as exc:  # noqa: BLE001 - an identity never blocks a boot
        logger.warning(f"bank: could not give the banks an id ({type(exc).__name__})")
        return False


_REGISTRY_EXCLUDE_HEADER = "# Cicada: the bank registry (banks.yaml) is the root's, never a bank's history (G181)"


def _registry_out_of_root_history(root: Path, *, wrote: bool) -> None:
    """A legacy root IS its default bank's git repo, so ``banks.yaml`` sits in that bank's tree. Written at boot by
    :func:`ensure_bank_ids`, it would otherwise be swept into the next ``git add -A`` writer's commit under that
    writer's author (the G85-class smear). Untracked: excluded via ``.git/info/exclude`` (never ``.gitignore``, G136
    R2). Already tracked (an older install's sweep): the id write is committed alone, as ``cicada``. A root that is not
    a git repo has nothing to protect."""
    if _git_dir(root) is None:
        return
    from api.services import git_service

    try:
        tracked = bool(git_service._git_sync(root, "ls-files", "--", REGISTRY_FILENAME).strip())
    except git_service.GitError:
        return
    if not tracked:
        _append_exclude(root, (REGISTRY_FILENAME,), _REGISTRY_EXCLUDE_HEADER)
        return
    if wrote:
        message = git_service.build_commit_message(
            f"Bank identities {date.today().isoformat()}",
            [f"{REGISTRY_FILENAME}: updated (trigger: bank-ids)"], authors=["cicada"])
        git_service.commit_paths_sync(root, message, [REGISTRY_FILENAME])


# --- Scaffolding -----------------------------------------------------------


def scaffold_bank(path: Path, *, git_init: bool = True) -> None:
    """Create the standard memory subdir structure + seed files at ``path``.

    Idempotent. Mirrors ``main.py`` lifespan so a bank dir is immediately a
    valid memory root. Optionally ``git init``s the dir (each bank is its own
    git repo for independent provenance/history).
    """
    path = Path(path)
    new = not path.exists()
    for subdir in SCAFFOLD_SUBDIRS:
        (path / subdir).mkdir(parents=True, exist_ok=True)
    from api.services import private_folder

    private_folder.close(path)   # G276: shut before the first word is written into it

    gitignore_path = path / ".gitignore"
    if not gitignore_path.exists():
        gitignore_path.write_text(_BANK_GITIGNORE, encoding="utf-8")
    elif not any(
        line.strip() == DERIVED_ARTIFACTS[0]
        for line in gitignore_path.read_text(encoding="utf-8").splitlines()
    ):
        # Existing bank predating this rule: append rather than clobber a
        # user-authored ignore file.
        with gitignore_path.open("a", encoding="utf-8") as fh:
            fh.write("\n" + _BANK_GITIGNORE)

    # Wave-1 1.3: seed the real predicate map (canonical/synonyms/cardinality)
    # rather than a bare `{}` placeholder — an unpopulated map left every
    # predicate to fall through the cardinality oracle's conservative
    # "unseen => coexist" default, silently disabling conflict detection for
    # a brand-new bank until Sleep happened to install the seed itself.
    predicates.install_predicate_map(path)
    preferences_path = path / "_preferences.md"
    if not preferences_path.exists():
        preferences_path.write_text(
            "# Preferences\n\n<!-- Always-injected behavioral block. "
            "Human-authored; never overwritten by Sleep. -->\n",
            encoding="utf-8",
        )

    if git_init and not (path / ".git").exists():
        try:
            subprocess.run(
                ["git", "init"],
                cwd=str(path),
                check=True,
                capture_output=True,
            )
        except (subprocess.CalledProcessError, FileNotFoundError):
            # git absent / failing must not block bank creation; provenance
            # features simply degrade.
            pass

    if git_init:
        # G181: a headless server has no git identity, and git refuses every commit without one.
        from api.services import git_service

        try:
            git_service.ensure_commit_identity_sync(path)
        except git_service.GitError as exc:
            logger.warning(f"bank: could not set a fallback commit identity: {exc}")

    # G136: every derived name is excluded even in a bank whose .gitignore
    # predates it (see ensure_derived_excluded for why not .gitignore).
    ensure_derived_excluded(path)
    if new:
        private_folder.tighten(path)   # an existing memory's files are the start's background pass


# --- Counts ----------------------------------------------------------------


def _count(path: Path, subdir: str) -> int:
    d = Path(path) / subdir
    if not d.is_dir():
        return 0
    return len(private_store.names(d))


# --- Lifecycle (create / list / activate / duplicate) ----------------------


def list_banks(root: Path) -> dict[str, Any]:
    """Return ``{"banks": [ {name, active, entityCount, episodeCount,
    createdAt, description} ], "active": <name>}`` (snake-cased keys; the
    router maps to the wire schema)."""
    root = Path(root)
    registry = load_registry(root)
    active = registry.get("active", DEFAULT_BANK)
    banks: list[dict[str, Any]] = []
    for name in ordered_names(registry):
        record = (registry.get("banks", {}) or {})[name]
        path = bank_dir(root, name)
        banks.append(
            {
                "name": name,
                "active": name == active,
                "entity_count": _count(path, "entities"),
                "episode_count": _count(path, "episodes"),
                "created_at": str(record.get("created", "")),
                "description": record.get("description", "") or "",
                # G139 R-O18: the bank that IS the memory folder — never
                # offered for deletion (trash_bank refuses it too).
                "legacy": bool(record.get("legacy")),
                # G117 round 4 (T-Demo): the app's banner and tour key off the
                # demo_guard answer — the manifest or the generator's identity,
                # never the name (R-CS10). One small read per bank.
                "demo": demo_guard.is_demo(path),
                # G181 phase 2: the bank's identity, what a client on another machine pins (never a path).
                "id": _clean_id(record.get("id")) if isinstance(record, dict) else None,
            }
        )
    return {"banks": banks, "active": active}


def ordered_names(registry: dict[str, Any]) -> list[str]:
    """The banks in the order the person arranged them (the registry's ``order`` list), a bank not in it after them in
    registry order: a new one lands last, a trashed or renamed name left in the list is ignored (app-fixes-1109)."""
    banks = registry.get("banks", {}) or {}
    first = [n for n in (registry.get("order") or []) if n in banks]
    seen = set(first)
    return first + [n for n in banks if n not in seen]


def reorder_banks(root: Path, names: list[str]) -> None:
    """Keep the person's order of the memory switcher. Unknown names are ignored, a bank left out keeps its place
    after the named ones; the registry is the one store, so every client and a restart see the same order."""
    root = Path(root)
    registry = _ensure_registry(root)
    banks = registry.get("banks", {}) or {}
    wanted: list[str] = []
    for name in names:
        if name in banks and name not in wanted:
            wanted.append(name)
    registry["order"] = wanted + [n for n in ordered_names(registry) if n not in wanted]
    save_registry(root, registry)


def create_bank(root: Path, name: str, description: str = "", *, seed_owner: bool = True) -> str:
    """Create a NEW bank under ``<root>/banks/<slug>``. Returns the slug.

    Empty but for the owner's page (``owner_identity.seed_owner_page``): every
    memory starts with the person it belongs to, and beliefs accrue from chats
    and consolidation. ``seed_owner=False`` is the demo's, which writes its own
    owner page (`demo_bank`).

    Raises ``ValueError`` if the name slugs to an existing bank (or to the
    reserved legacy default).
    """
    root = Path(root)
    slug = sanitize_id(name)
    registry = _ensure_registry(root)
    banks = registry.setdefault("banks", {})
    if slug in banks:
        raise ValueError(f"Bank '{slug}' already exists")

    path = root / BANKS_SUBDIR / slug
    if path.exists():
        raise ValueError(f"Bank directory '{slug}' already exists on disk")
    scaffold_bank(path)

    banks[slug] = {
        "legacy": False,
        "created": date.today().isoformat(),
        "description": description or "",
        "id": new_bank_id(),
    }
    save_registry(root, registry)
    if seed_owner:
        # Deferred: `owner_identity` imports `api.config`, which imports this module.
        from api.services import owner_identity

        owner_identity.seed_owner_page(path)
        # Owner 2026-10-22: a new memory consolidates nightly by default (the demo, seed_owner=False, does not).
        from api.services import sleep_scheduler

        sleep_scheduler.seed_new_bank_schedule(path)
    return slug


def activate_bank(root: Path, name: str) -> None:
    """Point ``active`` at ``name``. Raises ``ValueError`` if unknown.

    Stamps ``last_active_at`` (aware UTC) on the bank being LEFT (G141
    capture-side track, R-CS11): the one record of which real bank was open
    most recently, which is where the Stop hook saves a session while the demo
    bank is open (:func:`capture_bank`). Re-activating the active bank stamps
    nothing; ``list_banks`` never reads the key, so ``/banks`` is unchanged.
    """
    root = Path(root)
    registry = _ensure_registry(root)
    banks = registry.get("banks", {}) or {}
    if name not in banks:
        raise ValueError(f"Unknown bank '{name}'")
    private_store.check(bank_dir(root, name))   # G281: a memory this Cicada can't read is never switched to
    record = banks.get(name)
    if isinstance(record, dict) and record.get("replica"):
        from api.services import replica_guard

        if not replica_guard.active():
            # G132 phase 1 B (review of #567): a copy only follows its home; opened here it would run Sleep and
            # capture and drift. It is opened again by keeping a copy (Settings → Devices), never by a switch.
            raise ValueError(f"'{name}' is a copy of a memory another computer holds; it opens only while this "
                             "computer keeps a copy")
    previous = registry.get("active")
    if previous and previous != name and isinstance(banks.get(previous), dict):
        banks[previous]["last_active_at"] = datetime.now(timezone.utc).isoformat()
    registry["active"] = name
    save_registry(root, registry)
    try:
        from api.services import cycle_usage

        cycle_usage.reset_cache()  # the engine menu's "last cycle" is per bank
    except Exception:  # pragma: no cover - defensive
        pass


def most_recent_real_bank(root: Path) -> str | None:
    """The real bank a capture falls back to while a demo bank is active (R-CS11).

    Among the registered banks that are not active, exist on disk and are not
    demo banks: the one LEFT most recently (``last_active_at``). A registry
    written before the stamp existed has none — then the only real bank is the
    answer when there is exactly one (the common install: the legacy
    ``default`` plus ``demo``), and ``None`` when there are several: Cicada
    never guesses which of two real memories a conversation belongs to.
    """
    root = Path(root)
    registry = load_registry(root)
    active = registry.get("active")
    candidates: list[tuple[str, str]] = []
    for name, record in (registry.get("banks", {}) or {}).items():
        if name == active:
            continue
        path = bank_dir(root, name)
        if not path.is_dir() or demo_guard.is_demo(path):
            continue
        stamp = str(record.get("last_active_at") or "") if isinstance(record, dict) else ""
        candidates.append((stamp, name))
    stamped = [c for c in candidates if c[0]]
    if stamped:
        return max(stamped)[1]
    return candidates[0][1] if len(candidates) == 1 else None


#: Where "Finish setting up" lands when there is no real memory at all (G117 round 4, T-Demo).
NEW_MEMORY_NAME = "My memory"


def leave_demo_target(root: Path) -> str | None:
    """The real bank the demo banner's *Finish setting up* returns to (G117 round 4, F-08), or None when the active
    bank is not a demo (nothing to leave). Resolved per call from ``banks.yaml`` (the split-brain rule):

    1. the real bank left most recently — :func:`most_recent_real_bank`, the capture fallback's own answer; entering
       the demo stamped the bank it left (R-CS11), so this is where the person came from;
    2. else, when several real banks carry no stamp, the legacy ``default`` if it is real, then the oldest created —
       the capture rule never guesses which memory a *conversation* belongs to, but here the person asked to leave,
       and the Welcome that follows names the memory it opened (ruling R-DT3);
    3. else a new, empty bank named :data:`NEW_MEMORY_NAME` — the brief: "or creates one when there is none".
    """
    root = Path(root)
    registry = load_registry(root)
    active = registry.get("active")
    if not active or not demo_guard.is_demo(bank_dir(root, active)):
        return None
    target = most_recent_real_bank(root)
    if target is not None:
        return target
    real = [(str((record or {}).get("created") or ""), name)
            for name, record in (registry.get("banks", {}) or {}).items()
            if name != active and bank_dir(root, name).is_dir() and not demo_guard.is_demo(bank_dir(root, name))]
    if real:
        names = {name for _, name in real}
        return DEFAULT_BANK if DEFAULT_BANK in names else min(real)[1]
    return create_bank(root, NEW_MEMORY_NAME, "Your own memory.")


@dataclass(frozen=True)
class CaptureBank:
    """Where an unattended capture writes (R-CS12). ``redirected_from`` names
    the demo bank that was active when the capture was sent elsewhere."""

    name: str
    path: Path
    redirected_from: str | None = None


def capture_bank(root: Path) -> CaptureBank | None:
    """The active bank, unless it is a demo bank — then the real bank left most
    recently, or ``None`` when there is none to choose (R-CS12). Resolved per
    call from ``banks.yaml``, like every bank path (the split-brain rule)."""
    root = Path(root)
    active = active_bank_name(root)   # pin-aware, with the path below: one bank, never two halves of a switch
    path = resolve_active_bank_path(root)
    if not demo_guard.is_demo(path):
        return CaptureBank(active, path)
    fallback = most_recent_real_bank(root)
    if fallback is None:
        return None
    return CaptureBank(fallback, bank_dir(root, fallback), redirected_from=active)


@private_store.raw("copies a whole memory as bytes, never reading what a file says")
def duplicate_bank(root: Path, name: str, new_name: str) -> str:
    """Copy the *named* bank's tree into a new ``banks/<newSlug>`` bank.

    Excludes ``.git`` (a fresh ``git init`` is run in the copy so version
    history does not fork-share) and the top-level ``banks/`` container +
    ``banks.yaml`` (relevant only when the source is the legacy default at the
    root), and never follows or copies a symlink (audit A04, as export).
    Returns the new slug.
    """
    root = Path(root)
    registry = _ensure_registry(root)
    banks = registry.setdefault("banks", {})
    if name not in banks:
        raise ValueError(f"Unknown bank '{name}'")

    new_slug = sanitize_id(new_name)
    if new_slug in banks:
        raise ValueError(f"Bank '{new_slug}' already exists")

    src = bank_dir(root, name)
    dst = root / BANKS_SUBDIR / new_slug
    if dst.exists():
        raise ValueError(f"Bank directory '{new_slug}' already exists on disk")
    dst.mkdir(parents=True, exist_ok=True)
    from api.services import private_folder

    private_folder.close(dst)   # G276: before the copy, which keeps its source's modes

    # Copy only memory content. When the source is the legacy default (== root),
    # we must NOT recurse into banks/ or copy banks.yaml.
    # G139 R-O19: nor the trash of deleted banks, which sits in the root too.
    _by_name = shutil.ignore_patterns(
        ".git", BANKS_SUBDIR, REGISTRY_FILENAME, TRASH_DIRNAME, *DERIVED_ARTIFACTS
    )

    def _ignore(directory: str, names: list[str]) -> set[str]:
        # Audit A04: a symlink is skipped at any depth, whatever it points at —
        # export's policy. `copytree` dereferences links by default, so a link
        # inside the bank pulled a directory or file from OUTSIDE it into the
        # copy as ordinary files.
        return set(_by_name(directory, names)) | {n for n in names if os.path.islink(os.path.join(directory, n))}

    for child in src.iterdir():
        if child.name in (".git", BANKS_SUBDIR, REGISTRY_FILENAME, TRASH_DIRNAME):
            continue
        if child.is_symlink():
            continue
        if child.name in DERIVED_ARTIFACTS:
            # Rebuilt on first use; copying it would put a ~30 MB blob in the
            # new bank's first commit (G99).
            continue
        target = dst / child.name
        if child.is_dir():
            shutil.copytree(child, target, ignore=_ignore)
        else:
            shutil.copy2(child, target)

    # Ensure the standard scaffold + a fresh independent git repo exist.
    scaffold_bank(dst)

    banks[new_slug] = {
        "legacy": False,
        "created": date.today().isoformat(),
        "description": f"Copy of {name}",
        "id": new_bank_id(),   # a copy is another bank: never the source's identity
    }
    save_registry(root, registry)
    return new_slug


def rename_bank(root: Path, name: str, new_name: str) -> str:
    """Rename a bank in the registry, returning the new slug.

    - **Legacy default** (in-place at ``root``): renames the registry KEY only.
      The files stay at ``<root>`` (no relocation) and the renamed bank keeps
      ``legacy: True``, so :func:`resolve_active_bank_path` / :func:`bank_dir`
      still resolve it to the root.
    - **Non-legacy bank**: moves ``banks/<oldSlug>`` -> ``banks/<newSlug>`` on
      disk and rekeys the registry.

    The ``active`` pointer follows the rename when the renamed bank was active.

    Raises ``ValueError`` on an unknown source, a blank new name, or a slug
    collision with an existing bank.
    """
    root = Path(root)
    if not (new_name or "").strip():
        raise ValueError("New bank name is required")

    registry = _ensure_registry(root)
    banks = registry.setdefault("banks", {})
    if name not in banks:
        raise ValueError(f"Unknown bank '{name}'")

    new_slug = sanitize_id(new_name)
    if new_slug == name:
        return new_slug
    if new_slug in banks:
        raise ValueError(f"Bank '{new_slug}' already exists")

    record = banks[name]
    if not record.get("legacy"):
        # Relocate the on-disk dir for a non-legacy bank.
        src = root / BANKS_SUBDIR / name
        dst = root / BANKS_SUBDIR / new_slug
        if dst.exists():
            raise ValueError(f"Bank directory '{new_slug}' already exists on disk")
        if src.exists():
            src.rename(dst)

    # Rekey while preserving insertion order is not required; just re-add.
    banks[new_slug] = banks.pop(name)
    if registry.get("active") == name:
        registry["active"] = new_slug
    if isinstance(registry.get("order"), list):   # a rename keeps the bank's place in the person's order
        registry["order"] = [new_slug if n == name else n for n in registry["order"]]
    save_registry(root, registry)
    return new_slug


# --- Trash + export (G139, R-O18…R-O20) -------------------------------------

#: An export older than this in `$CICADA_HOME/exports` was abandoned mid-download.
_EXPORT_MAX_AGE_S = 3600
_TRASH_EXCLUDE_HEADER = "# Cicada: deleted banks wait here, never versioned (G139)"
#: Never exported from, or copied out of, a legacy root: other banks, the
#: registry, and the trash.
_ROOT_ONLY = frozenset({BANKS_SUBDIR, REGISTRY_FILENAME, TRASH_DIRNAME})


class UnknownBank(ValueError):
    pass


class BankInUse(ValueError):
    pass


class LegacyBankInPlace(ValueError):
    pass


def ensure_trash_excluded(root: Path) -> bool:
    """A legacy root IS a git repo (its bank lives in place), and a trashed
    bank carries its own `.git` — untracked, the next `git add -A` would sweep
    it in as a gitlink. So `.trash/` is excluded before anything moves."""
    return _append_exclude(root, (f"{TRASH_DIRNAME}/",), _TRASH_EXCLUDE_HEADER)


def trash_bank(root: Path, name: str, *, now: datetime | None = None) -> Path:
    """Move a bank to `<root>/.trash/<name>-<UTC>` and drop it from the registry.

    Reversible by hand — nothing is erased (spec decision 17). Refuses the
    active bank (the backend is reading it) and a legacy bank (it IS the
    memory folder; moving it would move every other bank with it)."""
    root = Path(root)
    registry = _ensure_registry(root)
    banks = registry.setdefault("banks", {})
    if name not in banks:
        raise UnknownBank(f"Unknown bank '{name}'")
    # Legacy first: the default bank is usually also the active one, and "it IS
    # the memory folder" is the reason that stays true after a switch.
    if (banks[name] or {}).get("legacy"):
        raise LegacyBankInPlace(name)
    if registry.get("active") == name:
        raise BankInUse(name)
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    dst = root / TRASH_DIRNAME / f"{name}-{stamp}"
    src = root / BANKS_SUBDIR / name
    ensure_trash_excluded(root)
    if src.exists():
        if dst.exists():
            raise ValueError(f"{dst.name} is already in the trash")
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)   # same filesystem: both live under the root
    del banks[name]
    save_registry(root, registry)
    return dst


def export_zip(root: Path, name: str, dest_dir: Path, *, history: bool = False, now: datetime | None = None) -> Path:
    """Zip one bank into `dest_dir` (inside `$CICADA_HOME`; the caller streams and deletes it, R-O20). What travels:
    :func:`write_zip`."""
    dest = export_path(root, name, dest_dir, now=now)
    fh = private_store.open_write(dest, mode=0o666, exclusive=True)
    try:
        with fh:
            write_zip(root, name, fh, history=history)
    except BaseException:
        private_store.unlink(dest, missing_ok=True)   # half an archive is never left (a full disk)
        raise
    return dest


def export_path(root: Path, name: str, dest_dir: Path, *, suffix: str = "", ending: str = ".zip",
                now: datetime | None = None) -> Path:
    """A free name for one export in `dest_dir`, which is made, and swept of what an old download left."""
    if name not in (load_registry(Path(root)).get("banks") or {}):
        raise UnknownBank(f"Unknown bank '{name}'")
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    dest_dir.mkdir(parents=True, exist_ok=True)
    # A download the app abandoned mid-stream never reached the response's
    # cleanup, and every archive is a full copy of a bank: sweep any left over
    # from more than an hour ago before writing a new one.
    cutoff = time.time() - _EXPORT_MAX_AGE_S
    # A password-protected one too (`sealed_export`), and one for another Mac (`memory_file`).
    for stale in [*private_store.paths(dest_dir, "cicada-*.zip*"), *private_store.paths(dest_dir, "cicada-*.cicada")]:
        try:
            if stale.stat().st_mtime < cutoff:
                private_store.unlink(stale)
        except OSError:
            pass
    dest = dest_dir / f"cicada-{name}-{stamp}{ending}{suffix}"
    # Two exports of one bank in the same second: the second must not
    # truncate the archive the first is still streaming.
    n = 2
    while dest.exists():
        dest = dest_dir / f"cicada-{name}-{stamp}-{n}{ending}{suffix}"
        n += 1
    return dest


@private_store.raw("lists a whole memory's files, never reading what one says")
def export_files(root: Path, name: str) -> tuple[list[tuple[str, Path]], list[tuple[str, Path]]]:
    """``(files, empty folders)`` of one bank as an export carries them, each with its name inside the bank.

    Derived files are rebuilt on first use and never travel (G99); a legacy root's other banks, registry and trash are not
    this bank; symlinks are never followed, so nothing outside the bank can ride along."""
    root = Path(root)
    if name not in (load_registry(root).get("banks") or {}):
        raise UnknownBank(f"Unknown bank '{name}'")
    src = bank_dir(root, name)
    in_place = src.resolve() == root.resolve()
    files: list[tuple[str, Path]] = []
    empty: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(src, followlinks=False):
        here = Path(dirpath)
        rel = here.relative_to(src)
        at_top = rel == Path(".")
        dirnames[:] = [
            d for d in dirnames
            if not (here / d).is_symlink()
            and not (at_top and (d == TRASH_DIRNAME or d in DERIVED_ARTIFACTS or (in_place and d in _ROOT_ONLY)))
        ]
        # An empty folder travels too: `git gc` (an emptied Recently Deleted runs it) leaves `.git/refs` empty, and
        # without that folder git says the whole history is not a repository.
        if not filenames and not dirnames and not at_top:
            empty.append((rel.as_posix(), here))
        for fn in filenames:
            full = here / fn
            if full.is_symlink():
                continue
            if at_top and (fn in DERIVED_ARTIFACTS or (in_place and fn in _ROOT_ONLY)):
                continue
            files.append(((rel / fn).as_posix(), full))
    return files, empty


@private_store.raw("archives a whole memory as bytes; `export_copy` reads what it masks")
def write_zip(root: Path, name: str, out, *, history: bool = False) -> None:
    """One bank's archive, written to ``out``: a file, or the pipe of the protected export, which can't seek. The
    archive's top folder is the bank's name. What it can hold: :func:`export_files`.

    By default a copy to keep: no earlier version of anything, and passwords, cards and IDs masked (`export_copy`). With
    ``history``, every file as it is and the whole git history."""
    from api.services import export_copy

    files, empty = export_files(root, name)
    copy = None
    if not history:
        copy = export_copy.plan(files)
        files = [f for f in files if not export_copy.left_out(f[0])]
        empty = [e for e in empty if not export_copy.left_out(e[0])]
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel, folder in empty:
            zf.write(folder, arcname=f"{name}/{rel}/")
        for rel, full in files:
            if copy is None:
                zf.write(full, arcname=f"{name}/{rel}")
                continue
            try:
                info = zipfile.ZipInfo.from_file(full, arcname=f"{name}/{copy.name(rel)}")
                raw = full.read_bytes()
            except FileNotFoundError:      # gone since the look: a page being written had a temporary file beside it
                continue
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, copy.data(rel, raw))
