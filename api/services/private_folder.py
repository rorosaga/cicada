"""The memory folder is the person's alone: 700 for folders, 600 for files (G276, owner 2026-12-10).

Cicada made the folder with the system's defaults (755 and 644), so any other account on the same computer could read
every conversation in it. The Linux service already runs with ``UMask=0077``; this is the same promise on every
system, for a memory made before it, and for one made by the installer or an app.

* :func:`close` shuts the top folder. That alone keeps other accounts out of everything below it, so it runs first and
  at once, at every start and when a memory is made.
* :func:`tighten` then walks what is inside, so a file that leaves the folder with its mode (a copy, a backup) is
  still private. At start it runs in the background (:func:`at_start`).

**It only takes access away from others** (``mode & 0o700``): the person's own bits stay exactly as they are, so a git
object stays read-only and a git hook stays executable, and git sees no change (it tracks only the executable bit).
Not a process umask: the backend also runs programs that write in the person's own projects, and those files are not
Cicada's to hide.

Never followed or changed: a symlink, a file with another hard link (it may belong to something outside), and anything
another account owns. Nothing happens where the file system keeps no modes (Windows, an exFAT disk), or when the
"memory folder" is the person's home or a folder that holds it. Never raises: a mode never blocks a start.
"""
from __future__ import annotations

import asyncio
import logging
import os
import stat
import time
from pathlib import Path

from api.services import osproc, private_store

logger = logging.getLogger(__name__)

#: After the caches are warm (``main._staged_warm``), so a start stays as quick as it was.
START_DELAY_S = 45.0
#: The walk rests this often, so a first pass over a large memory never crowds the backend out.
_BATCH, _REST_S = 500, 0.005


def _ours(path: Path) -> bool:
    """Whether ``path`` is a folder of this account that Cicada may close: never the home or anything above it."""
    if os.name == "nt":
        return False
    real, home = Path(os.path.realpath(path)), Path(os.path.realpath(Path.home()))
    if real == home or real in home.parents:
        return False
    st = os.stat(real)
    return stat.S_ISDIR(st.st_mode) and osproc.mine(st)


def _strip(path: str, st: os.stat_result) -> bool:
    """Take the others' bits off one entry. True when it changed."""
    if not osproc.others_can_read(st) or not osproc.mine(st):
        return False
    os.chmod(path, stat.S_IMODE(st.st_mode) & 0o700)
    return True


def close(folder: Path) -> bool:
    """Shut the top folder to everyone else. True when it is private afterwards."""
    try:
        if not _ours(Path(folder)):
            return False
        real = os.path.realpath(folder)
        _strip(real, os.stat(real))
        return not osproc.others_can_read(os.stat(real))
    except FileNotFoundError:
        return False   # a copy that has not had its first download yet: it is closed as it is made
    except Exception as exc:  # noqa: BLE001 - whatever it is, a start goes on
        logger.warning("private folder: could not close the memory folder (%s)", type(exc).__name__)
        return False


@private_store.raw("a mode, never what a file says")
def tighten(folder: Path) -> int:
    """:func:`close`, then every folder and file inside. How many entries changed (0 when there was nothing to do)."""
    if not close(folder):   # not ours, or a file system that keeps no modes: the walk would change nothing
        return 0
    changed = failed = seen = 0
    for here, dirs, files in os.walk(os.path.realpath(folder), followlinks=False):
        for name in (*dirs, *files):
            path = os.path.join(here, name)
            seen += 1
            if not seen % _BATCH:
                time.sleep(_REST_S)
            try:
                st = os.lstat(path)
                if stat.S_ISDIR(st.st_mode) or (stat.S_ISREG(st.st_mode) and st.st_nlink == 1):
                    changed += _strip(path, st)
            except FileNotFoundError:
                continue   # a writer's temp file, gone since the listing
            except OSError:
                failed += 1
    if changed or failed:
        logger.info("private folder: %d entries made private%s", changed, f", {failed} could not be" if failed else "")
    return changed


async def at_start(folder: Path, *, delay_s: float = START_DELAY_S) -> None:
    """The background half of a start: what was made before this, or by an editor or git since the last one."""
    await asyncio.sleep(delay_s)
    try:
        await asyncio.to_thread(tighten, folder)
    except Exception as exc:  # noqa: BLE001 - a mode never takes the backend down
        logger.warning("private folder: stopped early (%s)", type(exc).__name__)
