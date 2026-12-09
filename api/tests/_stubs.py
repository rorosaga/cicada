"""Programs the tests fake (G187): a Python file another process can start by its path, on every system.

macOS and Linux start a file whose first line names its interpreter. Windows starts only real programs, so there the
fake is setuptools' own launcher (the ``.exe`` behind every console script) beside ``<name>-script.py``: the launcher
reads that file's first line and runs it with the arguments it was given, as written. A ``.cmd`` would not do: `cmd.exe`
rereads its arguments, and a prompt with a line break never arrives.

    tool = _stubs.program(bindir / "agent", SOURCE)     # SOURCE has no `#!` line; `tool` is what to start or to find
    name = _stubs.NAME                                  # inside SOURCE: the name it was started under
"""
from __future__ import annotations

import platform
import shutil
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"

#: Source text a fake can start with: ``NAME`` is the name it was written under, whatever file the system runs.
NAME = "import os as _os, sys as _sys\nNAME = _os.path.basename(_sys.argv[0]).removesuffix('-script.py').removesuffix('.exe')\n"


def program(path: Path, source: str) -> Path:
    """Write ``source`` (Python, no ``#!`` line) as a program named ``path``; return the file a caller starts or finds
    (``path`` itself, on Windows ``path`` plus ``.exe``)."""
    path = Path(path)
    text = f"#!{sys.executable}\n{source}"
    if not WINDOWS:
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
        return path
    import setuptools

    launcher = Path(setuptools.__file__).parent / ("cli-arm64.exe" if platform.machine() == "ARM64" else "cli-64.exe")
    exe = path.with_name(path.name + ".exe")
    shutil.copyfile(launcher, exe)
    path.with_name(path.name + "-script.py").write_text(text, encoding="utf-8")
    return exe


def remove(path: Path) -> None:
    """Take away what :func:`program` wrote for ``path``."""
    path = Path(path)
    for file in (path, path.with_name(path.name + ".exe"), path.with_name(path.name + "-script.py")):
        file.unlink(missing_ok=True)


def search_path(*folders) -> str:
    """A ``PATH`` of ``folders`` then the system's own, and nothing the machine has installed besides."""
    import os

    system = [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")] if WINDOWS else ["/usr/bin", "/bin"]
    return os.pathsep.join([*(str(f) for f in folders), *system])


def named(path: Path) -> str:
    """The name a fake was written under, from any of its files (``agent``, ``agent.exe``, ``agent-script.py``)."""
    return Path(path).name.removesuffix("-script.py").removesuffix(".exe")


def same(found, expected) -> bool:
    """Whether two paths name one file, as the system compares them: Windows folds case (tool.EXE) and reads
    either slash."""
    import os

    return found is not None and os.path.normcase(os.path.normpath(str(found))) == os.path.normcase(os.path.normpath(str(expected)))


#: Why a test of the Mac and Linux shell tooling (install.sh, install-server.sh, the release and signing scripts, the
#: launchd agent) does not run on Windows: those scripts are not Windows' way in; install.ps1 is (G187).
POSIX_TOOLING = "runs a POSIX shell script of the Mac and Linux install or release; Windows installs with install.ps1"


def posix_tooling() -> None:
    """Skip the calling test on Windows (:data:`POSIX_TOOLING`). Called by a test file's helper that runs such a script,
    so the file's other tests still run there."""
    if WINDOWS:
        import pytest
        pytest.skip(POSIX_TOOLING)


def sh(script) -> list[str]:
    """The argv that runs a ``#!/bin/sh`` script: the script itself, or on Windows Git's ``sh`` with it (the shell
    Claude Code runs a hook's command in there)."""
    return [shutil.which("sh") or "sh", str(script)] if WINDOWS else [str(script)]
