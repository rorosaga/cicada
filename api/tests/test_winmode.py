"""`winmode` (G187): on Windows a Cicada process writes the bytes macOS and Linux write: UTF-8, LF, binary descriptors."""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from api.services import winmode

ROOT = Path(__file__).resolve().parents[2]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="what Windows itself does with a file")


@pytest.mark.parametrize("mode, encoding, newline, utf8_mode, expected", [
    ("w", None, None, False, ("utf-8", "\n")),
    ("a", None, None, False, ("utf-8", "\n")),
    ("x", "utf-8", None, False, ("utf-8", "\n")),
    ("r+", None, None, False, ("utf-8", "\n")),
    ("r", None, None, False, ("utf-8", None)),          # a read keeps universal newlines
    ("w", None, None, True, (None, "\n")),              # UTF-8 mode already decides the encoding
    ("w", "locale", None, False, ("utf-8", "\n")),      # what pathlib passes when its caller named none
    ("r", "locale", None, False, ("utf-8", None)),
    ("w", "latin-1", "\r\n", False, ("latin-1", "\r\n")),   # whatever the caller named is kept
    ("w", None, "", False, ("utf-8", "")),
    ("wb", None, None, False, (None, None)),            # bytes are never touched
    ("rb", None, None, False, (None, None)),
])
def test_what_an_open_call_gets(mode, encoding, newline, utf8_mode, expected):
    assert winmode.text_defaults(mode, encoding, newline, utf8_mode) == expected


def test_a_descriptor_is_binary_unless_text_is_asked_for():
    binary, text = 0x8000, 0x4000
    assert winmode.binary_flags(0x1, binary, text) == 0x1 | binary
    assert winmode.binary_flags(0x1 | text, binary, text) == 0x1 | text


def test_children_start_in_utf8_mode_and_a_set_value_is_kept():
    env: dict[str, str] = {}
    winmode.child_environment(env)
    assert env == {"PYTHONUTF8": "1"}
    env = {"PYTHONUTF8": "0"}
    winmode.child_environment(env)
    assert env == {"PYTHONUTF8": "0"}


def test_nothing_is_installed_off_windows():
    if sys.platform != "win32":
        import builtins
        import io

        assert winmode.install() is False
        assert builtins.open is io.open and "os_open" not in getattr(os.open, "__name__", "")


TEXT = "línea uno — “quoted”\nline two\n"


@windows_only
def test_every_way_of_writing_text_gives_the_same_bytes_as_posix(tmp_path):
    want = TEXT.encode("utf-8")
    (tmp_path / "a").write_text(TEXT)
    with open(tmp_path / "b", "w") as f:
        f.write(TEXT)
    with (tmp_path / "c").open("a") as f:
        f.write(TEXT)
    fd = os.open(tmp_path / "d", os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        os.write(fd, want)
    finally:
        os.close(fd)
    with os.fdopen(os.open(tmp_path / "e", os.O_WRONLY | os.O_CREAT, 0o600), "w") as f:
        f.write(TEXT)
    import tempfile

    with tempfile.NamedTemporaryFile("w", dir=tmp_path, delete=False) as f:
        f.write(TEXT)
        named = f.name
    with open(tmp_path / "g", "w") as f:
        json.dump({"k": TEXT}, f, ensure_ascii=False)
    for name in ("a", "b", "c", "d", "e", Path(named).name):
        assert (tmp_path / name).read_bytes() == want, name
    assert b"\r" not in (tmp_path / "g").read_bytes()
    assert (tmp_path / "a").read_text() == TEXT


@windows_only
def test_a_caller_that_names_its_line_end_keeps_it(tmp_path):
    (tmp_path / "crlf").write_text("a\nb\n", newline="\r\n")
    assert (tmp_path / "crlf").read_bytes() == b"a\r\nb\r\n"
    assert (tmp_path / "crlf").read_text() == "a\nb\n"      # and a read still folds it


@windows_only
def test_a_child_python_reads_and_prints_utf8():
    out = subprocess.run([sys.executable, "-c", "import sys; print(sys.flags.utf8_mode, sys.stdout.encoding)"],
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout.split()
    assert out == ["1", "utf-8"]


@windows_only
def test_a_hook_run_by_path_is_set_up_without_the_backend_package(tmp_path):
    """A hook loads no `api` module. Its sibling `hook_os` installs the same file by path."""
    script = (
        "import sys\n"
        f"sys.path.insert(0, {str(ROOT / 'api' / 'hooks')!r})\n"
        "import hook_os\n"
        "from pathlib import Path\n"
        "Path(sys.argv[1]).write_text('é\\n')\n"
        "print('api' in sys.modules, sys.stdout.encoding)\n"
    )
    env = {k: v for k, v in os.environ.items() if k != "PYTHONUTF8"}
    out = subprocess.run([sys.executable, "-c", script, str(tmp_path / "f")], capture_output=True, text=True,
                         encoding="utf-8", check=True, env=env, cwd=tmp_path).stdout.split()
    assert out == ["False", "utf-8"]
    assert (tmp_path / "f").read_bytes() == "é\n".encode("utf-8")


def _python_files() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "api/*.py", "mcp/*.py", "scripts/*.py"], cwd=ROOT, capture_output=True,
                         text=True, encoding="utf-8", check=True).stdout.split()
    return [ROOT / n for n in out if "/tests/" not in n and "/vendor/" not in n and (ROOT / n).is_file()]


