"""A backend's own log files stay bounded (G273, lean storage).

The backend writes its output to a file it never closes: launchd's ``StandardOutPath``/``StandardErrorPath``
(``backend.out.log``, ``backend.err.log``) and the app's spawn (``backend.log``, opened for append). Nothing trimmed
them: on the owner's Mac ``backend.out.log`` held 102 MB of access lines since 1 September, and a release install grows
``backend.log`` the same way. At start, a file that is this backend's own stdout or stderr, carries one of
``diagnostics.BACKEND_LOGS``' names and is past ``CAP_BYTES`` keeps its last ``KEEP_BYTES`` (from a line start) in
``<name>.1``, replacing the previous one, and starts again from empty.

Only this process's own descriptors are trimmed, never a file another process may hold: the offset of a descriptor
opened without ``O_APPEND`` (the app's) is shared with this process, so moving it to 0 after the truncate means no
write lands past the end and leaves a hole. A log line never leaves this computer here; nothing is read but the tail.
"""
from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

CAP_BYTES = 20 * 1024 * 1024
KEEP_BYTES = 2 * 1024 * 1024


def _known_logs(dirs) -> dict[tuple[int, int], Path]:
    """The backend log files in the fixed log folders, by (device, inode): a descriptor is matched to one of them,
    never to a path read off the descriptor."""
    from api.services.diagnostics import BACKEND_LOGS

    found: dict[tuple[int, int], Path] = {}
    for d in dirs:
        for name in BACKEND_LOGS:
            p = Path(d) / name
            try:
                st = p.stat()
            except OSError:
                continue
            found.setdefault((st.st_dev, st.st_ino), p)
    return found


def trim_own_logs(dirs, fds: tuple[int, ...] = (1, 2), *, cap: int = CAP_BYTES,
                  keep: int = KEEP_BYTES) -> list[str]:
    """Trim each of ``fds`` that is one of the backend logs in ``dirs`` (``diagnostics.log_dirs``) past ``cap``;
    returns the names trimmed. Never raises."""
    try:
        known = _known_logs(dirs)
    except Exception:  # noqa: BLE001
        return []
    done: list[str] = []
    seen: set[tuple[int, int]] = set()
    for fd in fds:
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or (st.st_dev, st.st_ino) in seen:
                continue
            seen.add((st.st_dev, st.st_ino))
            if st.st_size <= cap:
                continue
            path = known.get((st.st_dev, st.st_ino))
            if path is None:
                continue
            for stream in (sys.stdout, sys.stderr):
                try:
                    stream.flush()
                except (OSError, ValueError, AttributeError):
                    pass
            with open(path, "rb") as fh:
                fh.seek(max(0, st.st_size - keep))
                tail = fh.read(keep)
            cut = tail.find(b"\n")
            if 0 <= cut < len(tail) - 1:
                tail = tail[cut + 1:]
            old = path.with_name(path.name + ".1")
            tmp = path.with_name(f".{path.name}.1.tmp")
            tmp.write_bytes(tail)
            os.replace(tmp, old)
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            done.append(path.name)
        except OSError:
            continue
    return done
