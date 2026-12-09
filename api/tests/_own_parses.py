"""Count the header parses of ONE test's own files.

``bank_index.parse_count`` is the process's: another test's thread reading its own bank (a warm-up, a Sleep tail's name
index) counts there too, and failed a "nothing was parsed again" assertion (dev CI, 2026-12-06).
"""
from __future__ import annotations

import os
from pathlib import Path

from api.services import markdown_parser


def own_parses(folder: Path, monkeypatch) -> list[str]:
    """A list that gains a file's name each time the header of a file under ``folder`` is parsed, from this call on."""
    root = os.path.realpath(folder) + os.sep
    parsed: list[str] = []
    header = markdown_parser.header

    def counted(path, **kwargs):
        if os.path.realpath(path).startswith(root):
            parsed.append(Path(path).name)
        return header(path, **kwargs)

    monkeypatch.setattr(markdown_parser, "header", counted)
    return parsed
