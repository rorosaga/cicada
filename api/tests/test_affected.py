"""`make test-changed` picks the tests a change can break (`_affected.py`, owner 2026-11-24), by the names that changed."""
from __future__ import annotations

import subprocess
from pathlib import Path

from api.tests import _affected


def _repo(tmp_path: Path) -> Path:
    files = {
        "api/__init__.py": "",
        "api/services/__init__.py": "",
        "api/services/a.py": "def f():\n    return 1\n\n\ndef g():\n    return 2\n\n\ndef uses_f():\n    return f()\n",
        "api/services/b.py": "from api.services import a\n\n\ndef h():\n    return a.f()\n\n\ndef k():\n    return 3\n",
        "api/tests/test_f.py": "from api.services.a import f\n\n\ndef test_f():\n    assert f() == 1\n",
        "api/tests/test_uses_f.py": "from api.services import a\n\n\ndef test_u():\n    assert a.uses_f() == 1\n",
        "api/tests/test_g.py": "from api.services import a\n\n\ndef test_g(monkeypatch):\n"
                               "    monkeypatch.setattr(a, 'g', lambda: 5)\n    assert a.g() == 5\n",
        "api/tests/test_h.py": "from api.services import b\n\n\ndef test_h():\n    assert b.h() == 1\n",
        "api/tests/test_k.py": "from api.services import b\n\n\ndef test_k():\n    assert b.k() == 3\n",
        "api/tests/test_script.py": "SCRIPT = 'scripts/dev/tidy.sh'\n\n\ndef test_s():\n    '''Mentions api/services/a.py in prose only.'''\n",
        "scripts/dev/tidy.sh": "echo hi\n",
    }
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base"]):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)
    return tmp_path


def _select(repo: Path, changed: list[str]):
    _affected._tree.cache_clear()
    return _affected.select(changed, repo=repo, ref="HEAD")


def test_a_changed_function_selects_its_users_and_its_callers_users_never_a_neighbours(tmp_path):
    repo = _repo(tmp_path)
    a = repo / "api/services/a.py"
    a.write_text(a.read_text().replace("return 1", "return 10"))

    chosen = set(_select(repo, ["api/services/a.py"]).pytest)

    # f's own test, the test of a function in a.py that calls f, and the test of b.h, which calls a.f.
    assert chosen == {"test_f.py", "test_uses_f.py", "test_h.py"}


def test_a_monkeypatched_name_counts_as_used_and_a_named_file_selects_its_test(tmp_path):
    repo = _repo(tmp_path)
    a = repo / "api/services/a.py"
    a.write_text(a.read_text().replace("return 2", "return 20"))
    (repo / "scripts/dev/tidy.sh").write_text("echo bye\n")

    chosen = set(_select(repo, ["api/services/a.py", "scripts/dev/tidy.sh"]).pytest)

    # `setattr(a, "g", …)` uses g; the script's path in a string names it; a docstring never names anything.
    assert chosen == {"test_g.py", "test_script.py"}


def test_the_suite_wide_files_select_everything(tmp_path):
    repo = _repo(tmp_path)
    assert _select(repo, ["api/tests/conftest.py"]).everything == "api/tests/conftest.py"


def _commands(monkeypatch, repo: Path, files: dict[str, str], **flags) -> list[list[str]]:
    """The command lines `--run` would start for these test files, without starting them."""
    seen: list[list[str]] = []
    for name, text in files.items():
        (repo / "api/tests").mkdir(parents=True, exist_ok=True)
        (repo / "api/tests" / name).write_text(text)
    monkeypatch.setattr(_affected.subprocess, "run",
                        lambda cmd, **kw: seen.append(cmd) or subprocess.CompletedProcess(cmd, 0))
    sel = _affected.Selection(pytest={name: "changed" for name in files})
    assert _affected.run(sel, repo=repo, **{"slow": False, **flags}) == 0
    # From "-m pytest" on: what comes before is `nice` and whichever interpreter runs the suite.
    assert all(c[:3] == ["nice", "-n", "10"] for c in seen)
    return [c[c.index("pytest") + 1:] for c in seen]


PLAIN = "def test_a():\n    pass\n"
TIMED = "import pytest\npytestmark = pytest.mark.bench\n" + PLAIN
TAIL = ["-q", "-p", "no:cacheprovider"]


def test_run_gives_every_test_a_timeout_and_no_more_processes_than_files(tmp_path, monkeypatch):
    one = _commands(monkeypatch, tmp_path / "one", {"test_a.py": PLAIN})
    assert one == [["-m", "not bench and not slow", "--timeout=300", *TAIL, "api/tests/test_a.py"]]

    two = _commands(monkeypatch, tmp_path / "two", {f"test_{i}.py": PLAIN for i in range(2)})
    nine = _commands(monkeypatch, tmp_path / "nine", {f"test_{i}.py": PLAIN for i in range(9)}, slow=True)
    assert two[0][:5] == ["-m", "not bench and not slow", "-n", "2", "--timeout=300"]
    assert nine[0][:5] == ["-m", "not bench", "-n", "4", "--timeout=300"]


def test_run_leaves_bench_out_until_asked_then_runs_it_alone_and_one_at_a_time(tmp_path, monkeypatch):
    files = {"test_a.py": PLAIN, "test_timed.py": TIMED}
    assert len(_commands(monkeypatch, tmp_path / "without", files)) == 1

    main, timed = _commands(monkeypatch, tmp_path / "with", files, bench=True)
    assert main[:2] == ["-m", "not bench and not slow"]
    assert timed == ["-m", "bench", "--timeout=900", *TAIL, "api/tests/test_timed.py"]


def test_a_change_to_a_split_area_doc_picks_the_test_that_reads_them_all(tmp_path):
    repo = _repo(tmp_path)
    (repo / "api/tests/test_name_guard.py").write_text("def test_corpus():\n    pass\n")

    for doc in ("docs/architecture/storage/a-topic-file.md", "docs/architecture/rails.md", "CLAUDE.md"):
        assert "test_name_guard.py" in _select(repo, [doc]).pytest, doc
    assert "test_name_guard.py" not in _select(repo, ["docs/goals/notes.md"]).pytest
