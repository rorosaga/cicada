"""G281 stage 2, slice 1: nothing but `private_store` names a memory's conversations folder to open it. A file still
doing so is on `private_direct.STILL_DIRECT`; the list only shrinks. The tripwire (conftest) catches what a test runs;
this catches what no test runs, and the files the tripwire can't see through (git, SQLite)."""
from __future__ import annotations

import re
from pathlib import Path

from api.services.private_direct import STILL_DIRECT

REPO = Path(__file__).resolve().parents[2]
#: A path built to the folder: ``x / "episodes"``, ``"episodes/..."``, ``os.path.join(x, "episodes")``, ``Path(x, "episodes")``.
DIRECT = re.compile(r"""/\s*["']episodes["']|["']episodes/|(?:join|Path)\([^)\n]*["']episodes["']""")
#: The door itself.
DOOR = {"api/services/private_store.py"}
#: On the list for what the tripwire saw them do with a path another module built; the pattern can't see them.
SEEN_AT_RUN = {
    "api/services/bank_registry.py": "copies and zips a whole memory",
    "api/services/git_service.py": "commits and reads conversations' history",
    "api/services/harness_files.py": "counts a folder's files",
    "api/services/owner_identity.py": "looks for any conversation in a brand-new memory",
}


def _code() -> dict[str, str]:
    out = {}
    for top in ("api", "mcp"):
        for path in (REPO / top).rglob("*.py"):
            rel = path.relative_to(REPO).as_posix()
            if "/tests/" in rel or "/.venv/" in rel:
                continue
            out[rel] = path.read_text(encoding="utf-8")
    return out


CODE = _code()


def test_no_new_file_opens_conversations_itself():
    stray = sorted(rel for rel, text in CODE.items()
                   if rel not in DOOR and rel not in STILL_DIRECT and DIRECT.search(text))
    assert not stray, (f"{stray} name the conversations folder directly: go through private_store "
                       "(folder, path, read_text, names, listing...)")


def test_the_list_only_shrinks():
    gone = sorted(rel for rel in STILL_DIRECT if rel not in CODE)
    assert not gone, f"{gone} no longer exist: take them off private_direct.STILL_DIRECT"
    done = sorted(rel for rel in STILL_DIRECT if rel not in SEEN_AT_RUN and not DIRECT.search(CODE[rel]))
    assert not done, f"{done} no longer open conversations themselves: take them off private_direct.STILL_DIRECT"
    assert set(SEEN_AT_RUN) <= STILL_DIRECT, "a file off the list is off SEEN_AT_RUN too"
