"""A listing of a folder never lacks a file that is there (found 2026-12-22 on a copy: 156 of 4,262 saves missing from one
answer): another thread may forget the cache, or rewrite a file, while a large folder is being parsed."""
from __future__ import annotations

import pytest

from api.services import bank_index, markdown_parser

N = 80


@pytest.fixture
def folder(tmp_path):
    for i in range(N):
        markdown_parser.write(_path(tmp_path, i), {"id": f"ep_{i:03d}", "n": i}, "body\n")
    bank_index.invalidate()
    return tmp_path


def _path(memory, i):
    (memory / "episodes").mkdir(exist_ok=True)
    return memory / "episodes" / f"ep_{i:03d}.md"


def _while_parsing(monkeypatch, at, act):
    """``act`` once, as another thread would, after ``at`` files of the folder were parsed."""
    real, seen = markdown_parser.header, []

    def header(path, **kw):
        out = real(path, **kw)
        seen.append(path)
        if len(seen) == at:
            act(path)
        return out

    monkeypatch.setattr(bank_index.markdown_parser, "header", header)


@pytest.mark.parametrize("forget", [
    lambda m: bank_index.invalidate(m), lambda m: bank_index.invalidate(),
    lambda m: bank_index.forget(m, [f"episodes/ep_{i:03d}.md" for i in range(30)]),
])
def test_a_cache_forgotten_while_a_folder_is_parsed_loses_no_file(folder, monkeypatch, forget):
    _while_parsing(monkeypatch, 50, lambda path: forget(folder))
    assert [f.frontmatter["n"] for f in bank_index.files(folder, "episodes")] == list(range(N))
    assert [f.frontmatter["n"] for f in bank_index.files(folder, "episodes")] == list(range(N))


def test_a_file_rewritten_as_it_is_parsed_is_still_listed_and_then_read_again(folder, monkeypatch):
    _while_parsing(monkeypatch, 50, lambda path: markdown_parser.write(path, {"id": path.stem, "n": -1, "new": "yes"}, "body\n"))
    first = bank_index.files(folder, "episodes")
    assert len(first) == N
    again = bank_index.files(folder, "episodes")
    assert len(again) == N and sum(f.frontmatter.get("new") == "yes" for f in again) == 1


def test_a_file_removed_as_it_is_parsed_is_gone(folder, monkeypatch):
    _while_parsing(monkeypatch, 50, lambda path: path.unlink())
    assert len(bank_index.files(folder, "episodes")) == N - 1
