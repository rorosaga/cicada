"""install.ps1, Windows' installer for a source checkout (G187).

On every system: its hook command is the one the backend builds (``runtime_layout.hook_command``), so the wiring reads
an install.ps1 install as current, never as stale. On Windows: it runs for real against a scratch home and leaves the
hooks, the launchers and a memory repository there, twice with the same result.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from api.services import agent_wiring, runtime_layout
from api.tests import _stubs

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "install.ps1"


def _hook_format() -> str:
    match = re.search(r"function Hook-Command\(\[string\]\$kind, \[string\]\$harness\) \{ '([^']+)' -f \$Py, \$Repo, \$kind, \$harness \}",
                      SCRIPT.read_text(encoding="utf-8"))
    assert match, "install.ps1 builds its hook command in Hook-Command"
    return match.group(1)


@pytest.mark.parametrize("kind", ["capture", "recall"])
def test_its_hook_command_is_the_backends_own(kind):
    py, repo = r"C:\Users\example-person\code\cicada\api\.venv\Scripts\python.exe", Path(r"C:\Users\example-person\code\cicada")
    expected = runtime_layout.hook_command(kind, py, repo, "claude-code", environ={})
    assert _hook_format().format(py, repo, kind, "claude-code") == expected


def test_it_binds_the_backend_to_this_computer_only():
    text = SCRIPT.read_text(encoding="utf-8")
    assert "--host 127.0.0.1" in text and "0.0.0.0" not in text, "headless: home binds 127.0.0.1, never a public port"


def _powershell() -> str | None:
    return shutil.which("pwsh") or shutil.which("powershell")


@pytest.mark.skipif(not _stubs.WINDOWS, reason="runs PowerShell on Windows")
def test_it_installs_into_a_scratch_home_and_again_changes_nothing(tmp_path):
    home = tmp_path / "home"
    env = {**os.environ, "USERPROFILE": str(home), "CICADA_HOME": str(home / ".cicada"),
           "CICADA_MEMORY_PATH": str(home / "cicada" / "memory"), "CICADA_REPO": str(ROOT),
           "CICADA_ENV_FILE": str(tmp_path / "api.env"), "CLAUDE_CLI": "no-such-claude",
           "CLAUDE_SETTINGS": str(home / ".claude" / "settings.json"), "CODEX_HOOKS": str(home / ".codex" / "hooks.json")}
    env["PATH"] = os.pathsep.join(p for p in env["PATH"].split(os.pathsep) if "codex" not in p.lower())

    def run():
        done = subprocess.run([_powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), "-NoService"],
                              env=env, capture_output=True, text=True, encoding="utf-8", timeout=240)
        assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
        return done

    run()
    settings = home / ".claude" / "settings.json"
    hooks = json.loads(settings.read_text(encoding="utf-8"))["hooks"]
    py = agent_wiring.venv_python(ROOT)
    assert py.endswith("python.exe")
    for event, kind in (("Stop", "capture"), ("PreCompact", "capture"), ("SessionEnd", "capture"),
                        ("SessionStart", "recall"), ("UserPromptSubmit", "recall")):
        commands = [h["command"] for entry in hooks[event] for h in entry["hooks"]]
        assert commands == [runtime_layout.hook_command(kind, py, ROOT, "claude-code", environ={})], event
    assert [e["matcher"] for e in hooks["PostToolUse"]] == ["Edit|Write|MultiEdit|NotebookEdit"]
    for name in ("cicada", "cicada-mcp", "cicada-hook", "cicada-backend"):
        assert (home / ".cicada" / "bin" / f"{name}.cmd").is_file(), name
    assert (home / "cicada" / "memory" / ".git").is_dir()
    assert "CICADA_MEMORY_PATH=" in (tmp_path / "api.env").read_text(encoding="utf-8")

    before = {p: p.read_bytes() for p in (settings, tmp_path / "api.env", *sorted((home / ".cicada" / "bin").iterdir()))}
    run()
    assert {p: p.read_bytes() for p in before} == before, "a second run changes nothing"
