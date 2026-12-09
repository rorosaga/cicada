"""G181, G182 — the headless bundle's installer and the downloads workflow, read and run on fakes.

The real install runs on clean machines in CI (`.github/workflows/downloads.yml`: Linux distributions under systemd
through scripts/dev/test-headless-bundle.sh, and a macOS runner). Here: what it refuses before it touches anything,
and the workflow's promise that it publishes nothing.
"""
from __future__ import annotations

import os
import platform
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "scripts" / "release" / "headless-install.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "downloads.yml"
#: The headless bundle is for macOS and Linux (launchd, systemd); its installer is a POSIX shell script (G187).
runs_the_installer = pytest.mark.skipif(os.name == "nt", reason="the headless bundle installs on macOS and Linux only")


def _bundle(tmp_path: Path, suffix: str) -> Path:
    """A fake unpacked bundle: the installer's own checks only look at its shape."""
    b = tmp_path / f"cicada-headless-0.0.1-{suffix}"
    (b / "python" / "bin").mkdir(parents=True)
    py = b / "python" / "bin" / "python3.12"
    py.write_text("#!/bin/sh\nexit 0\n")
    py.chmod(0o755)
    (b / "app").mkdir()
    (b / "app" / "install.sh").write_text("#!/bin/sh\nexit 0\n")
    (b / "VERSION").write_text("0.0.1\n")
    (b / "install").write_bytes(INSTALLER.read_bytes())
    (b / "install").chmod(0o755)
    return b


def _run(bundle: Path, tmp_path: Path, *args: str, dest: Path | None = None):
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path / "home"), "LANG": "C",
           "CICADA_DIR": str(dest or tmp_path / "home" / ".local" / "share" / "cicada-headless")}
    (tmp_path / "home").mkdir(exist_ok=True)
    return subprocess.run([str(bundle / "install"), *args], env=env, capture_output=True, text=True, timeout=30)


def _other_platform() -> str:
    return "linux-arm64" if platform.system() == "Darwin" else "macos-arm64"


@runs_the_installer
def test_a_bundle_for_another_machine_is_refused_and_nothing_is_written(tmp_path):
    b = _bundle(tmp_path, _other_platform())
    r = _run(b, tmp_path)
    assert r.returncode == 2, r.stderr
    assert "This bundle is for" in r.stderr and "Download the one for" in r.stderr
    assert not (tmp_path / "home" / ".local").exists()


@runs_the_installer
def test_a_folder_that_is_not_a_headless_install_is_left_alone(tmp_path):
    here = "macos-arm64" if platform.system() == "Darwin" else f"linux-{'arm64' if platform.machine() in ('aarch64', 'arm64') else 'x86_64'}"
    b = _bundle(tmp_path, here)
    dest = tmp_path / "someone-elses"
    dest.mkdir()
    (dest / "keep.txt").write_text("mine")
    r = _run(b, tmp_path, dest=dest)
    if platform.system() == "Linux" and r.returncode == 2 and "systemd" in r.stderr:
        return  # a CI container with no user manager stops earlier, also before writing anything
    assert r.returncode == 2, r.stderr
    assert "isn't a headless install" in r.stderr
    assert sorted(p.name for p in dest.iterdir()) == ["keep.txt"]


@runs_the_installer
def test_uninstall_needs_an_install(tmp_path):
    b = _bundle(tmp_path, _other_platform())
    r = _run(b, tmp_path, "--uninstall")
    assert r.returncode != 0 and "No headless install" in r.stderr


def test_the_downloads_workflow_never_publishes():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "contents: write" not in text and "contents: read" in text
    for publishing in ("gh release", "publish.sh", "softprops/action-gh-release", "git tag", "git push"):
        assert publishing not in text, publishing
    on = text.split("\njobs:", 1)[0]
    assert "workflow_dispatch" in on and "ci/downloads-dry-run" in on
    assert "tags:" not in on and '"main"' not in on


def test_install_sh_needs_no_uv_when_the_environment_is_already_there():
    """A bundle brings its own api/.venv; uv is only for a checkout that still has to make one."""
    text = (ROOT / "install.sh").read_text(encoding="utf-8")
    pre = text.split("# --- 1. Preflight", 1)[1].split("# --- 2.", 1)[0]
    assert 'elif [ -x "$VENV_PY" ]; then' in pre