_SPAWNS = {"run", "Popen", "check_output", "check_call"}


def _text_pipes_without_an_encoding(path: Path) -> list[int]:
    lines = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _SPAWNS
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess"):
            continue
        names = {k.arg for k in node.keywords}
        if names & {"text", "universal_newlines"} and "encoding" not in names:
            lines.append(node.lineno)
    return lines


def test_every_text_pipe_to_a_child_names_its_encoding():
    """`text=True` alone decodes a child's output as the system's code page on Windows: git prints UTF-8, and a name
    with an accent in it came back wrong or raised. `winmode` cannot reach a pipe, so each one says `encoding=`."""
    hits = [f"{p.relative_to(ROOT).as_posix()}:{n}" for p in _python_files() for n in _text_pipes_without_an_encoding(p)]
    assert not hits, 'add encoding="utf-8" beside text=True (G187):\n' + "\n".join(hits)


def test_a_banks_repo_is_told_to_keep_its_bytes_once_and_only_on_windows(tmp_path):
    from api.services import git_service

    repo = tmp_path / "bank"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    gitdir = str(repo / ".git")
    assert git_service.keep_bank_bytes(gitdir, windows=False) is False
    assert git_service.keep_bank_bytes(gitdir, windows=True) is True
    assert git_service.keep_bank_bytes(gitdir, windows=True) is False      # once per process
    read = subprocess.run(["git", "-C", str(repo), "config", "--local", "--get-regexp", "^core\\.(autocrlf|longpaths)$"],
                          capture_output=True, text=True, encoding="utf-8", check=True).stdout.split()
    assert read == ["core.autocrlf", "false", "core.longpaths", "true"]


@windows_only
def test_a_checkout_gives_a_page_back_byte_for_byte_whatever_the_persons_git_says(tmp_path, monkeypatch):
    """The person's global git config says `autocrlf=true` (Git for Windows' own default). A page Cicada committed and
    then checked out again must still end its lines with LF."""
    from api.services import git_service

    person = tmp_path / "gitconfig"
    person.write_text("[core]\n\tautocrlf = true\n[user]\n\tname = T\n\temail = t@example.invalid\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(person))
    bank = tmp_path / "memory"
    (bank / "entities").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(bank)], check=True)
    page = bank / "entities" / "alpha-project.md"
    page.write_text("# Alpha project\n\nOne line.\nAnother.\n")
    want = page.read_bytes()
    assert b"\r" not in want
    git_service.commit_paths_sync(bank, "a page", ["entities/alpha-project.md"])
    page.unlink()
    subprocess.run(["git", "-C", str(bank), "checkout", "--", "entities/alpha-project.md"], check=True)
    assert page.read_bytes() == want
