"""Cicada's one file lock (``services/oslock.py``, G187), for the hooks.

A hook is run by path with no venv and loads no backend package (R14), so it cannot reach ``oslock`` by its package
name. This stdlib sibling loads that one file by its path instead: the same code the backend runs, with no second
copy to drift. Inside the backend, where the module is already loaded, the hooks get that same module.

    from hook_lock import oslock
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_LOADED_AS = "api.services.oslock"
_FILE = Path(__file__).resolve().parents[1] / "services" / "oslock.py"


def _load():
    module = sys.modules.get(_LOADED_AS)
    if module is not None:
        return module
    spec = importlib.util.spec_from_file_location("cicada_oslock", _FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


oslock = _load()
