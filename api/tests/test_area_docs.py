"""The area docs stay short enough to read, and their indexes and anchors resolve (G287, 2026-12-21).

An area doc under ``docs/architecture/`` is an index over topic files in a folder of the same name. An agent told to
read "the area's doc" reads the index and the topic it is touching, so each of those has a size limit. An area not yet
split is named in ``NOT_YET_SPLIT``; the list only gets shorter.
"""
from __future__ import annotations

import re
from pathlib import Path

ARCH = Path(__file__).resolve().parents[2] / "docs" / "architecture"
ROOT = ARCH.parents[1]
LIMIT = 60 * 1024
NOT_YET_SPLIT = {"api.md", "app.md", "capture-and-sleep.md", "features.md", "mcp.md", "network.md", "storage.md"}
# rails.md is not an area doc (test_claude_md_size.py holds it); history.md files are dated records, not read whole.
EXEMPT = NOT_YET_SPLIT | {"rails.md", "history.md"}


def test_every_doc_a_worker_reads_stays_under_the_limit():
    over = {str(p.relative_to(ARCH)): p.stat().st_size for p in ARCH.rglob("*.md")
            if p.name not in EXEMPT and p.stat().st_size > LIMIT}
    assert over == {}, f"over {LIMIT:,} bytes: {over}. Move part of it into another topic file, listed in the index."


def test_a_split_area_is_no_longer_named_as_unsplit():
    split = {f"{p.name}.md" for p in ARCH.iterdir() if p.is_dir()}
    assert split & NOT_YET_SPLIT == set()


def test_every_topic_file_is_listed_in_its_index():
    for folder in (p for p in ARCH.iterdir() if p.is_dir()):
        index = (ARCH / f"{folder.name}.md").read_text(encoding="utf-8")
        unlisted = [p.name for p in folder.glob("*.md") if f"]({folder.name}/{p.name})" not in index]
        assert unlisted == [], f"{folder.name}.md does not list {unlisted}"


def _anchors(path: Path) -> set[str]:
    found, seen, fence = set(), {}, False
    for line in path.read_text(encoding="utf-8").split("\n"):
        if re.match(r"\s*```[^`]*$", line):  # a fence, not backticks quoted in wrapped prose
            fence = not fence
            continue
        found.update(re.findall(r'<a id="([^"]+)"', line))
        if not fence and re.match(r"#{1,6} ", line):
            text = re.sub(r"\]\([^()\s]+\)", "]", re.sub(r"^#+\s*", "", line)).replace("`", "").replace("*", "")
            slug = re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")
            n = seen.get(slug, 0)
            seen[slug] = n + 1
            found.add(f"{slug}-{n}" if n else slug)
    return found


def test_every_link_to_or_from_an_area_doc_resolves():
    """Links inside docs/architecture, and links into it from the repo's other markdown."""
    sources = [*ARCH.rglob("*.md"), *ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md")]
    broken = []
    for source in set(sources):
        text = re.sub(r"(?s)```.*?```|`[^`\n]*`", "", source.read_text(encoding="utf-8"))
        for target in re.findall(r"\]\(([^()\s]+)\)", text):
            if re.match(r"[a-z]+:", target) or not re.search(r"[./#]", target):  # a URL, or prose about "[text](link)"
                continue
            rel, _, anchor = target.partition("#")
            dest = (source.parent / rel).resolve() if rel else source
            if not (ARCH in source.parents or ARCH in dest.parents):
                continue
            if not dest.exists() or (anchor and dest.suffix == ".md" and anchor not in _anchors(dest)):
                broken.append(f"{source.relative_to(ROOT)} -> {target}")
    assert sorted(broken) == []
