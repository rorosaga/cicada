"""G268 — sponsors who agreed to be named: one file holds the names, in one format, and the README says the same."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("sponsors", ROOT / "scripts" / "sponsors.py")
sponsors = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sponsors)

EMPTY = f"# Cicada\n\n{sponsors.START}{sponsors.END}\n## License\n"


def test_the_file_is_well_formed_and_the_readme_agrees_with_it():
    named = sponsors.parse(sponsors.NAMES.read_text(encoding="utf-8"))
    readme = sponsors.README.read_text(encoding="utf-8")
    assert sponsors.rendered(readme, named) == readme, "run `python3 scripts/sponsors.py` and commit README.md with it"


def test_each_place_shows_only_who_agreed_to_it():
    named = sponsors.parse("# a comment\n\nada-example app readme\nBen-example app\ncy-example readme\n")
    assert named == [("ada-example", {"app", "readme"}), ("Ben-example", {"app"}), ("cy-example", {"readme"})]
    readme = sponsors.rendered(EMPTY, named)
    assert "## Sponsors" in readme and "[ada-example](https://github.com/ada-example),\n[cy-example]" in readme
    assert "Ben-example" not in readme


def test_nobody_to_name_leaves_no_section_and_taking_the_last_name_out_removes_it():
    one = sponsors.rendered(EMPTY, sponsors.parse("ada-example readme\n"))
    assert "Sponsors" in one
    assert sponsors.rendered(one, []) == EMPTY == sponsors.rendered(EMPTY, sponsors.parse("ada-example app\n"))


@pytest.mark.parametrize("line", [
    "ada-example", "ada-example app $25", "ada-example app 2026-12-21", "ada-example app # monthly", "@ada-example app",
    "Ada Example app", "ada-example site", "ada-example readme app", "ada--example app", "-ada app", " ada app",
    "ada app ", "a" * 40 + " app", "https://github.com/ada app"])
def test_anything_but_a_github_name_and_its_places_is_refused(line):
    with pytest.raises(ValueError):
        sponsors.parse(line + "\n")


def test_names_are_alphabetical_and_said_once():
    for text in ("ben app\nada app\n", "ada app\nAda readme\n"):
        with pytest.raises(ValueError, match="alphabetical"):
            sponsors.parse(text)
