"""G252 slice 2: clones in Cicada's own folder — shallow, capped, cleaned up, the token never in an argument or config.

Real git against a local repository standing in for github.com (``CLONE_BASE``, file protocol allowed only here).
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import time
from pathlib import Path

import pytest

from api.services import github_access, github_clones, mcp_tools
from api.services.connectors import github, tier2

TOKEN = "placeholder-token-0123456789abcdef"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull}).stdout.strip()


@pytest.fixture
def origin(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    for name in github.SECRET_NAMES:
        monkeypatch.delenv(name, raising=False)
    src = tmp_path / "github" / "bob-example" / "alpha-project"
    src.mkdir(parents=True)
    _git(src, "init", "-q", "-b", "main")
    _git(src, "config", "user.email", "t@example.com")
    _git(src, "config", "user.name", "t")
    (src / "README.md").write_text("# alpha\n")
    _git(src, "add", "-A")
    _git(src, "commit", "-q", "-m", "one")
    bare = tmp_path / "github" / "bob-example" / "alpha-project.git"
    _git(tmp_path, "clone", "-q", "--bare", str(src), str(bare))
    monkeypatch.setattr(github_clones, "CLONE_BASE", f"file://{tmp_path / 'github'}/")
    monkeypatch.setattr(github_clones, "PROTOCOLS", "file")
    (tmp_path / "bank").mkdir()
    yield {"src": src, "bare": bare, "tmp": tmp_path}
    for name in github.SECRET_NAMES:
        os.environ.pop(name, None)


def test_a_clone_is_shallow_in_cicadas_folder_with_no_token_in_its_config(origin):
    made = github_clones.clone("bob-example/alpha-project", ref=None, token=TOKEN, reported_kb=10)
    assert made.fresh and made.path == github_clones.root() / "bob-example__alpha-project"
    assert (made.path / "README.md").read_text() == "# alpha\n"
    assert _git(made.path, "rev-parse", "--is-shallow-repository") == "true"
    config = (made.path / ".git" / "config").read_text()
    assert TOKEN not in config and "extraheader" not in config.lower()
    assert _git(made.path, "status", "--porcelain") == ""          # the marker lives inside .git


def test_the_token_rides_the_environment_only(origin):
    env = github_clones.git_env(TOKEN)
    assert TOKEN not in " ".join(env.get(k, "") for k in env if not k.startswith("GIT_CONFIG_VALUE_"))
    assert env["GIT_CONFIG_GLOBAL"] == os.devnull and env["GIT_TERMINAL_PROMPT"] == "0"
    assert "ANTHROPIC_API_KEY" not in env and "CICADA_HOME" not in env


def test_a_second_clone_refreshes_to_the_new_commit(origin):
    first = github_clones.clone("bob-example/alpha-project", ref=None, token="", reported_kb=10)
    (origin["src"] / "NEW.md").write_text("new\n")
    _git(origin["src"], "add", "-A")
    _git(origin["src"], "commit", "-q", "-m", "two")
    _git(origin["src"], "push", "-q", str(origin["bare"]), "main")
    again = github_clones.clone("bob-example/alpha-project", ref=None, token="", reported_kb=10)
    assert not again.fresh and again.commit != first.commit and (again.path / "NEW.md").exists()


def test_too_large_is_refused_before_and_after(origin, monkeypatch):
    with pytest.raises(github_clones.CloneError) as err:
        github_clones.clone("bob-example/alpha-project", ref=None, token="", reported_kb=10 ** 7)
    assert err.value.outcome == "too_large" and not github_clones.root().exists()
    monkeypatch.setattr(github_clones, "CLONE_CAP_MB", 0)
    with pytest.raises(github_clones.CloneError):
        github_clones.clone("bob-example/alpha-project", ref=None, token="", reported_kb=None)
    assert not (github_clones.root() / "bob-example__alpha-project").exists()


def test_idle_and_over_cap_clones_are_removed_and_strangers_kept(origin, monkeypatch):
    made = github_clones.clone("bob-example/alpha-project", ref=None, token="", reported_kb=10)
    stranger = github_clones.root() / "mine"
    stranger.mkdir()
    later = time.time() + (github_clones.IDLE_DAYS + 1) * 86400
    assert github_clones.tidy(now=later) == ["bob-example/alpha-project"]
    assert not made.path.exists() and stranger.exists()
    github_clones.clone("bob-example/alpha-project", ref=None, token="", reported_kb=10)
    monkeypatch.setattr(github_clones, "TOTAL_CAP_MB", 0)
    assert github_clones.tidy() == ["bob-example/alpha-project"]


def test_a_missing_repository_says_so(origin):
    with pytest.raises(github_clones.CloneError) as err:
        github_clones.clone("bob-example/nothing-here", ref=None, token="", reported_kb=None)
    assert err.value.outcome in ("not_found", "failed")
    assert not any(github_clones.root().iterdir())


def test_a_symlink_or_strangers_folder_is_never_cloned_over(origin):
    github_clones.root().mkdir(parents=True)
    (github_clones.root() / "bob-example__alpha-project").mkdir()
    (github_clones.root() / "bob-example__alpha-project" / "mine.txt").write_text("x")
    with pytest.raises(github_clones.CloneError):
        github_clones.clone("bob-example/alpha-project", ref=None, token="", reported_kb=10)
    assert (github_clones.root() / "bob-example__alpha-project" / "mine.txt").exists()
    assert not github_clones.remove(github_clones.root() / "bob-example__alpha-project")


def test_the_tool_clones_and_logs(origin, monkeypatch):
    async def fake(method, url, *, headers, params=None, json=None):
        assert method == "GET" and url == github.API_BASE + "repos/bob-example/alpha-project"
        return tier2.Response(200, {"size": 10, "default_branch": "main"}, {})

    monkeypatch.setattr(github, "TRANSPORT", fake)
    ctx = mcp_tools.ToolContext(memory_path=lambda: origin["tmp"] / "bank", session_id="s-3", harness="claude-code")
    reply = mcp_tools.github(ctx, "clone", "bob-example/alpha-project", ref="main")
    assert str(github_clones.root() / "bob-example__alpha-project") in reply and reply.code is None
    [entry] = github_access.read_log()
    assert entry["op"] == "clone" and entry["target"] == "main" and entry["outcome"] == "read"


def test_a_client_computer_never_clones(monkeypatch):
    from _stdio_server import stdio_server

    from api.services import runtime_layout

    server = stdio_server()
    monkeypatch.setattr(runtime_layout, "is_client", lambda *a, **k: True)
    monkeypatch.setattr(server, "_client_tool", lambda *a, **k: pytest.fail("sent to the home"))
    reply = server.handle_tool("cicada_github", {"op": "clone", "repo": "o/r"})
    assert reply.code == "refused"


def test_the_routes_list_and_remove_clones(origin):
    from fastapi.testclient import TestClient

    from api.main import app

    github_clones.clone("bob-example/alpha-project", ref=None, token="", reported_kb=10)
    github_access.log_access(op="clone", repo="bob-example/alpha-project", outcome="read", harness="claude-code")
    client = TestClient(app)
    body = client.get("/sources/github/access").json()
    assert [c["repo"] for c in body["clones"]] == ["bob-example/alpha-project"]
    assert body["clones"][0]["sizeBytes"] > 0 and body["idleDays"] == github_clones.IDLE_DAYS
    assert body["entries"][0]["harness"] == "claude-code"
    assert client.delete("/sources/github/clones").json() == {"removed": ["bob-example/alpha-project"]}
    assert github_clones.clones() == []
