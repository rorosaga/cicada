"""The modules every Cicada process shares about the system it runs on, for the hooks (G187).

A hook is run by path with no venv and loads no backend package (R14), so it cannot reach these by their package
names. This stdlib sibling loads the files by path instead: the same code the backend runs, no second copy to
drift. Inside the backend, where they are already loaded, the hooks get those same modules.

* ``oslock`` (``services/oslock.py``): Cicada's one file lock.
* ``osfiles`` (``services/osfiles.py``): an open that follows no link.
* ``osproc`` (``services/osproc.py``): process groups, a tree's kill, whether a pid runs.
* ``winmode`` (``services/winmode.py``): on Windows, UTF-8 and LF for every file this process writes. Installed here,
  on import, so a hook that imports this module is set up before it reads or prints anything.

    from hook_os import oslock
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_SERVICES = Path(__file__).resolve().parents[1] / "services"


def _load(name: str):
    module = sys.modules.get(f"api.services.{name}")
    if module is not None:
        return module
    alias = f"cicada_{name}"
    module = sys.modules.get(alias)
    if module is None:
        spec = importlib.util.spec_from_file_location(alias, _SERVICES / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[alias] = module
        spec.loader.exec_module(module)
    return module


oslock = _load("oslock")
winmode = _load("winmode")
osproc = _load("osproc")
osfiles = _load("osfiles")
winmode.install()
