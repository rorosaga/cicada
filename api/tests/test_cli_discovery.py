"""The backend runs under launchd with a bare PATH; vendor CLIs must still be found."""
from __future__ import annotations

from api.services.connections import base
from api.tests import _stubs


def _fake_cli(dirpath, name="claude"):
    dirpath.mkdir(parents=True, exist_ok=True)
    return _stubs.program(dirpath / name, "print('{\"loggedIn\": true}')\n")   # an .exe on Windows (G187)


def _home(monkeypatch, home) -> None:
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))   # where `~` is on Windows (G187)


def test_resolve_binary_falls_back_to_local_bin_when_path_is_bare(tmp_path, monkeypatch):
    _home(monkeypatch, tmp_path)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.delenv("CICADA_CLAUDE_CLI", raising=False)
    assert base.resolve_binary("claude") is None
    p = _fake_cli(tmp_path / ".local" / "bin")
    assert _stubs.same(base.resolve_binary("claude"), p)   # Windows may spell `~/.local/bin` with either slash


def test_env_override_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    p = _fake_cli(tmp_path / "elsewhere", "claude")
    monkeypatch.setenv("CICADA_CLAUDE_CLI", str(p))
    assert base.resolve_binary("claude") == str(p)


def test_argv_head_is_replaced_by_the_resolved_path(tmp_path, monkeypatch):
    # The real runner is guarded by conftest (no test may spawn `claude`), so
    # pin the seam the runner uses instead: argv[0] becomes the absolute path.
    _home(monkeypatch, tmp_path)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.delenv("CICADA_CLAUDE_CLI", raising=False)
    p = _fake_cli(tmp_path / ".local" / "bin")
    head, *rest = base._resolve_argv(["claude", "auth", "status", "--json"])
    assert _stubs.same(head, p) and rest == ["auth", "status", "--json"]


def test_missing_binary_resolves_to_none(tmp_path, monkeypatch):
    _home(monkeypatch, tmp_path)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    assert base._resolve_argv(["definitely-not-a-cli-xyz"]) is None
    assert base.resolve_binary("/nowhere/at/all/claude") is None
