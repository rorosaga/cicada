"""G281 stage 2, slice 2: every name Cicada makes in ``$CICADA_HOME`` is in one of ``home_areas``' lists, and a private
one is reached only through ``private_store`` (or by a file on ``private_direct_home.HOME_STILL_DIRECT``, which only
shrinks). The tripwire (conftest) catches what a test runs; this catches the names no test makes."""
from __future__ import annotations

import re
from pathlib import Path

from api.services import home_areas
from api.services.private_direct_home import HOME_STILL_DIRECT

REPO = Path(__file__).resolve().parents[2]
#: The list's length on the day it was made (17 Dec: 182; 169 after the queues). Lower it in the PR that moves files; never raise it.
CEILING = 169
#: A path built in the home folder: ``cicada_home() / "x"``, ``home / "x"``, ``_home() / "x"``. ``Path.home()`` is the
#: person's own home, not Cicada's, and so is a ``home`` that names ``.claude`` or ``Library``: Cicada's names are
#: lower case.
BUILT = re.compile(r"""(?:cicada_home\([^()\n]*\)|(?<![.\w])home\(\)|(?<![.\w])_home\([^()\n]*\)|(?<![.\w])home\b"""
                   r"""|(?<![.\w])home_dir\b)\s*/\s*f?["']([a-z][^"'/{}]*)""")
#: The door, and the modules that only name a key or a plain file.
DOOR = {"api/services/private_store.py", "api/services/home_areas.py", "api/services/private_direct_home.py"}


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


def test_every_name_made_in_cicadas_folder_is_in_one_list():
    unknown = sorted({f"{m.group(1)} ({rel})" for rel, text in CODE.items() for m in BUILT.finditer(text)
                      if home_areas.kind(m.group(1)) is None})
    assert not unknown, (f"{unknown}: say what each holds in home_areas (PRIVATE, PLAIN with its reason, KEYS or "
                         "OUTSIDE) before Cicada makes it")


def test_no_new_file_reaches_a_private_name_itself():
    stray = sorted(rel for rel, text in CODE.items()
                   if rel not in DOOR and rel not in HOME_STILL_DIRECT
                   and any(home_areas.kind(m.group(1)) == "private" for m in BUILT.finditer(text)))
    assert not stray, (f"{stray} build a path to a private file in Cicada's folder: use private_store.home(...) and "
                       "read and write it through private_store")


def test_the_home_list_only_shrinks():
    gone = sorted(rel for rel in HOME_STILL_DIRECT if rel not in CODE)
    assert not gone, f"{gone} no longer exist: take them off private_direct_home.HOME_STILL_DIRECT"
    assert len(HOME_STILL_DIRECT) <= CEILING, "HOME_STILL_DIRECT grew: move the new file through private_store"


def test_the_lists_do_not_overlap_and_every_reason_is_given():
    tables = (home_areas.PRIVATE, home_areas.PLAIN, home_areas.KEYS, home_areas.OUTSIDE)
    seen: dict[str, int] = {}
    for i, table in enumerate(tables):
        for name, why in table.items():
            assert name not in seen, f"{name} is in two lists"
            assert why.strip(), f"{name} has no reason"
            seen[name] = i
